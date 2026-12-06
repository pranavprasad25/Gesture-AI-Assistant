"""Draw a click-through, non-activating Windows overlay."""

import ctypes
import sys
from ctypes import wintypes
from functools import lru_cache

import numpy as np
from PIL import Image, ImageDraw, ImageFont

_PANEL = "#142238"
_HIGHLIGHT = "#27619b"
_TEXT = "#f0f5ff"
_EDGE = "#597ba0"


class _BitmapHeader(ctypes.Structure):
    _fields_ = (
        ("size", wintypes.DWORD), ("width", wintypes.LONG), ("height", wintypes.LONG),
        ("planes", wintypes.WORD), ("bit_count", wintypes.WORD), ("compression", wintypes.DWORD),
        ("image_size", wintypes.DWORD), ("x_pixels_per_meter", wintypes.LONG),
        ("y_pixels_per_meter", wintypes.LONG), ("colors_used", wintypes.DWORD),
        ("important_colors", wintypes.DWORD),
    )


class _Blend(ctypes.Structure):
    _fields_ = (("operation", wintypes.BYTE), ("flags", wintypes.BYTE),
                ("opacity", wintypes.BYTE), ("alpha", wintypes.BYTE))


@lru_cache(maxsize=1)
def _windows_api():
    user = ctypes.WinDLL("user32", use_last_error=True)
    gdi = ctypes.WinDLL("gdi32", use_last_error=True)
    hwnd, handle, hdc = wintypes.HWND, wintypes.HANDLE, wintypes.HDC
    user.CreateWindowExW.argtypes = (
        wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
        ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, hwnd, handle, handle, ctypes.c_void_p,
    )
    user.CreateWindowExW.restype = hwnd
    user.DestroyWindow.argtypes = (hwnd,)
    user.ShowWindow.argtypes = (hwnd, ctypes.c_int)
    user.GetDC.argtypes = (hwnd,)
    user.GetDC.restype = hdc
    user.ReleaseDC.argtypes = (hwnd, hdc)
    user.UpdateLayeredWindow.argtypes = (
        hwnd, hdc, ctypes.POINTER(wintypes.POINT), ctypes.POINTER(wintypes.SIZE),
        hdc, ctypes.POINTER(wintypes.POINT), wintypes.DWORD, ctypes.POINTER(_Blend), wintypes.DWORD,
    )
    gdi.CreateCompatibleDC.argtypes = (hdc,)
    gdi.CreateCompatibleDC.restype = hdc
    gdi.CreateDIBSection.argtypes = (
        hdc, ctypes.POINTER(_BitmapHeader), wintypes.UINT,
        ctypes.POINTER(ctypes.c_void_p), handle, wintypes.DWORD,
    )
    gdi.CreateDIBSection.restype = handle
    gdi.SelectObject.argtypes = (hdc, handle)
    gdi.SelectObject.restype = handle
    gdi.DeleteObject.argtypes = (handle,)
    gdi.DeleteDC.argtypes = (hdc,)
    return user, gdi


@lru_cache(maxsize=6)
def overlay_font(size: int, *, bold: bool = False):
    try:
        return ImageFont.truetype("segoeuib.ttf" if bold else "segoeui.ttf", size)
    except OSError:
        return ImageFont.load_default(size=size)


