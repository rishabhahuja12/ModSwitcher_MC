import ctypes
import json
import os
import subprocess
from urllib.request import urlopen
import socket
import sys
import threading
import time
import uuid
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE_DIR))


def existing_directory(path):
    """Return an accessible, resolved directory, including through Windows junctions."""
    try:
        resolved = Path(path).expanduser().resolve(strict=True)
        return resolved if resolved.is_dir() else None
    except (OSError, RuntimeError):
        return None


def resolved_file(path):
    """Return an accessible, resolved file path, or None for blocked paths."""
    try:
        resolved = Path(path).expanduser().resolve(strict=True)
        return resolved if resolved.is_file() else None
    except (OSError, RuntimeError):
        return None


def existing_file(path):
    return resolved_file(path) is not None


def write_settings(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".part")
    temporary.write_text(json.dumps(data), encoding="utf-8")
    temporary.replace(path)


def pick_path_dialog(title, initial_folder, *, folders=True):
    """Show the Windows Common Item Dialog for a folder or executable."""
    from ctypes import wintypes

    class GUID(ctypes.Structure):
        _fields_ = [("Data1", ctypes.c_uint32), ("Data2", ctypes.c_uint16),
                    ("Data3", ctypes.c_uint16), ("Data4", ctypes.c_ubyte * 8)]

    class FilterSpec(ctypes.Structure):
        _fields_ = [("name", wintypes.LPCWSTR), ("pattern", wintypes.LPCWSTR)]

    def guid(value):
        return GUID.from_buffer_copy(uuid.UUID(value).bytes_le)

    def method(pointer, index, result, *arguments):
        table = ctypes.cast(pointer, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        return ctypes.WINFUNCTYPE(result, ctypes.c_void_p, *arguments)(table[index])

    # WinDLL returns HRESULTs to this code; OleDLL would raise before we can
    # recognize the normal ERROR_CANCELLED result from the dialog.
    ole32 = ctypes.WinDLL("ole32")
    shell32 = ctypes.WinDLL("shell32")
    ole32.CoInitializeEx.argtypes = [ctypes.c_void_p, wintypes.DWORD]
    ole32.CoInitializeEx.restype = ctypes.c_long
    ole32.CoCreateInstance.argtypes = [ctypes.POINTER(GUID), ctypes.c_void_p,
                                       wintypes.DWORD, ctypes.POINTER(GUID),
                                       ctypes.POINTER(ctypes.c_void_p)]
    ole32.CoCreateInstance.restype = ctypes.c_long
    ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]
    ole32.CoTaskMemFree.restype = None
    set_thread_dpi = ctypes.windll.user32.SetThreadDpiAwarenessContext
    set_thread_dpi.argtypes = [ctypes.c_void_p]
    set_thread_dpi.restype = ctypes.c_void_p
    previous_dpi = set_thread_dpi(ctypes.c_void_p(-4))  # Per Monitor V2
    initialized = ole32.CoInitializeEx(None, 2)  # COINIT_APARTMENTTHREADED
    should_uninitialize = initialized in (0, 1)
    dialog = ctypes.c_void_p()
    shell_item = ctypes.c_void_p()
    result_item = ctypes.c_void_p()
    display_name = wintypes.LPWSTR()
    try:
        clsid = guid("DC1C5A9C-E88A-4DDE-A5A1-60F82A20AEF7")
        iid = guid("D57C7288-D4AD-4768-BE02-9D969532D960")
        hr = ole32.CoCreateInstance(ctypes.byref(clsid), None, 1, ctypes.byref(iid), ctypes.byref(dialog))
        if hr < 0:
            raise OSError(f"Windows folder picker could not start (0x{hr & 0xffffffff:08X}).")

        get_options = method(dialog, 10, ctypes.c_long, ctypes.POINTER(wintypes.DWORD))
        set_options = method(dialog, 9, ctypes.c_long, wintypes.DWORD)
        set_title = method(dialog, 17, ctypes.c_long, wintypes.LPCWSTR)
        show = method(dialog, 3, ctypes.c_long, wintypes.HWND)
        get_result = method(dialog, 20, ctypes.c_long, ctypes.POINTER(ctypes.c_void_p))
        options = wintypes.DWORD()
        get_options(dialog, ctypes.byref(options))
        # FORCEFILESYSTEM | PATHMUSTEXIST | NOCHANGEDIR | DONTADDTORECENT
        flags = 0x40 | 0x800 | 0x8 | 0x02000000
        hr = set_options(dialog, options.value | flags | (0x20 if folders else 0x1000))
        if hr < 0:
            raise OSError(f"Windows folder picker options failed (0x{hr & 0xffffffff:08X}).")
        set_title(dialog, title)
        client = guid("b82a0ec1-4e60-442d-a59b-d0ec0f849633" if folders else
                      "db319e6e-dd58-4919-a4d9-4fc461ac461c")
        method(dialog, 24, ctypes.c_long, ctypes.POINTER(GUID))(dialog, ctypes.byref(client))
        if not folders:
            filters = (FilterSpec * 2)(FilterSpec("TLauncher executable", "TLauncher.exe"),
                                       FilterSpec("Windows applications", "*.exe"))
            method(dialog, 4, ctypes.c_long, wintypes.UINT,
                   ctypes.POINTER(FilterSpec))(dialog, len(filters), filters)

        if initial_folder:
            shell_iid = guid("43826D1E-E718-42EE-BC55-A1E261C37BFE")
            create_item = shell32.SHCreateItemFromParsingName
            create_item.argtypes = [wintypes.LPCWSTR, ctypes.c_void_p, ctypes.POINTER(GUID),
                                   ctypes.POINTER(ctypes.c_void_p)]
            create_item.restype = ctypes.c_long
            hr = create_item(str(initial_folder), None, ctypes.byref(shell_iid), ctypes.byref(shell_item))
            if hr >= 0:
                # SetFolder overrides the shell's remembered location.
                hr = method(dialog, 12, ctypes.c_long, ctypes.c_void_p)(dialog, shell_item)
            if hr < 0:
                raise OSError(f"Windows could not open the starting folder (0x{hr & 0xffffffff:08X}).")

        hr = show(dialog, None)
        if hr == -2147023673:  # HRESULT_FROM_WIN32(ERROR_CANCELLED)
            return None
        if hr < 0:
            raise OSError(f"Windows folder picker failed (0x{hr & 0xffffffff:08X}).")
        hr = get_result(dialog, ctypes.byref(result_item))
        if hr < 0:
            raise OSError(f"Windows could not read the selected folder (0x{hr & 0xffffffff:08X}).")
        get_name = method(result_item, 5, ctypes.c_long, ctypes.c_uint32,
                          ctypes.POINTER(wintypes.LPWSTR))
        hr = get_name(result_item, 0x80058000, ctypes.byref(display_name))  # SIGDN_FILESYSPATH
        if hr < 0:
            raise OSError(f"Windows could not read the selected folder path (0x{hr & 0xffffffff:08X}).")
        return display_name.value
    finally:
        if display_name:
            ole32.CoTaskMemFree(display_name)
        for pointer in (result_item, shell_item, dialog):
            if pointer:
                method(pointer, 2, ctypes.c_ulong)(pointer)
        if should_uninitialize:
            ole32.CoUninitialize()
        if previous_dpi:
            set_thread_dpi(previous_dpi)


