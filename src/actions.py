"""Gesture modes and native action dispatch."""

from __future__ import annotations

import os
import subprocess
import sys
import time
import webbrowser
import winsound
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from math import ceil
from pathlib import Path
from shutil import which
from typing import TYPE_CHECKING

import pyautogui
from PIL import Image, ImageGrab

from src.command_wheel import Shortcut
from src.desktop_settings import DEFAULT_CLICK_HOLD, DesktopSettings, settings_path
from src.gesture_recognizer import PinchDetector, recognize
from src.mouse_controller import MouseController
from src.win_desktop import foreground_window

if TYPE_CHECKING:
    from src.hand_tracker import HandResult

CONTROLS = {
    "Pointer": {
        "Point": "Move cursor",
        "Peace sign": "Left click",
        "Three fingers": "Move hand up or down to scroll",
    },
    "Media": {
        "Fist": "Play / pause",
        "Thumb up": "Volume up",
        "Thumb down": "Volume down",
    },
    "Tools": {
        "Open palm": "Save screenshot",
        "Four fingers": "Open Chrome",
    },
}
_CLICK_POSES = ("Peace sign", "Pinch")
_MEDIA_KEYS = {"Fist": "playpause", "Thumb up": "volumeup", "Thumb down": "volumedown"}


class GestureHold:
    """Require a stable pose and fire discrete actions once per hold."""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self._candidate = None
        self._since = 0.0
        self._fired = None
        self._last_sample = None
        self.progress = 0.0

    @property
    def latched(self) -> bool:
        return self._candidate is not None and self._candidate == self._fired

    def update(self, pose: str | None, now: float, *, click_hold: float = DEFAULT_CLICK_HOLD) -> str | None:
        if self._last_sample is not None and now - self._last_sample > 0.35:
            self._candidate = None
            self._since = now
        self._last_sample = now
        if pose != self._candidate:
            self._candidate = pose
            self._since = now
        if pose == "Point" and self._fired == "Pinch":
            self._fired = None
        delay = 0.22
        if pose == "Point":
            delay = 0.065
        elif pose in _CLICK_POSES:
            delay = click_hold
        elapsed = now - self._since
        self.progress = min(1.0, elapsed / delay) if pose is not None else 0.0
        if self.latched:
            self.progress = 1.0
        if elapsed < delay:
            return None
        if pose != self._fired:
            self._fired = None
        if pose in ("Point", "Three fingers"):
            return pose
        if pose is not None and pose != self._fired:
            self._fired = pose
            return pose
        return None


