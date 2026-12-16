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

LOG_FILE = BASE_DIR / "launcher.log"
if sys.stdout is None or sys.stderr is None:
    log_fp = open(LOG_FILE, "a", encoding="utf-8", buffering=1)
    if sys.stdout is None:
        sys.stdout = log_fp
    if sys.stderr is None:
        sys.stderr = log_fp

import uvicorn
from app.config import DOWNLOADS_DIR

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


def open_edge_window():
    for env in ("ProgramFiles(x86)", "ProgramFiles"):
        edge = Path(os.environ.get(env, "")) / "Microsoft/Edge/Application/msedge.exe"
        if edge.is_file():
            cache = BASE_DIR / ".runtime" / "modswitch-edge"
            x, y, width, height = window_bounds(primary_work_area())
            subprocess.run([str(edge), f"--app={URL}", f"--user-data-dir={cache}",
                            f"--window-position={x},{y}", f"--window-size={width},{height}",
                            "--no-first-run", "--disable-background-mode"], check=True)
            return
    raise RuntimeError("ModSwitch requires the Edge WebView2 runtime or Microsoft Edge.")


def main():
    import webview

    ctypes.windll.user32.SetProcessDPIAware()
    title = "ModSwitch · TLauncher"
    handle = ctypes.windll.user32.FindWindowW(None, title)
    if handle:
        ctypes.windll.user32.ShowWindow(handle, 9)
        ctypes.windll.user32.SetForegroundWindow(handle)
        return

    server = None
    thread = None
    if _port_open(HOST, PORT):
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
                "Close it and reopen ModSwitcher.bat. Restarting Windows will also close the old server.",
                title, 0x30)
            return
    else:
        server = uvicorn.Server(uvicorn.Config("app.main:app", host=HOST, port=PORT,
                                               log_config=None, log_level="warning", use_colors=False))
        thread = threading.Thread(target=server.run)
        thread.start()
        for _ in range(100):
            if server.started or not thread.is_alive():
                break
            time.sleep(0.1)
        if not server.started:
            server.should_exit = True
            thread.join()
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
                          storage_path=str(BASE_DIR / ".runtime" / "modswitch-webview"))
        except Exception as exc:
            print(f"WebView2 startup failed: {exc}", file=sys.stderr)
            fallback.set()
        if fallback.is_set():
            open_edge_window()
    finally:
        if server:
            server.should_exit = True
            thread.join()


if __name__ == "__main__":
    main()
