"""Classify gestures from rotation-independent finger geometry."""

from __future__ import annotations

from math import hypot
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from src.hand_tracker import HandResult


def recognize(hand: HandResult) -> str | None:
    points = hand.landmarks
    if len(points) != 21:
        return None

    def distance(first: int, second: int) -> float:
        return hypot(points[first].x - points[second].x, points[first].y - points[second].y)

    scale = distance(0, 9)
    if scale < 1:
        return None

    fingers = tuple(
        distance(tip, base) > 0.82 * (distance(tip, joint) + distance(joint, base))
        and distance(tip, 0) - distance(joint, 0) > scale * 0.12
        for base, joint, tip in ((5, 6, 8), (9, 10, 12), (13, 14, 16), (17, 18, 20))
    )
    thumb_straight = distance(4, 2) > 0.84 * (distance(4, 3) + distance(3, 2))
    thumb_to_index = distance(4, 5)
    thumb_spread = (
        thumb_straight
        and thumb_to_index > scale * 0.4
        and thumb_to_index - distance(3, 5) > scale * 0.08
    )

    if fingers == (True, False, False, False):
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
