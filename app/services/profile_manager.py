from __future__ import annotations

import json
import os
import re
import shutil
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional

from app.config import MANAGED_DIRS, MANAGED_ROOT_FILES, PACK_ASSET_DIRS
from app.models import ModItem, ProfileInfo, SystemStatus
from app.services.process_guard import ProcessCheckError, get_system_memory_gb, is_minecraft_running


class SwitcherError(Exception):
    """Base error with HTTP status mapping."""

    status_code: int = 400


class ConflictError(SwitcherError):
    status_code = 409


class NotFoundError(SwitcherError):
    status_code = 404


class ValidationError(SwitcherError):
    status_code = 422


def slugify(name: str) -> str:
    """Create a safe directory slug from a profile name."""
    cleaned = re.sub(r"[^a-zA-Z0-9._-]+", "-", name.strip().lower()).strip("-._")
    return cleaned or "profile"


def _dir_size_bytes(path: Path) -> int:
    try:
        if not path.is_dir():
            return path.stat().st_size
        total = 0
        pending = [path]
        while pending:
            with os.scandir(pending.pop()) as entries:
                for entry in entries:
                    stat = entry.stat(follow_symlinks=False)
                    if getattr(stat, "st_file_attributes", 0) & 0x400 or entry.is_symlink():
                        continue
                    if entry.is_dir(follow_symlinks=False):
                        pending.append(entry.path)
                    else:
                        total += stat.st_size
        return total
    except FileNotFoundError:
        return 0


def _count_jars(folder: Path) -> int:
    try:
        with os.scandir(folder) as entries:
            return sum(1 for p in entries if p.name.lower().endswith(".jar") and p.is_file())
    except FileNotFoundError:
        return 0


def _clean_mod_display_name(filename: str) -> str:
    stem = filename[:-4] if filename.lower().endswith(".jar") else filename
    return stem.replace("_", " ")


class SwitchMoves:
    """Persist each move before changing the filesystem."""

    def __init__(self, journal, roots):
        self.journal = journal
        self.roots = tuple(p.resolve() for p in roots)

    def _checked_path(self, path):
        path = Path(os.path.abspath(path))
        if not any(path == root or root in path.parents for root in self.roots) or path.resolve() != path:
            raise ConflictError("A switch path points outside its storage or uses a link.")
        return path

    def _record(self, operation, *paths):
        record = [operation, *(str(self._checked_path(p)) for p in paths)]
        with self.journal.open("ab") as out:
            out.write(json.dumps(record).encode("ascii") + b"\n")
            out.flush()
            os.fsync(out.fileno())

    def mkdir(self, path):
        if not path.exists():
            self._record("mkdir", path)
            path.mkdir()

    def move(self, src, dst):
        self._checked_path(src)
        self._checked_path(dst)
        if dst.exists():
            if not (src.is_dir() and dst.is_dir()):
                raise ConflictError(f"Both locations contain {dst.name}. Resolve the duplicate before switching.")
            for entry in list(src.iterdir()):
                self.move(entry, dst / entry.name)
            self._record("rmdir", src)
            src.rmdir()
        else:
            self._record("rename", src, dst)
            src.rename(dst)

    def rollback(self, transaction):
        with self.journal.open("r+b") as stream:
            header = stream.readline()
            if json.loads(header) != transaction:
                raise ConflictError("The recovery journal changed.")
            records = []
            while line := stream.readline():
                start = stream.tell() - len(line)
                if not line.endswith(b"\n"):
                    stream.truncate(start)
                    break
                records.append((start, json.loads(line)))
            for start, (operation, *paths) in reversed(records):
                src, *rest = (self._checked_path(p) for p in paths)
                if operation == "rename":
                    dst, = rest
                    if src.exists() == dst.exists():
                        raise ConflictError(f"Cannot safely restore {src.name}. Check both pack folders and try again.")
                    if dst.exists():
                        dst.rename(src)
                elif operation == "mkdir":
                    if src.exists():
                        src.rmdir()
                elif operation == "rmdir":
                    src.mkdir(exist_ok=True)
                else:
                    raise ConflictError("The recovery journal contains an unknown operation.")
                stream.truncate(start)
                stream.flush()
                os.fsync(stream.fileno())


