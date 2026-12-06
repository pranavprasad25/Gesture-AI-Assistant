"""Receive the Windows-wide pause shortcut on its own message thread."""

from __future__ import annotations

import ctypes
import logging
import sys
from ctypes import wintypes
from threading import Event, Thread

PAUSE_SHORTCUT = "Ctrl+Alt+P"

_MOD_ALT = 0x0001
_MOD_CONTROL = 0x0002
_MOD_NOREPEAT = 0x4000
_HOTKEY_ID = 1
_WM_HOTKEY = 0x0312
_WM_QUIT = 0x0012

logger = logging.getLogger(__name__)


def _load_user32():
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    message_pointer = ctypes.POINTER(wintypes.MSG)
    user32.RegisterHotKey.argtypes = (wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT)
    user32.RegisterHotKey.restype = wintypes.BOOL
    user32.UnregisterHotKey.argtypes = (wintypes.HWND, ctypes.c_int)
    user32.UnregisterHotKey.restype = wintypes.BOOL
    user32.PeekMessageW.argtypes = (message_pointer, wintypes.HWND, wintypes.UINT, wintypes.UINT, wintypes.UINT)
    user32.PeekMessageW.restype = wintypes.BOOL
    user32.GetMessageW.argtypes = (message_pointer, wintypes.HWND, wintypes.UINT, wintypes.UINT)
    user32.GetMessageW.restype = wintypes.BOOL
    user32.PostThreadMessageW.argtypes = (
        wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM,
    )
    user32.PostThreadMessageW.restype = wintypes.BOOL
    return user32


class GlobalPauseHotkey:
    """Deliver pause requests without attaching to OpenCV's event loop."""

    def __init__(self) -> None:
        self._ready = Event()
        self._registered = Event()
        self._pause_requested = Event()
        self._thread = None
        self._user32 = None

    @property
    def available(self) -> bool:
        return self._registered.is_set()

    def take_pause_request(self) -> bool:
        if not self._pause_requested.is_set():
            return False
        self._pause_requested.clear()
        return True

    def __enter__(self) -> GlobalPauseHotkey:
        if sys.platform != "win32":
            return self
        try:
            self._user32 = _load_user32()
        except OSError as error:
            logger.warning("Global pause is unavailable: %s", error)
            return self

        self._thread = Thread(target=self._listen, name="global-pause", daemon=True)
        self._thread.start()
        self._ready.wait()
        return self

    def _listen(self) -> None:
        user32 = self._user32
        message = wintypes.MSG()
        registered = False
        try:
            # Create the queue before advertising readiness to the shutdown caller.
            user32.PeekMessageW(ctypes.byref(message), None, 0, 0, 0)
            modifiers = _MOD_CONTROL | _MOD_ALT | _MOD_NOREPEAT
            registered = user32.RegisterHotKey(None, _HOTKEY_ID, modifiers, ord("P"))
            if not registered:
                logger.warning("Could not register %s for global pause (Windows error %d).",
                               PAUSE_SHORTCUT, ctypes.get_last_error())
                return

            self._registered.set()
            self._ready.set()
            while True:
                status = user32.GetMessageW(ctypes.byref(message), None, 0, 0)
                if status <= 0:
                    if status < 0:
                        logger.warning("Global pause listener stopped (Windows error %d).",
                                       ctypes.get_last_error())
                    return
                if message.message == _WM_HOTKEY and message.wParam == _HOTKEY_ID:
                    self._pause_requested.set()
        finally:
            if registered:
                user32.UnregisterHotKey(None, _HOTKEY_ID)
            self._registered.clear()
            self._ready.set()

    def __exit__(self, *_exc: object) -> None:
        thread = self._thread
        if thread is None:
            return
        if self.available and not self._user32.PostThreadMessageW(thread.native_id, _WM_QUIT, 0, 0):
            logger.warning("Could not stop the global pause listener (Windows error %d).",
                           ctypes.get_last_error())
        thread.join(timeout=1)