class ActionDispatcher:
    def __init__(self, mouse: MouseController, settings: DesktopSettings | None = None) -> None:
        self.mouse = mouse
        self._settings = settings or DesktopSettings()
        self.mode = "Pointer"
        self.enabled = False
        self.status = ""
        self._hold = GestureHold()
        self._pinch = PinchDetector()
        self._hand = None
        self._executor = ThreadPoolExecutor(max_workers=1)
        self._screenshot = None
        self._study_until = None

    @property
    def hold_feedback(self) -> tuple[float, bool]:
        return self._hold.progress, self._hold.latched

    @property
    def study_label(self) -> str:
        if self._study_until is None:
            return ""
        minutes, seconds = divmod(max(0, ceil(self._study_until - time.monotonic())), 60)
        return f"Study timer  {minutes:02d}:{seconds:02d}"

    def reset_tracking(self) -> None:
        self.mouse.reset_pointer()
        self.mouse.reset_scroll()
        self._hold.reset()
        self._pinch.reset()
        self._hand = None

    def recognize_pose(self, hand: HandResult | None) -> str | None:
        if self.enabled and self.mode == "Pointer" and self._settings.pinch_click:
            return recognize(hand, self._pinch, now=time.monotonic())
        return recognize(hand)

    def configure(self, *, mode: str | None = None, enabled: bool | None = None) -> None:
        if mode is not None:
            self.mode = mode
        if enabled is not None:
            self.enabled = enabled
        self.status = ""
        self.reset_tracking()

    def pause(self, reason: str) -> None:
        self.configure(enabled=False)
        self.status = reason

    def run_shortcut(self, shortcut: Shortcut, target: int | None = None) -> None:
        if not self.enabled:
            return
        if target is not None and target != foreground_window():
            self.status = "Shortcut canceled. Window changed."
            return
        try:
            if shortcut.command is not None:
                self._execute(shortcut.command, 0, 0, 0)
            elif shortcut.keys:
                pyautogui.hotkey(*shortcut.keys)
                self.status = shortcut.label
        except pyautogui.FailSafeException:
            self.pause("Actions paused by mouse fail-safe")
        except Exception as error:
            self.status = f"Action failed: {error}"

    def request_screenshot(self, annotation: Image.Image | None = None) -> None:
        if self._screenshot is not None:
            return
        self._screenshot = self._executor.submit(save_screenshot, annotation)
        self._saving_annotation = annotation is not None
        self.status = "Saving annotated screenshot..." if self._saving_annotation else "Saving screenshot..."

    def mix(self, mode: str, steps: int) -> None:
        if not self.enabled or steps == 0:
            return
        try:
            if mode == "Volume":
                pyautogui.press("volumeup" if steps > 0 else "volumedown", presses=abs(steps))
                self.status = "Volume up" if steps > 0 else "Volume down"
            elif mode == "Scroll":
                pyautogui.scroll(steps)
                self.status = "Scrolled up" if steps > 0 else "Scrolled down"
        except pyautogui.FailSafeException:
            self.pause("Actions paused by mouse fail-safe")
        except Exception as error:
            self.status = f"Mixer failed: {error}"

    def update(
        self, pose: str | None, handedness: str | None, x: float = 0.0, y: float = 0.0,
        scroll_y: float = 0.0,
    ) -> None:
        if self._study_until is not None and time.monotonic() >= self._study_until:
            self._study_until = None
            self.status = "Study timer complete"
            try:
                winsound.MessageBeep()
            except RuntimeError:
                logger.info("Study timer finished without a notification sound")

        if self._screenshot is not None and self._screenshot.done():
            try:
                message = f"Saved {self._screenshot.result().name}"
            except Exception as error:
                message = f"Screenshot failed: {error}"
                logger.warning("%s", message)
            self._screenshot = None
            if self.enabled or self._saving_annotation:
                self.status = message

        if not self.enabled:
            return
        if handedness is not None and self._hand is not None and handedness != self._hand:
            self.reset_tracking()
        if handedness is not None:
            self._hand = handedness
        pinch_enabled = pose == "Pinch" and self.mode == "Pointer" and self._settings.pinch_click
        if pose not in CONTROLS[self.mode] and not pinch_enabled:
            pose = None
        command = self._hold.update(pose, time.monotonic(), click_hold=self._settings.click_hold)
        if pose != "Point":
            self.mouse.reset_pointer()
        if pose != "Three fingers":
            self.mouse.reset_scroll()
        if command is None:
            return
        try:
            self._execute(command, x, y, scroll_y)
        except pyautogui.FailSafeException:
            self.pause("Actions paused by mouse fail-safe")
        except Exception as error:
            self.status = f"Action failed: {error}"

    def _execute(self, command: str, x: float, y: float, scroll_y: float) -> None:
        if command == "Point":
            self.mouse.move(x, y)
        elif command in _CLICK_POSES:
            self.mouse.click()
            self.status = "Left click"
        elif command == "Three fingers":
            self.status = self.mouse.scroll(scroll_y) or self.status
        elif command in _MEDIA_KEYS:
            pyautogui.press(_MEDIA_KEYS[command])
            self.status = CONTROLS["Media"][command]
        elif command == "Open palm":
            self.request_screenshot()
        elif command == "Four fingers":
            self.status = open_browser()
        elif command == "Study setup":
            subprocess.Popen(["notepad.exe"])
            open_browser()
            self._study_until = time.monotonic() + 25 * 60
            self.status = "Study setup opened"

    def close(self) -> None:
        self._executor.shutdown()


def save_screenshot(annotation: Image.Image | None = None) -> Path:
    root = settings_path().parent if getattr(sys, "frozen", False) else Path()
    directory = root / "screenshots"
    directory.mkdir(parents=True, exist_ok=True)
    prefix = "air_ink" if annotation is not None else "screenshot"
    filename = datetime.now().strftime(f"{prefix}_%Y%m%d_%H%M%S_%f.png")
    path = directory / filename
    if annotation is None:
        pyautogui.screenshot().save(path)
    else:
        screenshot = ImageGrab.grab(include_layered_windows=False).convert("RGBA")
        screenshot.alpha_composite(annotation)
        screenshot.convert("RGB").save(path)
    return path


def open_browser() -> str:
    candidates = [which("chrome"), which("google-chrome")]
    for variable in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
        directory = os.environ.get(variable)
        if directory:
            candidates.append(str(Path(directory) / "Google/Chrome/Application/chrome.exe"))
    for path in candidates:
        if path and Path(path).is_file():
            subprocess.Popen([path])
            return "Opened Chrome"
    if webbrowser.open("https://www.google.com/"):
        return "Opened default browser"
    raise RuntimeError("Could not open a browser")
