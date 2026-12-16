import ctypes
import json
import os
import subprocess
from urllib.request import urlopen
import socket
import sys
import threading
import time
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE_DIR))

def configure_packaged_app():
    """Store first-run choices outside the executable."""
    if not getattr(sys, "frozen", False) or "--self-check" in sys.argv:
        return True
    if os.environ.get("MODSWITCH_MC_ROOT") and "--setup" not in sys.argv:
        return True

    settings = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "ModSwitch" / "setup.json"
    if settings.is_file() and "--setup" not in sys.argv:
        data = json.loads(settings.read_text(encoding="utf-8"))
        if Path(data["MODSWITCH_MC_ROOT"]).is_dir():
            os.environ.update({key: value for key, value in data.items()
                               if key in {"MODSWITCH_MC_ROOT", "MODSWITCH_TLAUNCHER_EXE"}})
            return True

    import pywintypes
    import win32con
    import win32gui
    from win32com.shell import shell, shellcon

    initial = Path(os.environ.get("APPDATA", Path.home())) / ".minecraft"
    keep_default = initial.is_dir() and win32gui.MessageBox(
        0, f"Use this Minecraft folder?\n\n{initial}",
        "ModSwitch setup", win32con.MB_YESNO | win32con.MB_ICONQUESTION,
    ) == win32con.IDYES
    if keep_default:
        root = initial
    else:
        pidl, *_ = shell.SHBrowseForFolder(0, None, "Select the Minecraft folder used by TLauncher",
                                          shellcon.BIF_RETURNONLYFSDIRS)
        if not pidl:
            return False
        root = Path(shell.SHGetPathFromIDListW(pidl))

    data = {"MODSWITCH_MC_ROOT": str(root)}
    if not (root / "TLauncher.exe").is_file() and win32gui.MessageBox(
        0, "Would you like to locate TLauncher.exe now?", "ModSwitch setup",
        win32con.MB_YESNO | win32con.MB_ICONQUESTION,
    ) == win32con.IDYES:
        try:
            exe, _, _ = win32gui.GetOpenFileNameW(
                Title="Select TLauncher.exe", Filter="Windows executable\0*.exe\0",
                Flags=win32con.OFN_FILEMUSTEXIST | win32con.OFN_NOCHANGEDIR,
            )
        except pywintypes.error as exc:
            if exc.winerror:
                raise
        else:
            data["MODSWITCH_TLAUNCHER_EXE"] = exe

    settings.parent.mkdir(parents=True, exist_ok=True)
    temporary = settings.with_suffix(".part")
    temporary.write_text(json.dumps(data), encoding="utf-8")
    temporary.replace(settings)
    os.environ.update(data)
    return True


HOST = "127.0.0.1"
PORT = 8765
URL = f"http://{HOST}:{PORT}"


