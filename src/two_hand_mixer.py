"""Keep pointer control on one hand while the other adjusts volume or scrolls."""

from math import trunc

from src.gesture_recognizer import PinchDetector, recognize

_MODES = ("Off", "Volume", "Scroll")


class TwoHandMixer:
    def __init__(self) -> None:
        self.mode = "Off"
        self.primary_hand = "Right"
        self._pinch = PinchDetector()
        self.reset()

    @property
    def enabled(self) -> bool:
        return self.mode != "Off"

    def cycle_mode(self) -> None:
        self.mode = _MODES[(_MODES.index(self.mode) + 1) % len(_MODES)]
        self.reset()

    def switch_pointer(self) -> None:
        self.primary_hand = "Left" if self.primary_hand == "Right" else "Right"
        self.reset()

    def reset(self) -> None:
        self._pinch.reset()
        self._anchor = None
        self._last_step = None

    def select_hands(self, hands) -> tuple:
        by_side = {side: [hand for hand in hands if hand.handedness == side] for side in ("Left", "Right")}
        primary = by_side[self.primary_hand]
        secondary = by_side["Left" if self.primary_hand == "Right" else "Right"]
        return primary[0] if len(primary) == 1 else None, secondary[0] if len(secondary) == 1 else None

    def update(self, secondary, primary_pose, height: int, now: float, *, available: bool) -> int:
        if not self.enabled or not available or primary_pose != "Point" or secondary is None:
            self.reset()
            return 0
        if recognize(secondary, self._pinch, now=now) != "Pinch":
            self._anchor = None
            return 0

        y = secondary.landmarks[8].y / height
        if self._anchor is None:
            self._anchor = y
            self._last_step = now
            return 0
        if now - self._last_step < 0.06:
            return 0
        distance = 0.022 if self.mode == "Volume" else 0.033
        requested = trunc((self._anchor - y) / distance)
        steps = max(-4, min(4, requested))
        if steps:
            self._last_step = now
            self._anchor = y if requested != steps else self._anchor - steps * distance
        return steps
