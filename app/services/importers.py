from __future__ import annotations

import hashlib
import json
import os
import shutil
import threading
import urllib.parse
import urllib.request
import uuid
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path, PureWindowsPath
from typing import Optional

from app.config import MANAGED_DIRS, MANAGED_ROOT_FILES, PACK_ASSET_DIRS
from app.models import JobStatus
from app.services.profile_manager import ProfileManager, ValidationError


DOWNLOAD_HOSTS = {
    "cdn.modrinth.com", "cdn-raw.modrinth.com", "github.com", "raw.githubusercontent.com",
    "objects.githubusercontent.com", "release-assets.githubusercontent.com",
    "mediafilez.forgecdn.net", "edge.forgecdn.net", "media.forgecdn.net",
}
MAX_DOWNLOAD_BYTES = 512 * 1024**2
MAX_ARCHIVE_BYTES = 12 * 1024**3


def _check_download_url(url: str) -> None:
    parts = urllib.parse.urlsplit(url)
    if (parts.scheme != "https" or parts.hostname not in DOWNLOAD_HOSTS or parts.username is not None
            or parts.port not in (None, 443)):
        raise ValidationError("Download blocked. This pack uses an unrecognized download host.")


class PackRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _check_download_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _sanitize_url(url: str) -> str:
    parts = urllib.parse.urlsplit(url)
    path = urllib.parse.quote(urllib.parse.unquote(parts.path), safe="/:@!$&'()*+,;=-._~")
    return urllib.parse.urlunsplit((parts.scheme, parts.netloc, path, parts.query, parts.fragment))


def _safe_target(root: Path, rel_path: str) -> Path:
    parts = rel_path.replace("\\", "/").split("/")
    if any(not part or part in {".", ".."} or part.endswith((".", " "))
           or PureWindowsPath(part).is_reserved()
           or any(char in '<>:"|?*' or ord(char) < 32 for char in part) for part in parts):
        raise ValidationError(f"Unsafe path in archive: {rel_path}")
    norm_root = root.resolve()
    target = norm_root.joinpath(*parts).resolve()
    if target != norm_root and norm_root not in target.parents:
        raise ValidationError(f"Unsafe path in archive: {rel_path}")
    return target


def _verify_hash(path: Path, expected_size: int, sha512: Optional[str] = None, sha1: Optional[str] = None) -> bool:
    if not path.is_file():
        return False
    if expected_size and path.stat().st_size != expected_size:
        return False
    if sha512:
        h = hashlib.sha512()
        with open(path, "rb") as fp:
            for chunk in iter(lambda: fp.read(65536), b""):
                h.update(chunk)
        return h.hexdigest().lower() == sha512.lower()
    if sha1:
        h = hashlib.sha1()
        with open(path, "rb") as fp:
            for chunk in iter(lambda: fp.read(65536), b""):
                h.update(chunk)
        return h.hexdigest().lower() == sha1.lower()
    return True


def _download_verified(
    urls: list[str],
    dest: Path,
    expected_size: int = 0,
    sha512: Optional[str] = None,
    sha1: Optional[str] = None,
) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".part")
    last_err: Optional[str] = None
    if not 0 <= expected_size <= MAX_DOWNLOAD_BYTES:
        raise ValidationError(f"Download exceeds the size limit: {dest.name}")
    limit = expected_size or MAX_DOWNLOAD_BYTES
    opener = urllib.request.build_opener(PackRedirectHandler())
    for raw_url in urls:
        try:
            _check_download_url(raw_url)
        except ValidationError as exc:
            last_err = str(exc)
            continue
        url = _sanitize_url(raw_url)
        for _ in range(3):
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "ModSwitcher/1.0"})
                with opener.open(req, timeout=30) as resp, open(tmp, "wb") as out:
                    remaining = limit
                    for chunk in iter(lambda: resp.read(65536), b""):
                        remaining -= len(chunk)
                        if remaining < 0:
                            raise ValidationError(f"Download exceeds the size limit: {dest.name}")
                        out.write(chunk)
                if not _verify_hash(tmp, expected_size, sha512=sha512, sha1=sha1):
                    last_err = f"Hash/size mismatch for {dest.name}"
                    tmp.unlink(missing_ok=True)
                    continue
                os.replace(tmp, dest)
                return
            except Exception as exc:
                last_err = str(exc)
                tmp.unlink(missing_ok=True)
    raise RuntimeError(last_err or f"Failed to download {dest.name}")


