"""Integration with the local TLauncher installation."""
import os
import json
import re
import subprocess
import tempfile
from pathlib import Path

from app.services.process_guard import process_snapshot, windows_processes
from app.services.profile_manager import NotFoundError


VERSION_SETTING = re.compile(rb"(?m)^login\.version\.game=[^\r\n]*")


def _resolved_file(path: Path):
    """Resolve junctions before file checks so blocked mount points do not escape."""
    try:
        resolved = path.expanduser().resolve(strict=True)
        return resolved if resolved.is_file() else None
    except (OSError, RuntimeError):
        return None


def available_versions(root: Path) -> list[str]:
    versions = root / "versions"
    if not versions.is_dir():
        return []
    return sorted((p.name for p in versions.iterdir()
                   if p.is_dir() and re.fullmatch(r"[a-zA-Z0-9 ._+-]{1,120}", p.name)
                   and (p / (p.name + ".json")).is_file()), key=str.casefold)


def version_details(root: Path, version: str) -> dict[str, str]:
    """Describe a validated launcher entry without guessing from loader build numbers."""
    folder = root / "versions" / version

    def read_metadata(filename):
        try:
            metadata = json.loads((folder / filename).read_text(encoding="utf-8-sig"))
            return metadata if isinstance(metadata, dict) else {}
        except (OSError, ValueError):
            return {}

    main = read_metadata(version + ".json")
    extra = read_metadata("TLauncherAdditional.json")
    named = re.fullmatch(r"(neoforge|forge|fabric|quilt|optifine)[ -](.+)", version, re.I)
    numeric = r"\d+(?:\.\d+){1,2}(?:-[a-zA-Z0-9.]+)?"
    loader = {"neoforge": "NeoForge", "optifine": "OptiFine"}.get(
        named[1].lower(), named[1].title()) if named else "Custom"
    if re.fullmatch(numeric, version):
        loader = "Vanilla"
    candidates = [main.get("inheritsFrom"), main.get("jar"), extra.get("jar")]
    if loader == "Vanilla":
        candidates.append(version)
    elif named and " " in version:
        candidates.append(named[2])
    minecraft = next((value for value in candidates
                      if isinstance(value, str) and re.fullmatch(numeric, value)), "Unknown")
    return {"mc_version": minecraft, "loader": loader, "tlauncher_version": version}


def installed_version(root: Path, loader: str, minecraft: str, override=None):
    names = {name.casefold(): name for name in available_versions(root)}
    if override:
        return names.get(override.casefold())
    if loader.casefold() in {"forge", "fabric", "neoforge"}:
        return names.get(f"{loader} {minecraft}".casefold())
    return names.get(loader.casefold()) or names.get(loader.replace(" ", "-").casefold())


def launcher_executable(root: Path) -> Path:
    override = os.environ.get("MODSWITCH_TLAUNCHER_EXE")
    return Path(override).expanduser() if override else root / "TLauncher.exe"


def launcher_installed(root: Path) -> bool:
    return _resolved_file(launcher_executable(root)) is not None


def launcher_properties(root: Path) -> Path:
    override = os.environ.get("MODSWITCH_TLAUNCHER_PROPERTIES")
    if override:
        path = Path(override).expanduser()
        return _resolved_file(path) or path
    nearby = root.parent / ".tlauncher" / "tlauncher-2.0.properties"
    roaming = os.environ.get("APPDATA")
    resolved_nearby = _resolved_file(nearby)
    if resolved_nearby is not None or not roaming:
        return resolved_nearby or nearby
    roaming_path = Path(roaming) / ".tlauncher" / nearby.name
    return _resolved_file(roaming_path) or roaming_path


def can_select_version(root: Path) -> bool:
    try:
        return len(VERSION_SETTING.findall(launcher_properties(root).read_bytes())) == 1
    except OSError:
        return False


def launcher_running(processes=None):
    if processes is None:
        processes = process_snapshot()
    return any(name.startswith("tlauncher") or "org.tlauncher." in args or
               re.search(r"(?i)-jar\s+[^;]*tlauncher[^;]*?\.jar", args) for name, args in processes)


def launcher_window(focus=False):
    import win32gui
    import win32process

    handles = []
    def inspect(hwnd, _):
        if win32gui.IsWindowVisible(hwnd) and win32gui.GetWindowText(hwnd).casefold().startswith("tlauncher"):
            handles.append((hwnd, win32process.GetWindowThreadProcessId(hwnd)[1]))
    win32gui.EnumWindows(inspect, None)
    if handles:
        pids = {pid for pid, _ in windows_processes()}
        for hwnd, pid in handles:
            if pid in pids:
                if focus:
                    try:
                        if win32gui.IsIconic(hwnd):
                            win32gui.ShowWindow(hwnd, 9)
                        win32gui.SetForegroundWindow(hwnd)
                    except OSError:
                        pass
                return True
    return False


def open_tlauncher(root, version, *, running=None, require_selection=False):
    exe = _resolved_file(launcher_executable(root))
    if exe is None:
        raise NotFoundError(f"TLauncher.exe is missing from {root}")
    if running is None:
        running = launcher_running()
    if running:
        return {"started": False, "message": f"TLauncher is already open. Select {version} there." if version else
                "TLauncher is already open. Select the Minecraft version and loader for your pack there."}
    props = launcher_properties(root)
    synced = False
    resolved_props = _resolved_file(props)
    if version and resolved_props is not None and re.fullmatch(r"[a-zA-Z0-9 ._+-]+", version):
        props = resolved_props
        raw = props.read_bytes()
        data, count = VERSION_SETTING.subn(
                              b"login.version.game=" + version.encode("ascii"), raw)
        if count == 1:
            if data != raw:
                with tempfile.NamedTemporaryFile(dir=props.parent, delete=False) as out:
                    temp = Path(out.name)
                    out.write(data)
                try:
                    os.replace(temp, props)
                finally:
                    temp.unlink(missing_ok=True)
            synced = True
    if require_selection and not synced:
        raise OSError("TLauncher version settings could not be updated.")
    subprocess.Popen([str(exe)], cwd=root)
    return {"started": True, "message": f"Started TLauncher with {version} selected." if synced else
            "Started TLauncher. Select the Minecraft version and loader for your pack."}
