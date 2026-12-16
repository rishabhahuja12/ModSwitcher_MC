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
    """Collect the game paths once, then keep them outside the installed app."""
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

    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    initial = Path(os.environ.get("APPDATA", Path.home())) / ".minecraft"
    game_path = tk.StringVar(value=str(initial if initial.is_dir() else ""))
    launcher_default = Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "TLauncher" / "TLauncher.exe"
    launcher_x86 = Path(os.environ.get("ProgramFiles(x86)", "C:/Program Files (x86)")) / "TLauncher" / "TLauncher.exe"
    detected_launcher = next((candidate for candidate in (initial / "TLauncher.exe", launcher_default, launcher_x86)
                              if candidate.is_file()), None)
    launcher_path = tk.StringVar(value=str(detected_launcher) if detected_launcher else "")
    result = {"accepted": False}

    root_window = tk.Tk()
    root_window.title("Set up ModSwitch")
    root_window.geometry("700x520")
    root_window.minsize(620, 480)
    root_window.configure(bg="#f5f6f8")
    root_window.resizable(True, True)
    root_window.columnconfigure(0, weight=1)
    root_window.rowconfigure(1, weight=1)
    try:
        root_window.tk.call("tk", "scaling", 1.15)
    except tk.TclError:
        pass

    style = ttk.Style(root_window)
    if "vista" in style.theme_names():
        style.theme_use("vista")
    style.configure("Page.TFrame", background="#ffffff")
    style.configure("Title.TLabel", background="#ffffff", foreground="#15191e", font=("Segoe UI", 21, "bold"))
    style.configure("Body.TLabel", background="#ffffff", foreground="#5d6670", font=("Segoe UI", 10))
    style.configure("Section.TLabel", background="#ffffff", foreground="#20262d", font=("Segoe UI", 10, "bold"))
    style.configure("Hint.TLabel", background="#ffffff", foreground="#6d7680", font=("Segoe UI", 9))
    style.configure("Continue.TButton", font=("Segoe UI", 10, "bold"), padding=(18, 9))

    banner = ttk.Frame(root_window, padding=(32, 24, 32, 18), style="Page.TFrame")
    banner.grid(row=0, column=0, sticky="ew")
    ttk.Label(banner, text="MODSWITCH   /   FIRST RUN", style="Hint.TLabel").pack(anchor="w", pady=(0, 13))
    ttk.Label(banner, text="Choose your game folders", style="Title.TLabel").pack(anchor="w")
    ttk.Label(banner, text="We’ll use these locations to manage your mod profiles and open TLauncher.",
              style="Body.TLabel", wraplength=620).pack(anchor="w", pady=(8, 0))

    page = ttk.Frame(root_window, padding=(32, 22, 32, 22), style="Page.TFrame")
    page.grid(row=1, column=0, sticky="nsew", padx=18, pady=(0, 18))
    page.columnconfigure(0, weight=1)
    ttk.Label(page, text="Minecraft game directory", style="Section.TLabel").grid(row=0, column=0, sticky="w")
    ttk.Label(page, text="Select the .minecraft folder used by your TLauncher installation.",
              style="Hint.TLabel").grid(row=1, column=0, sticky="w", pady=(4, 8))
    game_entry = ttk.Entry(page, textvariable=game_path)
    game_entry.grid(row=2, column=0, sticky="ew", ipady=6)
    status = ttk.Label(page, text="", style="Hint.TLabel")
    status.grid(row=3, column=0, sticky="w", pady=(5, 18))

    ttk.Label(page, text="TLauncher executable", style="Section.TLabel").grid(row=4, column=0, sticky="w")
    ttk.Label(page, text="Optional if TLauncher.exe is inside your selected game directory.",
              style="Hint.TLabel").grid(row=5, column=0, sticky="w", pady=(4, 8))
    launcher_entry = ttk.Entry(page, textvariable=launcher_path)
    launcher_entry.grid(row=6, column=0, sticky="ew", ipady=6)
    launcher_status = ttk.Label(page, text="", style="Hint.TLabel")
    launcher_status.grid(row=7, column=0, sticky="w", pady=(5, 0))

    footer = ttk.Frame(root_window, padding=(26, 0, 26, 22), style="Page.TFrame")
    footer.grid(row=2, column=0, sticky="ew", padx=18, pady=(0, 18))
    footer.columnconfigure(0, weight=1)
    ttk.Label(footer, text="Your selection is saved on this PC and can be changed later.",
              style="Hint.TLabel").grid(row=0, column=0, sticky="w")
    continue_button = ttk.Button(footer, text="Continue", style="Continue.TButton")
    continue_button.grid(row=0, column=1, sticky="e", padx=(12, 0))

    def update_status(*_):
        selected = Path(game_path.get()).expanduser()
        valid = bool(game_path.get().strip()) and selected.is_dir()
        status.configure(text=("Folder found" if valid else "Choose an existing Minecraft folder."))
        launcher = Path(launcher_path.get()).expanduser() if launcher_path.get().strip() else selected / "TLauncher.exe"
        launcher_status.configure(text=(f"Found: {launcher}" if launcher.is_file() else
                                        "No executable selected. You can set it later in the game folder."))
        continue_button.configure(state="normal" if valid else "disabled")

    def browse_game():
        selected = filedialog.askdirectory(parent=root_window, title="Select the Minecraft game directory",
                                           initialdir=game_path.get() or str(Path.home()), mustexist=True)
        if selected:
            game_path.set(selected)
            adjacent = Path(selected) / "TLauncher.exe"
            launcher_path.set(str(adjacent) if adjacent.is_file() else "")

    def browse_launcher():
        selected = filedialog.askopenfilename(parent=root_window, title="Select TLauncher.exe",
                                              initialdir=str(Path.home()),
                                              filetypes=(("TLauncher executable", "TLauncher.exe"),
                                                         ("Windows applications", "*.exe")))
        if selected:
            launcher_path.set(selected)

    ttk.Button(page, text="Browse…", command=browse_game).grid(row=2, column=1, padx=(10, 0), ipady=3)
    ttk.Button(page, text="Browse…", command=browse_launcher).grid(row=6, column=1, padx=(10, 0), ipady=3)

    def finish():
        selected = Path(game_path.get()).expanduser().resolve()
        if not selected.is_dir():
            messagebox.showerror("Folder not found", "Choose an existing Minecraft folder to continue.", parent=root_window)
            return
        data = {"MODSWITCH_MC_ROOT": str(selected)}
        exe_text = launcher_path.get().strip()
        if exe_text:
            executable = Path(exe_text).expanduser().resolve()
            if not executable.is_file() or executable.suffix.casefold() != ".exe":
                messagebox.showerror("TLauncher not found", "Select an existing TLauncher .exe file, or clear the field to use the game folder.", parent=root_window)
                return
            data["MODSWITCH_TLAUNCHER_EXE"] = str(executable)
        elif (selected / "TLauncher.exe").is_file():
            data["MODSWITCH_TLAUNCHER_EXE"] = str(selected / "TLauncher.exe")
        result.update(accepted=True, data=data)
        root_window.destroy()

    continue_button.configure(command=finish)
    root_window.bind("<Return>", lambda _event: finish() if str(continue_button['state']) != "disabled" else None)
    root_window.bind("<Escape>", lambda _event: root_window.destroy())
    root_window.update_idletasks()
    width, height = root_window.winfo_width(), root_window.winfo_height()
    x = (root_window.winfo_screenwidth() - width) // 2
    y = (root_window.winfo_screenheight() - height) // 2
    root_window.geometry(f"{width}x{height}+{x}+{y}")
    game_path.trace_add("write", update_status)
    launcher_path.trace_add("write", update_status)
    update_status()
    root_window.mainloop()
    if not result["accepted"]:
        return False
    data = result["data"]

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
