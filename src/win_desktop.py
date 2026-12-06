"""Identify the Windows window currently receiving input."""

import ctypes
import sys
from ctypes import wintypes
from functools import lru_cache
from pathlib import PureWindowsPath


@lru_cache(maxsize=1)
def _apis():
    user = ctypes.WinDLL("user32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    user.GetForegroundWindow.restype = wintypes.HWND
    user.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
    kernel.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.QueryFullProcessImageNameW.argtypes = (
        wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD),
    )
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    return user, kernel


def foreground_window() -> int | None:
    return _apis()[0].GetForegroundWindow() if sys.platform == "win32" else None


def window_application(window: int) -> str:
    user, kernel = _apis()
    pid = wintypes.DWORD()
    user.GetWindowThreadProcessId(window, ctypes.byref(pid))
    process = kernel.OpenProcess(0x1000, False, pid.value)
    if not process:
        return ""
    try:
        path = ctypes.create_unicode_buffer(32768)
        length = wintypes.DWORD(len(path))
        if kernel.QueryFullProcessImageNameW(process, 0, path, ctypes.byref(length)):
            return PureWindowsPath(path.value).name.lower()
        return ""
    finally:
        kernel.CloseHandle(process)
