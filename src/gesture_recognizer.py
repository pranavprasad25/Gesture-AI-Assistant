"""Classify gestures from rotation-independent finger geometry."""

from __future__ import annotations

from math import hypot
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from src.hand_tracker import HandResult

_PINCH_CLOSE_RATIO = 0.23
_PINCH_RELEASE_RATIO = 0.36


class PinchDetector:
    """Require pointing before a pinch and use a wider gap to release it."""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self._armed = False
        self._closed = False
        self._handedness = None
        self._last_sample = None

    def update(
        self, handedness: str, now: float, *, pointing: bool, usable: bool, gap: float,
    ) -> bool:
        if not usable or handedness != self._handedness or (
            self._last_sample is not None and now - self._last_sample > 0.35
        ):
            self.reset()
        if not usable:
            return False
        self._handedness = handedness
        self._last_sample = now

        if self._closed:
            if gap < _PINCH_RELEASE_RATIO:
                return True
            self._closed = False
            self._armed = False
        if pointing and gap >= _PINCH_RELEASE_RATIO:
            self._armed = True
        if self._armed and gap <= _PINCH_CLOSE_RATIO:
            self._closed = True
        return self._closed


def recognize(
    hand: HandResult | None, pinch: PinchDetector | None = None, *, now: float = 0.0,
) -> str | None:
    if hand is None or len(hand.landmarks) != 21:
        if pinch is not None:
            pinch.reset()
        return None
    points = hand.landmarks

    def distance(first: int, second: int) -> float:
        return hypot(points[first].x - points[second].x, points[first].y - points[second].y)

    scale = distance(0, 9)
    if scale < 1:
        if pinch is not None:
            pinch.reset()
        return None

    fingers = tuple(
        distance(tip, base) > 0.82 * (distance(tip, joint) + distance(joint, base))
        and distance(tip, 0) - distance(joint, 0) > scale * 0.12
        for base, joint, tip in ((5, 6, 8), (9, 10, 12), (13, 14, 16), (17, 18, 20))
    )
    pointing = fingers == (True, False, False, False)
    if pinch is not None and pinch.update(
        hand.handedness, now, pointing=pointing,
        usable=not any(fingers[1:]) and distance(8, 0) - distance(5, 0) > scale * 0.05,
        gap=distance(4, 8) / scale,
    ):
        return "Pinch"

    thumb_straight = distance(4, 2) > 0.84 * (distance(4, 3) + distance(3, 2))
    thumb_to_index = distance(4, 5)
    thumb_spread = (
        thumb_straight
        and thumb_to_index > scale * 0.4
        and thumb_to_index - distance(3, 5) > scale * 0.08
    )

    if pointing:
        return "Point"
    if fingers == (True, True, False, False):
        return "Peace sign"
    if fingers == (True, True, True, False):
        return "Three fingers"
    if all(fingers):
        return "Open palm" if thumb_spread else "Four fingers"
    if not any(fingers):
        thumb_direction = points[4].y - points[2].y
        if thumb_straight and thumb_direction < -scale * 0.43:
            return "Thumb up"
        if thumb_straight and thumb_direction > scale * 0.43:
            return "Thumb down"
        if not thumb_spread:
            return "Fist"
    return None
