import os
from pathlib import Path


class ProcessCheckError(RuntimeError):
    pass


def windows_processes():
    import win32ts

    return [(pid, name.lower()) for _, pid, name, _ in win32ts.WTSEnumerateProcesses(None, 1, 0)
            if name and name.lower() in {"java.exe", "javaw.exe", "tlauncher.exe", "tlauncher32bit.exe", "tlauncher-win7.exe"}]


def _command_line(pid):
    """Read the JVM startup arguments using a limited-query Windows process handle."""
    import ctypes
    from ctypes import wintypes
    import win32api
    import pywintypes

    class UnicodeString(ctypes.Structure):
        _fields_ = [("length", wintypes.USHORT), ("capacity", wintypes.USHORT), ("data", ctypes.c_void_p)]

    try:
        handle = win32api.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    except pywintypes.error as exc:
        if exc.winerror == 87:  # Process exited after enumeration
            return ""
        raise
    try:
        query = ctypes.windll.ntdll.NtQueryInformationProcess
        size = wintypes.ULONG()
        # ProcessCommandLineInformation returns a UNICODE_STRING and its characters.
        query(ctypes.c_void_p(int(handle)), 60, None, 0, ctypes.byref(size))
        if not 0 < size.value <= 262144:
            raise OSError("Cannot inspect Java process")
        buffer = ctypes.create_string_buffer(size.value)
        status = query(ctypes.c_void_p(int(handle)), 60, buffer, size, ctypes.byref(size))
        if status != 0:
            raise OSError("Java process information unavailable")
        value = UnicodeString.from_buffer(buffer)
        address = value.data or 0
        if not ctypes.addressof(buffer) <= address <= ctypes.addressof(buffer) + len(buffer) - value.length:
            raise OSError("Invalid process information")
        return ctypes.wstring_at(address, value.length // 2)
    finally:
        handle.Close()


def process_snapshot():
    if os.name != "nt":
        return []
    try:
        return [(name, _command_line(pid).lower().replace("/", "\\") if name.startswith("java") else "")
                for pid, name in windows_processes()]
    except Exception as exc:
        raise ProcessCheckError("Windows could not inspect the Java processes. Open ModSwitch under the same account as TLauncher.") from exc


def game_running(mc_root, processes):
    norm = str(mc_root).lower().replace("/", "\\")
    markers = ("--gamedir", "bootstraplauncher", "modlauncher", "net.minecraft.client.main", "knotclient", "launchwrapper")
    return any(norm in args and any(marker in args for marker in markers) for _, args in processes)


def is_minecraft_running(mc_root: Path) -> bool:
    return game_running(mc_root, process_snapshot())


def get_system_memory_gb() -> tuple[float, float]:
    """Return (free_gb, total_gb) physical memory on Windows, or (0.0, 0.0) if unavailable."""
    if os.name != "nt":
        return (0.0, 0.0)
    import ctypes

    class MEMORYSTATUSEX(ctypes.Structure):
        _fields_ = [
            ("dwLength", ctypes.c_ulong),
            ("dwMemoryLoad", ctypes.c_ulong),
            ("ullTotalPhys", ctypes.c_ulonglong),
            ("ullAvailPhys", ctypes.c_ulonglong),
            ("ullTotalPageFile", ctypes.c_ulonglong),
            ("ullAvailPageFile", ctypes.c_ulonglong),
            ("ullTotalVirtual", ctypes.c_ulonglong),
            ("ullAvailVirtual", ctypes.c_ulonglong),
            ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
        ]

    stat = MEMORYSTATUSEX()
    stat.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
    if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):
        gb = 1024 ** 3
        return (round(stat.ullAvailPhys / gb, 2), round(stat.ullTotalPhys / gb, 2))
    return (0.0, 0.0)