def write_json(path, value):
    tmp = path.with_suffix(path.suffix + ".part")
    with tmp.open("w", encoding="utf-8") as out:
        json.dump(value, out)
        out.write("\n")
        out.flush()
        os.fsync(out.fileno())
    os.replace(tmp, path)


class ProfileManager:
    """Manages modpack profiles and atomic ON/OFF switching for a .minecraft directory."""

    def __init__(
        self,
        mc_root: Path,
        profiles_dir: Path,
        state_file: Path,
        running_checker: Optional[Callable[[Path], bool]] = None,
    ) -> None:
        # Resolve Windows junctions once, before later directory checks. In
        # particular, roaming .minecraft may be a junction to another drive;
        # probing the alias repeatedly can raise WinError 448 on some systems.
        try:
            self.mc_root = Path(mc_root).expanduser().resolve(strict=True)
        except (OSError, RuntimeError) as exc:
            raise OSError(f"Minecraft folder is not accessible: {mc_root}") from exc
        if not self.mc_root.is_dir():
            raise NotADirectoryError(f"Minecraft folder is not a directory: {self.mc_root}")
        self.profiles_dir = Path(profiles_dir)
        self.state_file = Path(state_file)
        self.journal = self.state_file.with_suffix(".switch-journal")
        self._running_checker = running_checker or is_minecraft_running
        self._lock = threading.RLock()
        self.profiles_dir.mkdir(parents=True, exist_ok=True)
        if not self.journal.exists():
            (self.mc_root / "mods").mkdir(parents=True, exist_ok=True)
        self._ensure_state_file()

    def _ensure_state_file(self) -> None:
        if not self.state_file.exists():
            self._write_state({"active_profile_id": None, "profiles": {}})

    def _read_state(self) -> dict:
        with open(self.state_file, "r", encoding="utf-8") as f:
            return json.load(f)

    def _write_state(self, state: dict) -> None:
        write_json(self.state_file, state)

    def _pending_transaction(self):
        try:
            with self.journal.open("rb") as stream:
                transaction = json.loads(stream.readline())
        except FileNotFoundError:
            return None
        return None if self._read_state().get("last_switch") == transaction else transaction

    def _assert_no_recovery(self):
        if self._pending_transaction():
            raise ConflictError("Restore the interrupted switch before changing or launching packs.")

    def recover_switch(self):
        with self._lock:
            transaction = self._pending_transaction()
            if transaction:
                self._assert_minecraft_closed()
                try:
                    SwitchMoves(self.journal, (self.mc_root, self.profiles_dir)).rollback(transaction)
                    self.journal.unlink()
                except (OSError, ValueError) as exc:
                    raise ConflictError(f"Could not finish recovery: {exc}") from exc

    @contextmanager
    def _switch_moves(self, state):
        self._assert_no_recovery()
        transaction = uuid.uuid4().hex
        moves = SwitchMoves(self.journal, (self.mc_root, self.profiles_dir))
        write_json(self.journal, transaction)
        try:
            yield moves
            state["last_switch"] = transaction
            self._write_state(state)
        except Exception as exc:
            try:
                self.recover_switch()
            except SwitcherError as recovery_error:
                raise ConflictError(f"The switch was interrupted. {recovery_error}") from exc
            if isinstance(exc, OSError):
                raise ConflictError(f"Windows could not move the pack files: {exc}") from exc
            raise
        try:
            self.journal.unlink()
        except OSError:
            # The committed state identifies this journal as complete.
            pass

    def edit_profile(self, profile_id, fields):
        with self._lock:
            self._assert_no_recovery()
            state = self._read_state()
            if profile_id not in state["profiles"]:
                raise NotFoundError("Profile not found.")
            state["profiles"][profile_id].update(fields)
            self._write_state(state)
            return self.list_profiles()

    def _profile_dir(self, profile_id: str) -> Path:
        if not re.fullmatch(r"[a-zA-Z0-9._-]+", profile_id):
            raise ValidationError("Invalid profile ID")
        p = (self.profiles_dir / profile_id).resolve()
        if p.parent != self.profiles_dir.resolve():
            raise ValidationError("Invalid profile path")
        return p

    def _unique_id(self, name: str, existing: dict) -> str:
        base = slugify(name)
        candidate = base
        idx = 2
        while candidate in existing or (self.profiles_dir / candidate).exists():
            candidate = f"{base}-{idx}"
            idx += 1
        return candidate

    def _assert_minecraft_closed(self) -> None:
        try:
            running = self._running_checker(self.mc_root)
        except ProcessCheckError as exc:
            raise ConflictError(str(exc)) from exc
        if running:
            raise ConflictError("Minecraft is currently running. Close the game before switching mods.")

    def _active_assets_snapshot(self, tracked_assets: dict[str, list[str]]) -> tuple[int, int, float]:
        mods_dir = self.mc_root / "mods"
        disabled_dir = self.mc_root / "disabled_mods"
        mod_count = _count_jars(mods_dir)
        disabled_count = _count_jars(disabled_dir)
        total_bytes = sum(_dir_size_bytes(self.mc_root / d) for d in MANAGED_DIRS)
        total_bytes += sum(_dir_size_bytes(self.mc_root / fn) for fn in MANAGED_ROOT_FILES)
        for asset_dir in PACK_ASSET_DIRS:
            for item_name in tracked_assets.get(asset_dir, []):
                total_bytes += _dir_size_bytes(self.mc_root / asset_dir / item_name)
        return mod_count, disabled_count, round(total_bytes / 1048576, 1)

    def _stored_profile_metrics(self, pdir: Path) -> tuple[int, int, float]:
        mod_count = _count_jars(pdir / "mods")
        disabled_count = _count_jars(pdir / "disabled_mods")
        total_bytes = _dir_size_bytes(pdir)
        return mod_count, disabled_count, round(total_bytes / 1048576, 1)

    def get_status(self) -> SystemStatus:
        process_error = None
        try:
            running = self._running_checker(self.mc_root)
        except ProcessCheckError as exc:
            process_error = str(exc)
            running = False
        with self._lock:
            state = self._read_state()
            active_id = state.get("active_profile_id")
            active_meta = state.get("profiles", {}).get(active_id) if active_id else None
            try:
                free_disk = round(shutil.disk_usage(self.mc_root).free / (1024 ** 3), 2)
            except OSError:
                free_disk = 0.0
            free_ram, total_ram = get_system_memory_gb()
            return SystemStatus(
                mc_root=str(self.mc_root),
                mc_exists=self.mc_root.is_dir(),
                minecraft_running=running,
                process_check_error=process_error,
                recovery_required=bool(self._pending_transaction()),
                active_profile_id=active_id,
                active_profile_name=active_meta["name"] if active_meta else None,
                active_mods_count=_count_jars(self.mc_root / "mods"),
                disabled_mods_count=_count_jars(self.mc_root / "disabled_mods"),
                free_disk_gb=free_disk,
                free_ram_gb=free_ram,
                total_ram_gb=total_ram,
            )

    def list_profiles(self) -> list[ProfileInfo]:
        with self._lock:
            state = self._read_state()
            active_id = state.get("active_profile_id")
            items: list[ProfileInfo] = []
            for pid, meta in state.get("profiles", {}).items():
                is_active = pid == active_id
                if is_active:
                    mc, dc, mb = self._active_assets_snapshot(meta.get("tracked_assets", {}))
                else:
                    mc, dc, mb = self._stored_profile_metrics(self._profile_dir(pid))
                items.append(
                    ProfileInfo(
                        id=pid,
                        name=meta["name"],
                        loader=meta.get("loader", "NeoForge / Forge"),
                        mc_version=meta.get("mc_version", "1.21.1"),
                        mod_count=mc,
                        disabled_count=dc,
                        size_mb=mb,
                        is_active=is_active,
                        created_at=meta.get("created_at", ""),
                        source=meta.get("source", "local"),
                        tlauncher_version=meta.get("tlauncher_version"),
                    )
                )
            return items

    def list_active_mods(self) -> list[ModItem]:
        with self._lock:
            mods: list[ModItem] = []
            for folder, enabled in ((self.mc_root / "mods", True), (self.mc_root / "disabled_mods", False)):
                if not folder.is_dir():
                    continue
                for p in folder.iterdir():
                    if p.is_file() and p.suffix.lower() == ".jar":
                        mods.append(
                            ModItem(
                                filename=p.name,
                                display_name=_clean_mod_display_name(p.name),
                                enabled=enabled,
                                size_kb=round(p.stat().st_size / 1024, 1),
                            )
                        )
            mods.sort(key=lambda m: (not m.enabled, m.display_name.lower()))
            return mods

    def _has_unmanaged_content_in_mc(self) -> bool:
        return (any((self.mc_root / f).is_file() for f in MANAGED_ROOT_FILES) or
                any(p.is_dir() and any(p.iterdir()) for p in (self.mc_root / d for d in MANAGED_DIRS)))

    def register_stored_profile(
        self,
        name: str,
        mc_version: str = "1.21.1",
        loader: str = "NeoForge",
        source: str = "imported",
        profile_id: Optional[str] = None,
    ) -> ProfileInfo:
        """Register an already-populated directory under profiles/<profile_id> into state."""
        with self._lock:
            state = self._read_state()
            pid = profile_id or self._unique_id(name, state["profiles"])
            pdir = self._profile_dir(pid)
            pdir.mkdir(parents=True, exist_ok=True)
            tracked = {
                ad: sorted(p.name for p in (pdir / ad).iterdir()) if (pdir / ad).is_dir() else []
                for ad in PACK_ASSET_DIRS
            }
            state["profiles"][pid] = {
                "name": name.strip(),
                "mc_version": mc_version,
                "loader": loader,
                "source": source,
                "created_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
                "tracked_assets": tracked,
            }
            self._write_state(state)
            return next(p for p in self.list_profiles() if p.id == pid)

    def snapshot_current_as_active(
        self,
        name: str,
        mc_version: str = "1.21.1",
        loader: str = "NeoForge",
        source: str = "snapshot",
        tracked_assets: Optional[dict[str, list[str]]] = None,
        *,
        tlauncher_version: Optional[str] = None,
    ) -> ProfileInfo:
        """Bind whatever is currently in .minecraft as an active profile without moving files."""
        with self._lock:
            self._assert_no_recovery()
            self._assert_minecraft_closed()
            state = self._read_state()
            if state.get("active_profile_id") is not None:
                raise ConflictError("Another profile is already active. Turn it off before snapshotting.")
            pid = self._unique_id(name, state["profiles"])
            pdir = self._profile_dir(pid)
            pdir.mkdir(parents=True, exist_ok=True)
            if tracked_assets is None:
                tracked_assets = {
                    ad: sorted(
                        p.name
                        for p in (self.mc_root / ad).iterdir()
                        if p.name != "ComplementaryUnbound_r5.9.3.zip"
                    )
                    if (self.mc_root / ad).is_dir()
                    else []
                    for ad in PACK_ASSET_DIRS
                }
            state["profiles"][pid] = {
                "name": name.strip(),
                "mc_version": mc_version,
                "loader": loader,
                "source": source,
                "created_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
                "tracked_assets": tracked_assets,
            }
            if tlauncher_version is not None:
                state["profiles"][pid]["tlauncher_version"] = tlauncher_version
            state["active_profile_id"] = pid
            self._write_state(state)
            return next(p for p in self.list_profiles() if p.id == pid)

    def _transfer(self, src, dst, moves, assets):
        moves.mkdir(dst)
        for name in (*MANAGED_DIRS, *MANAGED_ROOT_FILES):
            if (src / name).exists():
                moves.move(src / name, dst / name)
        for folder, names in assets.items():
            if folder not in PACK_ASSET_DIRS:
                raise ValidationError("Invalid pack asset folder")
            for name in names:
                if Path(name).name != name or name in {"", ".", ".."}:
                    raise ValidationError("Invalid pack asset name")
                item = src / folder / name
                if item.exists():
                    moves.mkdir(dst / folder)
                    if (dst / folder / name).exists():
                        raise ConflictError(f"{name} already exists in {dst / folder}. Rename one copy before switching.")
                    moves.move(item, dst / folder / name)

    def deactivate_active_profile(self) -> None:
        with self._lock:
            self._assert_no_recovery()
            self._assert_minecraft_closed()
            state = self._read_state()
            pid = state.get("active_profile_id")
            if pid:
                with self._switch_moves(state) as moves:
                    self._transfer(self.mc_root, self._profile_dir(pid), moves,
                                   state["profiles"][pid].get("tracked_assets", {}))
                    moves.mkdir(self.mc_root / "mods")
                    state["active_profile_id"] = None

    def activate_profile(self, profile_id: str) -> ProfileInfo:
        with self._lock:
            self._assert_no_recovery()
            target = self._profile_dir(profile_id)
            self._assert_minecraft_closed()
            state = self._read_state()
            profiles = state["profiles"]
            if profile_id not in profiles or not target.is_dir():
                raise NotFoundError(f"Profile storage missing for '{profile_id}'")
            active = state.get("active_profile_id")
            if active != profile_id:
                with self._switch_moves(state) as moves:
                    if not active and self._has_unmanaged_content_in_mc():
                        name = datetime.now().strftime("Saved Setup %m-%d %H-%M")
                        active = self._unique_id(name, profiles)
                        profiles[active] = {"name": name, "mc_version": "Unknown", "loader": "Auto-Saved",
                                            "source": "snapshot", "created_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
                                            "tracked_assets": {}}
                    if active:
                        self._transfer(self.mc_root, self._profile_dir(active), moves,
                                       profiles[active].get("tracked_assets", {}))
                    assets = {f: sorted(p.name for p in (target / f).iterdir())
                              for f in PACK_ASSET_DIRS if (target / f).is_dir()}
                    self._transfer(target, self.mc_root, moves, assets)
                    moves.mkdir(self.mc_root / "mods")
                    profiles[profile_id]["tracked_assets"] = assets
                    state["active_profile_id"] = profile_id
            return next(p for p in self.list_profiles() if p.id == profile_id)

    def toggle_profile(self, profile_id: str, enabled: bool) -> list[ProfileInfo]:
        with self._lock:
            self._assert_no_recovery()
            self._profile_dir(profile_id)
            state = self._read_state()
            if profile_id not in state["profiles"]:
                raise NotFoundError(f"Profile '{profile_id}' not found")
            if enabled:
                self.activate_profile(profile_id)
            else:
                if state.get("active_profile_id") == profile_id:
                    self.deactivate_active_profile()
            return self.list_profiles()

    def delete_profile(self, profile_id: str) -> list[ProfileInfo]:
        with self._lock:
            self._assert_no_recovery()
            pdir = self._profile_dir(profile_id)
            self._assert_minecraft_closed()
            state = self._read_state()
            if profile_id not in state["profiles"]:
                raise NotFoundError(f"Profile '{profile_id}' not found")
            if state.get("active_profile_id") == profile_id:
                self.deactivate_active_profile()
                state = self._read_state()
            if pdir.exists():
                shutil.rmtree(pdir)
            del state["profiles"][profile_id]
            self._write_state(state)
            return self.list_profiles()

    def toggle_single_mod(self, filename: str, enabled: bool) -> list[ModItem]:
        with self._lock:
            self._assert_no_recovery()
            self._assert_minecraft_closed()
            if Path(filename).name != filename or not filename.lower().endswith(".jar"):
                raise ValidationError("Invalid mod filename")
            mods_dir = self.mc_root / "mods"
            disabled_dir = self.mc_root / "disabled_mods"
            mods_dir.mkdir(parents=True, exist_ok=True)
            disabled_dir.mkdir(parents=True, exist_ok=True)

            if enabled:
                src = disabled_dir / filename
                dst = mods_dir / filename
            else:
                src = mods_dir / filename
                dst = disabled_dir / filename

            if dst.exists():
                if src.exists():
                    raise ConflictError(f"{filename} exists in both mod folders.")
                return self.list_active_mods()
            if not src.is_file():
                raise NotFoundError(f"Mod file '{filename}' not found")
            shutil.move(str(src), str(dst))
            return self.list_active_mods()