def configure_packaged_app():
    """Collect the game paths once, then keep them outside the installed app."""
    if (not getattr(sys, "frozen", False) or "--self-check" in sys.argv
            or "--self-check-default-minecraft" in sys.argv):
        return True
    configured_root = os.environ.get("MODSWITCH_MC_ROOT")
    if configured_root and "--setup" not in sys.argv:
        resolved_root = existing_directory(configured_root)
        if resolved_root is not None:
            os.environ["MODSWITCH_MC_ROOT"] = str(resolved_root)
            return True
        # A stale setting may point at an inaccessible junction. Let setup
        # ask for the actual target folder instead of passing that alias on.
        os.environ.pop("MODSWITCH_MC_ROOT", None)

    settings = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "ModSwitch" / "setup.json"
    try:
        data = json.loads(settings.read_text(encoding="utf-8-sig"))
        if not isinstance(data, dict):
            data = {}
    except (OSError, ValueError, TypeError):
        data = {}

    # Inno Setup writes these staging files after collecting both locations.
    # Import them into the normal per-user settings file on the first app launch.
    staged_root = settings.with_name("minecraft-root.txt")
    staged_launcher = settings.with_name("tlauncher-exe.txt")
    try:
        staged_value = staged_root.read_text(encoding="utf-8-sig").strip()
    except OSError:
        staged_value = ""
    staged_directory = existing_directory(staged_value) if staged_value else None
    if staged_directory is not None:
        data["MODSWITCH_MC_ROOT"] = str(staged_directory)
        try:
            staged_executable = staged_launcher.read_text(encoding="utf-8-sig").strip()
        except OSError:
            staged_executable = ""
        resolved_executable = resolved_file(staged_executable) if staged_executable else None
        if resolved_executable is not None and resolved_executable.suffix.casefold() == ".exe":
            data["MODSWITCH_TLAUNCHER_EXE"] = str(resolved_executable)
        else:
            data.pop("MODSWITCH_TLAUNCHER_EXE", None)
        try:
            write_settings(settings, data)
            staged_root.unlink(missing_ok=True)
            staged_launcher.unlink(missing_ok=True)
        except OSError:
            pass

    saved_root = existing_directory(data.get("MODSWITCH_MC_ROOT", ""))
    if "--setup" not in sys.argv and saved_root is not None:
        data["MODSWITCH_MC_ROOT"] = str(saved_root)
        saved_exe = data.pop("MODSWITCH_TLAUNCHER_EXE", None)
        launcher_exe = resolved_file(saved_exe) if isinstance(saved_exe, str) else None
        if launcher_exe is None or launcher_exe.suffix.casefold() != ".exe":
            launcher_exe = resolved_file(saved_root / "TLauncher.exe")
        if launcher_exe is not None:
            data["MODSWITCH_TLAUNCHER_EXE"] = str(launcher_exe)
        env_data = {key: value for key, value in data.items()
                    if key in {"MODSWITCH_MC_ROOT", "MODSWITCH_TLAUNCHER_EXE"} and isinstance(value, str)}
        os.environ.update(env_data)
        return True

    import win32con
    import win32gui

    initial = Path(os.environ.get("APPDATA", Path.home())) / ".minecraft"
    initial_root = saved_root or existing_directory(initial)
    if initial_root and win32gui.MessageBoxW(
            0, f"Use this Minecraft folder?\n\n{initial_root}",
            "ModSwitch setup", win32con.MB_YESNO | win32con.MB_ICONQUESTION) == win32con.IDYES:
        selected_root = initial_root
    else:
        appdata = Path(os.environ.get("APPDATA", Path.home()))
        initial_folder = existing_directory(appdata / ".minecraft") or existing_directory(appdata)
        try:
            chosen = pick_path_dialog("Select the .minecraft folder used by TLauncher", initial_folder)
        except OSError as exc:
            win32gui.MessageBoxW(0, str(exc), "ModSwitch setup", win32con.MB_OK | win32con.MB_ICONERROR)
            return False
        selected_root = existing_directory(chosen) if chosen else None
    if selected_root is None:
        return False

    launcher_default = Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "TLauncher" / "TLauncher.exe"
    launcher_x86 = Path(os.environ.get("ProgramFiles(x86)", "C:/Program Files (x86)")) / "TLauncher" / "TLauncher.exe"
    saved_launcher = resolved_file(data.get("MODSWITCH_TLAUNCHER_EXE", ""))
    candidates = (saved_launcher, selected_root / "TLauncher.exe", launcher_default, launcher_x86)
    detected_launcher = next((path for path in candidates if path is not None and existing_file(path)), None)
    if detected_launcher is None and win32gui.MessageBoxW(
            0, "Would you like to locate TLauncher.exe now?", "ModSwitch setup",
            win32con.MB_YESNO | win32con.MB_ICONQUESTION) == win32con.IDYES:
        try:
            selected_exe = pick_path_dialog("Select TLauncher.exe", selected_root, folders=False)
        except OSError as exc:
            selected_exe = None
            win32gui.MessageBoxW(0, str(exc), "ModSwitch setup",
                                 win32con.MB_OK | win32con.MB_ICONWARNING)
        detected_launcher = resolved_file(selected_exe) if selected_exe else None

    data = {"MODSWITCH_MC_ROOT": str(selected_root)}
    if detected_launcher is not None and detected_launcher.suffix.casefold() == ".exe":
        data["MODSWITCH_TLAUNCHER_EXE"] = str(detected_launcher)
    write_settings(settings, data)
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
    if len(sys.argv) in (3, 4) and sys.argv[1] in ("--pick-folder-output", "--pick-launcher-output"):
        folders = sys.argv[1] == "--pick-folder-output"
        appdata = Path(os.environ.get("APPDATA", Path.home()))
        start = existing_directory(sys.argv[3]) if len(sys.argv) == 4 else None
        start = start or existing_directory(appdata / ".minecraft") or existing_directory(Path.home())
        try:
            title = "Select the .minecraft folder used by TLauncher" if folders else "Select TLauncher.exe"
            selected = pick_path_dialog(title, start, folders=folders)
            if selected:
                selected = (existing_directory if folders else resolved_file)(selected)
                if selected is None or (not folders and selected.suffix.casefold() != ".exe"):
                    return 2
                Path(sys.argv[2]).write_text(str(selected), encoding="utf-8-sig")
        except OSError:
            return 2
        return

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

    if "--self-check-default-minecraft" in sys.argv:
        default_root = Path(os.environ.get("APPDATA", Path.home())) / ".minecraft"
        resolved_root = existing_directory(default_root)
        if resolved_root is None:
            raise RuntimeError(f"The default Minecraft directory is not accessible: {default_root}")
        print(f"Resolved Minecraft directory: {resolved_root}")
        return

    import uvicorn
    import webview
    if "--self-check" in sys.argv:
        from app.main import app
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
    sys.exit(main())