def _port_open(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        return s.connect_ex((host, port)) == 0


def window_bounds(work_area):
    left, top, right, bottom = work_area
    available_width, available_height = right - left, bottom - top
    width = min(1230, max(1, available_width - 48))
    height = min(820, max(1, available_height - 48))
    return left + (available_width - width) // 2, top + (available_height - height) // 2, width, height


def primary_work_area():
    import win32api

    return win32api.GetMonitorInfo(win32api.MonitorFromPoint((0, 0)))["Work"]


def open_edge_window(runtime):
    for env in ("ProgramFiles(x86)", "ProgramFiles"):
        edge = Path(os.environ.get(env, "")) / "Microsoft/Edge/Application/msedge.exe"
        if edge.is_file():
            cache = runtime / "modswitch-edge"
            x, y, width, height = window_bounds(primary_work_area())
            subprocess.run([str(edge), f"--app={URL}", f"--user-data-dir={cache}",
                            f"--window-position={x},{y}", f"--window-size={width},{height}",
                            "--no-first-run", "--disable-background-mode"], check=True)
            return
    raise RuntimeError("ModSwitch requires the Edge WebView2 runtime or Microsoft Edge.")


def main():
    global PORT, URL
    if not configure_packaged_app():
        return

    from app.config import DOWNLOADS_DIR, RUNTIME_DIR
    RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
    if sys.stdout is None or sys.stderr is None:
        log = (RUNTIME_DIR / "launcher.log").open("a", encoding="utf-8", buffering=1)
        if sys.stdout is None:
            sys.stdout = log
        if sys.stderr is None:
            sys.stderr = log

    import uvicorn
    import webview
    if "--self-check" in sys.argv:
        from app.main import app
        from win32com.shell import shell

        if not shell.SHGetPathFromIDListW:
            raise RuntimeError("The Windows folder picker is missing.")
        uvicorn.Config(app, log_config=None).load()
        app.state.pm.get_status()
        if not (BASE_DIR / "static" / "index.html").is_file():
            raise RuntimeError("Packaged dashboard assets are missing.")
        return

    ctypes.windll.user32.SetProcessDPIAware()
    title = "ModSwitch · TLauncher"
    handle = ctypes.windll.user32.FindWindowW(None, title)
    if handle:
        ctypes.windll.user32.ShowWindow(handle, 9)
        ctypes.windll.user32.SetForegroundWindow(handle)
        return

    server = None
    thread = None
    listener = None
    if getattr(sys, "frozen", False):
        listener = socket.socket()
        listener.bind((HOST, 0))
        PORT = listener.getsockname()[1]
        URL = f"http://{HOST}:{PORT}"
    if listener is None and _port_open(HOST, PORT):
        try:
            with urlopen(URL + "/openapi.json", timeout=2) as response:
                spec = json.load(response)
            with urlopen(URL + "/api/instance", timeout=2) as response:
                current = Path(json.load(response)["directory"]).resolve()
            compatible = spec["info"]["title"] == "MC Mod Switcher" and current == BASE_DIR
        except (OSError, KeyError, ValueError):
            compatible = False
        if not compatible:
            ctypes.windll.user32.MessageBoxW(None,
                "An older ModSwitch server or another application is using port 8765. "
                "Close it and reopen ModSwitch.",
                title, 0x30)
            return
    else:
        from app.main import app

        server = uvicorn.Server(uvicorn.Config(app, host=HOST, port=PORT,
                                               log_config=None, log_level="warning", use_colors=False))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]} if listener else {})
        thread.start()
        for _ in range(100):
            if server.started or not thread.is_alive():
                break
            time.sleep(0.1)
        if not server.started:
            server.should_exit = True
            thread.join()
            if listener:
                listener.close()
            raise RuntimeError("ModSwitch could not start its local server.")
    try:
        window = webview.create_window(title, URL, width=760, height=540,
                                       min_size=(320, 260), background_color="#1b1e20")

        def fit_window():
            import win32con
            import win32gui

            x, y, width, height = window_bounds(primary_work_area())
            hwnd = window.native.Handle.ToInt64()
            win32gui.SetWindowPos(hwnd, 0, x, y, width, height,
                                 win32con.SWP_NOZORDER | win32con.SWP_NOACTIVATE | win32con.SWP_ASYNCWINDOWPOS)

        window.events.shown += fit_window

        def choose_pack(folder=False):
            if window.get_current_url().rstrip("/") != URL:
                return None
            directory = str(DOWNLOADS_DIR) if DOWNLOADS_DIR.is_dir() else ""
            kind = webview.FileDialog.FOLDER if folder else webview.FileDialog.OPEN
            types = () if folder else ("Minecraft packs (*.mrpack;*.zip)",)
            selected = window.create_file_dialog(kind, directory=directory, file_types=types)
            return selected[0] if selected else None

        window.expose(choose_pack)
        fallback = threading.Event()

        def check_window():
            for _ in range(40):
                if window.events.loaded.wait(0.5) or window.events.closed.is_set():
                    return
            fallback.set()
            window.destroy()

        try:
            webview.start(check_window, gui="edgechromium", private_mode=False,
                          storage_path=str(RUNTIME_DIR / "modswitch-webview"))
        except Exception as exc:
            print(f"WebView2 startup failed: {exc}", file=sys.stderr)
            fallback.set()
        if fallback.is_set():
            open_edge_window(RUNTIME_DIR)
    finally:
        if server:
            server.should_exit = True
            thread.join()
        if listener:
            listener.close()


if __name__ == "__main__":
    main()