class DesktopOverlay:
    def __init__(self) -> None:
        self._window = None
        self._visible = False
        self._last_wheel = None
        self._last_ink = None

    def show_image(self, image: Image.Image, origin: tuple[int, int] = (0, 0)) -> None:
        if sys.platform != "win32":
            raise OSError("Desktop overlays require Windows")
        user, gdi = _windows_api()
        if self._window is None:
            # Layered, click-through, topmost, tool window, and no activation.
            style = 0x00080000 | 0x20 | 0x08 | 0x80 | 0x08000000
            self._window = user.CreateWindowExW(
                style, "Static", "Gesture AI overlay", 0x80000000, 0, 0, 1, 1,
                None, None, None, None,
            )
            if not self._window:
                raise ctypes.WinError(ctypes.get_last_error())

        width, height = image.size
        header = _BitmapHeader(ctypes.sizeof(_BitmapHeader), width, -height, 1, 32)
        pixels = np.asarray(image.convert("RGBa"))[:, :, [2, 1, 0, 3]].tobytes()
        screen = user.GetDC(None)
        memory = gdi.CreateCompatibleDC(screen)
        pointer = ctypes.c_void_p()
        bitmap = gdi.CreateDIBSection(screen, ctypes.byref(header), 0, ctypes.byref(pointer), None, 0)
        previous = None
        try:
            if not screen or not memory or not bitmap or not pointer:
                raise OSError("Could not allocate the overlay surface")
            previous = gdi.SelectObject(memory, bitmap)
            if not previous:
                raise OSError("Could not select the overlay surface")
            ctypes.memmove(pointer, pixels, len(pixels))
            position = wintypes.POINT(*origin)
            size = wintypes.SIZE(width, height)
            source = wintypes.POINT(0, 0)
            blend = _Blend(0, 0, 255, 1)
            if not user.UpdateLayeredWindow(
                self._window, screen, ctypes.byref(position), ctypes.byref(size),
                memory, ctypes.byref(source), 0, ctypes.byref(blend), 2,
            ):
                raise ctypes.WinError(ctypes.get_last_error())
            if not self._visible:
                user.ShowWindow(self._window, 4)  # SW_SHOWNOACTIVATE
                self._visible = True
        finally:
            if previous:
                gdi.SelectObject(memory, previous)
            if bitmap:
                gdi.DeleteObject(bitmap)
            if memory:
                gdi.DeleteDC(memory)
            if screen:
                user.ReleaseDC(None, screen)

    def hide(self) -> None:
        if self._visible:
            _windows_api()[0].ShowWindow(self._window, 0)
            self._visible = False
        self._last_wheel = None
        self._last_ink = None

    def close(self) -> None:
        if self._window is not None:
            _windows_api()[0].DestroyWindow(self._window)
            self._window = None
        self._visible = False
        self._last_wheel = None
        self._last_ink = None

    def render_ink(self, ink, *, visible: bool) -> None:
        if not visible:
            self.hide()
            return
        key = ink.revision
        if key != self._last_ink:
            surface = ink.surface()
            if surface is None:
                self.hide()
            else:
                self.show_image(*surface)
            self._last_ink = key
        self._last_wheel = None

    def render_wheel(self, view) -> None:
        self._last_ink = None
        if view is None:
            self.hide()
            return
        key = (view.title, view.center, view.selected)
        if key == self._last_wheel:
            return
        user, _ = _windows_api()
        radius, width, height = 140, 288, 324
        # Clamp to the monitor under the cursor, including monitors left of the primary display.
        user.MonitorFromPoint.argtypes = (wintypes.POINT, wintypes.DWORD)
        user.MonitorFromPoint.restype = wintypes.HANDLE
        monitor = user.MonitorFromPoint(wintypes.POINT(*view.center), 2)
        info = (wintypes.LONG * 10)()
        info[0] = ctypes.sizeof(info)
        user.GetMonitorInfoW.argtypes = (wintypes.HANDLE, ctypes.c_void_p)
        if user.GetMonitorInfoW(monitor, ctypes.byref(info)):
            left, top, right, bottom = info[5:9]
        else:
            left, top, right, bottom = 0, 0, user.GetSystemMetrics(0), user.GetSystemMetrics(1)
        origin = (max(left, min(right - width, view.center[0] - width // 2)),
                  max(top, min(bottom - height, view.center[1] - width // 2)))
        image = Image.new("RGBA", (width, height))
        draw = ImageDraw.Draw(image)
        x = y = width // 2
        bounds = (x - radius, y - radius, x + radius, y + radius)
        positions = ((0, -93), (92, 0), (0, 92), (-92, 0))
        for index, (dx, dy) in enumerate(positions):
            color = _HIGHLIGHT if index == view.selected else _PANEL
            angle = 225 + index * 90
            draw.pieslice(bounds, angle, angle + 90, fill=color, outline=_EDGE, width=2)
            draw.text((x + dx, y + dy), view.options[index].label, fill=_TEXT, anchor="mm", font=overlay_font(14))
        draw.ellipse((x - 38, y - 38, x + 38, y + 38), fill="#0b1422", outline=_EDGE, width=2)
        draw.text((x, y), view.title, fill=_TEXT, anchor="mm", font=overlay_font(14, bold=True))
        draw.rounded_rectangle((17, 292, width - 17, 321), radius=6, fill="#0b1422", outline=_EDGE)
        draw.text((x, 306), "Point, then pinch  /  Fist cancels", fill=_TEXT, anchor="mm", font=overlay_font(13))
        self.show_image(image, origin)
        self._last_wheel = key
