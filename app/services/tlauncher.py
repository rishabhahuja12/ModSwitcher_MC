"""Integration with the local TLauncher installation."""
import os
import re
import subprocess
import tempfile
from pathlib import Path

from app.services.process_guard import process_snapshot, windows_processes
from app.services.profile_manager import NotFoundError


VERSION_SETTING = re.compile(rb"(?m)^login\.version\.game=[^\r\n]*")


def available_versions(root: Path) -> list[str]:
    versions = root / "versions"
    if not versions.is_dir():
        return []
    return sorted(p.name for p in versions.iterdir()
                  if p.is_dir() and (p / (p.name + ".json")).is_file())


def installed_version(root: Path, loader: str, minecraft: str, override=None):
    names = {name.casefold(): name for name in available_versions(root)}
    if override:
        return names.get(override.casefold())
    if loader.casefold() in {"forge", "fabric", "neoforge"}:
        return names.get(f"{loader} {minecraft}".casefold())
    return names.get(loader.casefold()) or names.get(loader.replace(" ", "-").casefold())


def launcher_executable(root: Path) -> Path:
    override = os.environ.get("MODSWITCH_TLAUNCHER_EXE")
    return Path(override).expanduser().resolve() if override else root / "TLauncher.exe"


def launcher_properties(root: Path) -> Path:
    override = os.environ.get("MODSWITCH_TLAUNCHER_PROPERTIES")
    if override:
        return Path(override).expanduser().resolve()
    nearby = root.parent / ".tlauncher" / "tlauncher-2.0.properties"
    roaming = os.environ.get("APPDATA")
    if nearby.is_file() or not roaming:
        return nearby
    return Path(roaming) / ".tlauncher" / nearby.name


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
    exe = launcher_executable(root)
    if not exe.is_file():
        raise NotFoundError(f"TLauncher.exe is missing from {root}")
    if running is None:
        running = launcher_running()
    if running:
        return {"started": False, "message": f"TLauncher is already open. Select {version} there." if version else
                "TLauncher is already open. Select the Minecraft version and loader for your pack there."}
    props = launcher_properties(root)
    synced = False
    if version and props.is_file() and re.fullmatch(r"[a-zA-Z0-9 ._+-]+", version):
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