def _classify_zip_asset(zip_path: Path) -> str:
    with zipfile.ZipFile(zip_path) as zf:
        names = zf.namelist()
        has_shaders = any(n == "shaders/" or n.startswith("shaders/") or "/shaders/" in n for n in names)
        has_mcmeta = any(n == "pack.mcmeta" for n in names)
        if has_shaders and not has_mcmeta:
            return "shaderpacks"
        return "resourcepacks"


def _extract_prefix(zf: zipfile.ZipFile, prefix: str, target_root: Path) -> None:
    for info in zf.infolist():
        if info.is_dir() or not info.filename.startswith(prefix):
            continue
        rel = info.filename[len(prefix):]
        if not rel:
            continue
        dst = _safe_target(target_root, rel)
        dst.parent.mkdir(parents=True, exist_ok=True)
        with zf.open(info) as src, open(dst, "wb") as out:
            shutil.copyfileobj(src, out)


class ImportManager:
    """Runs background modpack imports into ProfileManager storage."""

    def __init__(self, pm: ProfileManager) -> None:
        self.pm = pm
        self._jobs: dict[str, JobStatus] = {}
        self._lock = threading.Lock()

    def list_jobs(self) -> list[JobStatus]:
        with self._lock:
            return list(self._jobs.values())

    def get_job(self, job_id: str) -> Optional[JobStatus]:
        with self._lock:
            return self._jobs.get(job_id)

    def _update_job(self, job_id: str, **kwargs) -> None:
        with self._lock:
            job = self._jobs[job_id]
            for k, v in kwargs.items():
                setattr(job, k, v)

    def start_import(self, source_path: str, custom_name: Optional[str] = None) -> JobStatus:
        src = Path(source_path.strip().strip('"'))
        if not src.exists():
            raise ValidationError(f"Path does not exist: {src}")

        job_id = uuid.uuid4().hex[:10]
        display_name = (custom_name or src.stem).strip() or "Imported Pack"
        job = JobStatus(job_id=job_id, name=display_name, status="running", message="Inspecting source...")
        with self._lock:
            self._jobs[job_id] = job

        thread = threading.Thread(
            target=self._run_import_job,
            args=(job_id, src, custom_name),
            daemon=False,
        )
        thread.start()
        return job

    def _run_import_job(self, job_id: str, src: Path, custom_name: Optional[str]) -> None:
        staging_dir: Optional[Path] = None
        try:
            with self.pm._lock:
                state = self.pm._read_state()
                pid = self.pm._unique_id(custom_name or src.stem, state["profiles"])
                reserved = self.pm._profile_dir(pid)
                reserved.mkdir(exist_ok=False)
                staging_dir = reserved

            if src.is_file() and src.suffix.lower() in {".zip", ".mrpack"}:
                with zipfile.ZipFile(src) as archive:
                    if sum(info.file_size for info in archive.infolist()) > MAX_ARCHIVE_BYTES:
                        raise ValidationError("The pack exceeds the 12 GB extraction limit.")

            if src.is_dir():
                name, mc_ver, loader = self._import_directory(job_id, src, staging_dir, custom_name)
                source_kind = "folder"
            elif src.suffix.lower() == ".mrpack":
                name, mc_ver, loader = self._import_mrpack(job_id, src, staging_dir, custom_name)
                source_kind = "mrpack"
            elif src.suffix.lower() == ".zip":
                with zipfile.ZipFile(src) as zf:
                    names = set(zf.namelist())
                if "manifest.json" in names:
                    name, mc_ver, loader = self._import_curseforge_zip(job_id, src, staging_dir, custom_name)
                    source_kind = "curseforge"
                elif any(n.startswith("mods/") for n in names):
                    name, mc_ver, loader = self._import_backup_zip(job_id, src, staging_dir, custom_name)
                    source_kind = "backup-zip"
                else:
                    raise ValidationError("Zip does not contain manifest.json or a mods/ folder")
            else:
                raise ValidationError("Unsupported file type. Use .zip, .mrpack, or a folder.")

            info = self.pm.register_stored_profile(
                name=name,
                mc_version=mc_ver,
                loader=loader,
                source=source_kind,
                profile_id=pid,
            )
            self._update_job(
                job_id,
                status="done",
                message=f"Ready ({info.mod_count} mods)",
                profile_id=info.id,
            )
        except Exception as exc:
            if staging_dir and staging_dir.exists():
                shutil.rmtree(staging_dir, ignore_errors=True)
            self._update_job(job_id, status="failed", error=str(exc), message=f"Failed: {exc}")

    def _import_directory(
        self, job_id: str, src: Path, dst: Path, custom_name: Optional[str]
    ) -> tuple[str, str, str]:
        mc_ver = "1.21.1"
        loader = "Local Folder"
        pack_name = custom_name or src.name
        inst_json = src / "minecraftinstance.json"
        if inst_json.is_file():
            try:
                data = json.loads(inst_json.read_text(encoding="utf-8"))
                pack_name = custom_name or data.get("name") or pack_name
                mc_ver = data.get("gameVersion") or mc_ver
                loader = (data.get("baseModLoader") or {}).get("name") or loader
            except Exception:
                pass

        folders = list(MANAGED_DIRS) + list(PACK_ASSET_DIRS)
        self._update_job(job_id, total=len(folders), progress=0, message="Copying folders...")
        for i, folder in enumerate(folders, start=1):
            sp = src / folder
            if sp.is_dir():
                shutil.copytree(sp, dst / folder, dirs_exist_ok=True)
            self._update_job(job_id, progress=i, message=f"Copied {folder}")

        for fn in MANAGED_ROOT_FILES:
            fp = src / fn
            if fp.is_file():
                shutil.copy2(fp, dst / fn)

        # Also handle importing a raw mods-only folder (like old_mods containing jars directly)
        if not (src / "mods").is_dir() and any(p.suffix.lower() == ".jar" for p in src.iterdir() if p.is_file()):
            (dst / "mods").mkdir(parents=True, exist_ok=True)
            for p in src.iterdir():
                if p.is_file() and p.suffix.lower() == ".jar":
                    shutil.copy2(p, dst / "mods" / p.name)

        return pack_name, mc_ver, loader

    def _import_backup_zip(
        self, job_id: str, src: Path, dst: Path, custom_name: Optional[str]
    ) -> tuple[str, str, str]:
        allowed_roots = set(MANAGED_DIRS) | set(PACK_ASSET_DIRS) | set(MANAGED_ROOT_FILES)
        with zipfile.ZipFile(src) as zf:
            members = [i for i in zf.infolist() if not i.is_dir()]
            self._update_job(job_id, total=len(members), progress=0, message="Extracting backup zip...")
            for idx, info in enumerate(members, start=1):
                top = info.filename.split("/", 1)[0]
                if top not in allowed_roots:
                    continue
                target = _safe_target(dst, info.filename)
                target.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(info) as src_f, open(target, "wb") as out_f:
                    shutil.copyfileobj(src_f, out_f)
                if idx % 100 == 0 or idx == len(members):
                    self._update_job(job_id, progress=idx, message=f"Extracted {idx}/{len(members)} files")
        return custom_name or src.stem, "1.21.1", "Backup Zip"

    def _import_mrpack(
        self, job_id: str, src: Path, dst: Path, custom_name: Optional[str]
    ) -> tuple[str, str, str]:
        with zipfile.ZipFile(src) as zf:
            idx = json.loads(zf.read("modrinth.index.json"))
            deps = idx.get("dependencies", {})
            mc_ver = deps.get("minecraft", "1.21.1")
            loader = next((f"{k} {v}" for k, v in deps.items() if k != "minecraft"), "Modrinth")
            pack_name = custom_name or idx.get("name") or src.stem
            files = [f for f in idx.get("files", []) if f.get("env", {}).get("client") != "unsupported"]
            self._update_job(job_id, total=len(files), progress=0, message="Downloading Modrinth files...")

            done = 0
            lock = threading.Lock()

            def dl(entry: dict) -> None:
                nonlocal done
                target = _safe_target(dst, entry["path"])
                hashes = entry.get("hashes", {})
                _download_verified(
                    entry.get("downloads", []),
                    target,
                    expected_size=entry.get("fileSize", 0),
                    sha512=hashes.get("sha512"),
                    sha1=hashes.get("sha1"),
                )
                with lock:
                    done += 1
                    self._update_job(job_id, progress=done, message=f"Downloaded {done}/{len(files)}")

            with ThreadPoolExecutor(max_workers=8) as ex:
                futs = [ex.submit(dl, f) for f in files]
                for fut in as_completed(futs):
                    fut.result()

            self._update_job(job_id, message="Extracting overrides...")
            _extract_prefix(zf, "overrides/", dst)
            _extract_prefix(zf, "client-overrides/", dst)
        return pack_name, mc_ver, loader

    def _import_curseforge_zip(
        self, job_id: str, src: Path, dst: Path, custom_name: Optional[str]
    ) -> tuple[str, str, str]:
        with zipfile.ZipFile(src) as zf:
            manifest = json.loads(zf.read("manifest.json"))
            mc_info = manifest.get("minecraft", {})
            mc_ver = mc_info.get("version", "1.21.1")
            loaders = mc_info.get("modLoaders", [])
            loader = loaders[0].get("id", "Forge/NeoForge") if loaders else "Forge/NeoForge"
            pack_name = custom_name or manifest.get("name") or src.stem
            entries = manifest.get("files", [])
            self._update_job(job_id, total=len(entries), progress=0, message="Resolving CurseForge files...")

            done = 0
            lock = threading.Lock()
            tmp_dir = dst / "_cf_tmp"
            tmp_dir.mkdir(parents=True, exist_ok=True)

            def fetch_and_dl(entry: dict) -> None:
                nonlocal done
                pid = int(entry["projectID"])
                fid = int(entry["fileID"])
                if pid <= 0 or fid <= 0:
                    raise ValidationError("Invalid CurseForge project or file ID")
                meta_url = f"https://api.curse.tools/v1/cf/mods/{pid}/files/{fid}"
                req = urllib.request.Request(meta_url, headers={"User-Agent": "ModSwitcher/1.0"})
                with urllib.request.urlopen(req, timeout=25) as r:
                    meta = json.loads(r.read().decode())["data"]
                dl_url = meta.get("downloadUrl")
                if not dl_url:
                    raise RuntimeError(f"Third-party download disabled for project {pid} file {fid}")
                fname = meta["fileName"]
                if Path(fname).name != fname or ":" in fname:
                    raise ValidationError("Invalid CurseForge filename")
                sha1 = next((h["value"] for h in meta.get("hashes", []) if h.get("algo") == 1), None)
                if fname.lower().endswith(".jar"):
                    target = _safe_target(dst, f"mods/{fname}")
                    _download_verified([dl_url], target, expected_size=meta.get("fileLength", 0), sha1=sha1)
                else:
                    tmp_zip = _safe_target(tmp_dir, fname)
                    _download_verified([dl_url], tmp_zip, expected_size=meta.get("fileLength", 0), sha1=sha1)
                    bucket = _classify_zip_asset(tmp_zip)
                    target = _safe_target(dst, f"{bucket}/{fname}")
                    target.parent.mkdir(parents=True, exist_ok=True)
                    os.replace(tmp_zip, target)
                with lock:
                    done += 1
                    self._update_job(job_id, progress=done, message=f"Downloaded {done}/{len(entries)}")

            with ThreadPoolExecutor(max_workers=8) as ex:
                futs = [ex.submit(fetch_and_dl, e) for e in entries]
                for fut in as_completed(futs):
                    fut.result()

            shutil.rmtree(tmp_dir, ignore_errors=True)
            self._update_job(job_id, message="Extracting overrides...")
            _extract_prefix(zf, "overrides/", dst)
        return pack_name, mc_ver, loader
