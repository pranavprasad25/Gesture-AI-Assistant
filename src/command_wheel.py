"""Open a contextual command wheel and confirm an option with a pinch."""

from dataclasses import dataclass
from math import atan2, hypot, pi

import pyautogui

from src.gesture_recognizer import PinchDetector, recognize
from src.win_desktop import foreground_window, window_application


@dataclass(frozen=True)
class Shortcut:
    label: str
    keys: tuple[str, ...] = ()
    command: str | None = None


_BROWSERS = {"chrome.exe", "msedge.exe", "brave.exe", "firefox.exe", "opera.exe", "vivaldi.exe"}
_BROWSER = (
    Shortcut("Address bar", ("ctrl", "l")), Shortcut("Next tab", ("ctrl", "tab")),
    Shortcut("Restore tab", ("ctrl", "shift", "t")), Shortcut("Previous tab", ("ctrl", "shift", "tab")),
)
_MEDIA = (
    Shortcut("Play / pause", ("playpause",)), Shortcut("Next track", ("nexttrack",)),
    Shortcut("Mute", ("volumemute",)), Shortcut("Previous track", ("prevtrack",)),
)
_DESKTOP = (
    Shortcut("Screenshot", command="Open palm"), Shortcut("Open browser", command="Four fingers"),
    Shortcut("Mute", ("volumemute",)), Shortcut("Play / pause", ("playpause",)),
)


@dataclass
class WheelView:
    title: str
    options: tuple[Shortcut, ...]
    center: tuple[int, int]
    selected: int | None = None


class CommandWheel:
    def __init__(self) -> None:
        self._pinch = PinchDetector()
        self.reset()

    def reset(self) -> None:
        self.view = None
        self.target = None
        self._palm_since = None
        self._last_seen = None
        self._fist_since = None
        self._blocked_pose = None
        self._pinch.reset()

    def update(self, hand, pose, now: float, *, available: bool) -> tuple[bool, Shortcut | None]:
        if not available:
            self.reset()
            return False, None
        if self._blocked_pose:
            if recognize(hand, self._pinch, now=now) == self._blocked_pose:
                return True, None
            self._blocked_pose = None
            self._pinch.reset()
        if self.view is None:
            if pose != "Open palm" or hand is None:
                self._palm_since = self._last_seen = None
                return False, None
            if self._last_seen is None or now - self._last_seen > 0.35:
                self._palm_since = now
                self._opening_hand = hand.handedness
            if hand.handedness != self._opening_hand:
                self._palm_since = now
                self._opening_hand = hand.handedness
            self._last_seen = now
            if now - self._palm_since >= 0.45:
                self._open(hand, now)
            return True, None

        if (now - self._opened_at > 8 or foreground_window() != self.target
                or now - self._last_seen > 0.35 or (hand is not None and hand.handedness != self._opening_hand)):
            self.reset()
            self._blocked_pose = pose
            return True, None
        if hand is None:
            return True, None
        self._last_seen = now
        pose = recognize(hand, self._pinch, now=now)
        if pose == "Point":
            tip = hand.landmarks[8]
            dx, dy = tip.x - self._anchor.x, tip.y - self._anchor.y
            self.view.selected = (int((atan2(dx, -dy) + pi / 4) // (pi / 2)) % 4
                                  if hypot(dx, dy) >= self._deadzone else None)
        elif pose == "Pinch" and self.view.selected is not None:
            choice = self.view.options[self.view.selected]
            self.view = None
            self._last_seen = self._palm_since = None
            self._blocked_pose = "Pinch"
            return True, choice
        if pose == "Fist":
            if self._fist_since is None:
                self._fist_since = now
            elif now - self._fist_since >= 0.18:
                self.reset()
                self._blocked_pose = "Fist"
        else:
            self._fist_since = None
        return True, None

    def _open(self, hand, now: float) -> None:
        self.target = foreground_window()
        if self.target is None:
            return
        application = window_application(self.target)
        title, options = "Desktop", _DESKTOP
        if application in _BROWSERS:
            title, options = "Browser", _BROWSER
        elif application == "spotify.exe":
            title, options = "Spotify", _MEDIA
        self.view = WheelView(title, options, tuple(pyautogui.position()))
        self._anchor = hand.landmarks[8]
        wrist, middle = hand.landmarks[0], hand.landmarks[9]
        self._deadzone = max(10, hypot(wrist.x - middle.x, wrist.y - middle.y) * 0.48)
        self._opened_at = now
