"""Teach and replay deliberate, camera-relative fingertip paths."""

from dataclasses import dataclass
from math import hypot

import numpy as np

from src.command_wheel import Shortcut
from src.win_desktop import foreground_window

SHORTCUTS = (
    Shortcut("Study setup", command="Study setup"),
    Shortcut("Screenshot", command="Open palm"),
    Shortcut("Open browser", command="Four fingers"),
    Shortcut("Play / pause", ("playpause",)),
    Shortcut("Next tab", ("ctrl", "tab")),
    Shortcut("Previous tab", ("ctrl", "shift", "tab")),
    Shortcut("Task view", ("win", "tab")),
)
SLOT_COUNT = 3
EXAMPLE_COUNT = 3
_POINT_COUNT = 24


@dataclass(frozen=True)
class GestureBinding:
    action: int
    examples: tuple[tuple[tuple[float, float], ...], ...]


def load_bindings(saved) -> dict[int, GestureBinding]:
    bindings = {}
    if not isinstance(saved, dict):
        return bindings
    for index in range(SLOT_COUNT):
        entry = saved.get(str(index))
        if not isinstance(entry, dict):
            continue
        action, examples = entry.get("action"), entry.get("examples")
        if type(action) is not int or not 0 <= action < len(SHORTCUTS):
            continue
        if not isinstance(examples, list) or len(examples) != EXAMPLE_COUNT:
            continue
        if not all(isinstance(trace, list) and len(trace) == _POINT_COUNT and all(
            isinstance(point, list) and len(point) == 2 and all(
                type(value) in (int, float) and -1 <= value <= 1 for value in point
            ) for point in trace
        ) for trace in examples):
            continue
        bindings[index] = GestureBinding(action, tuple(tuple(tuple(point) for point in trace) for trace in examples))
    return bindings


def normalize_trace(points):
    if len(points) < 7:
        return None
    coordinates = np.asarray(points)
    lengths = np.hypot(*(np.diff(coordinates, axis=0).T))
    distance = np.r_[0.0, np.cumsum(lengths)]
    span = float(np.ptp(coordinates, axis=0).max())
    if span < 0.08 or distance[-1] < 0.12:
        return None
    step = np.linspace(0.0, distance[-1], _POINT_COUNT)
    sampled = np.column_stack([np.interp(step, distance, axis) for axis in coordinates.T])
    centered = (sampled - sampled.mean(axis=0)) / span
    return tuple(tuple(map(float, point)) for point in centered)


def _distance(first, second) -> float:
    return float(np.linalg.norm(np.asarray(first) - second, axis=1).mean())


def match_trace(trace, bindings: dict[int, GestureBinding]) -> Shortcut | None:
    if trace is None or not bindings:
        return None
    # Two training examples must support a match, and a close runner-up stays ambiguous.
    ranking = sorted((sorted(_distance(trace, example) for example in binding.examples)[1], index)
                     for index, binding in bindings.items())
    score, slot = ranking[0]
    if score > 0.17 or (len(ranking) > 1 and ranking[1][0] - score < 0.04):
        return None
    return SHORTCUTS[bindings[slot].action]


class TraceCapture:
    def __init__(self, now: float, hand: str | None = None) -> None:
        self.armed_at = now
        self.hand = hand
        self.started = None
        self.last_point_at = None
        self.points = []

    def update(self, hand, pose, size: int, now: float) -> bool:
        """Return true when this recording is over."""
        if self.started is None and now - self.armed_at > 5:
            return True
        if self.started is not None and (now - self.started > 2.6 or now - self.last_point_at > 0.24):
            return True
        if hand is not None and pose == "Point" and (self.hand is None or self.hand == hand.handedness):
            if self.started is None:
                self.started = now
                self.hand = hand.handedness
            if self.last_point_at is None or now - self.last_point_at >= 0.018:
                tip = hand.landmarks[8]
                point = tip.x / size, tip.y / size
                if not self.points or hypot(point[0] - self.points[-1][0], point[1] - self.points[-1][1]) >= 0.003:
                    self.points.append(point)
                self.last_point_at = now
        return False


class GestureStudio:
    def __init__(self, bindings: dict[int, GestureBinding]) -> None:
        self.bindings = bindings
        self.select(0)

    def select(self, slot: int) -> None:
        self.slot = slot
        binding = self.bindings.get(slot)
        self.action = binding.action if binding else 0
        self.examples = list(binding.examples) if binding else []
        self.capture = None
        self.message = "Point, draw the motion, then lower your hand."

    def start(self, now: float) -> None:
        if len(self.examples) == EXAMPLE_COUNT:
            self.examples.clear()
        self.capture = TraceCapture(now)
        self.message = "Point to start this sample."

    def update(self, hand, pose, size: int, now: float) -> None:
        if self.capture is None:
            return
        if not self.capture.update(hand, pose, size, now):
            if self.capture.started is not None:
                self.message = "Drawing... lower your hand when done."
            return
        trace = normalize_trace(self.capture.points)
        self.capture = None
        if trace is None:
            self.message = "Try again with a larger, continuous motion."
        elif any(_distance(trace, example) > 0.24 for example in self.examples):
            self.message = "Try again. Match the earlier motion."
        else:
            self.examples.append(trace)
            self.message = ("Save this gesture when ready." if len(self.examples) == EXAMPLE_COUNT
                            else "Sample saved. Record the same motion again.")

    def save(self) -> bool:
        if self.capture is not None or len(self.examples) != EXAMPLE_COUNT:
            self.message = "Record three matching examples first."
            return False
        self.bindings[self.slot] = GestureBinding(self.action, tuple(self.examples))
        self.message = "Gesture saved."
        return True

    def clear(self) -> bool:
        removed = self.bindings.pop(self.slot, None)
        self.select(self.slot)
        return removed is not None


class LearnedGestureInput:
    def __init__(self, bindings: dict[int, GestureBinding]) -> None:
        self.bindings = bindings
        self.reset()

    def reset(self) -> None:
        self.capture = None
        self.target = None
        self.message = ""
        self._arming = None
        self._last_sample = None
        self._released = False

    def update(self, hand, pose, size: int, now: float, *, available: bool) -> tuple[bool, Shortcut | None]:
        if not available or not self.bindings:
            self.reset()
            return False, None
        if self.capture is not None:
            if foreground_window() != self.target:
                self.reset()
                return True, None
            if not self._released:
                if pose == "Four fingers" and now - self.capture.armed_at <= 5:
                    return True, None
                self._released = True
            done = self.capture.update(hand, pose, size, now)
            if not done:
                self.message = ("Point and draw your gesture." if self.capture.started is None
                                else "Drawing... lower your hand when done.")
                return True, None
            shortcut = match_trace(normalize_trace(self.capture.points), self.bindings)
            self.capture = None
            self.message = "" if shortcut else "Gesture did not match. Try again."
            self._arming = None
            return True, shortcut
        if pose != "Four fingers" or hand is None:
            self._arming = None
            return False, None
        if self._arming is None or self._arming[0] != hand.handedness or now - self._last_sample > 0.35:
            self._arming = hand.handedness, now
        self._last_sample = now
        if now - self._arming[1] >= 0.45:
            target = foreground_window()
            if target is not None:
                self.capture = TraceCapture(now, hand.handedness)
                self.target = target
                self._released = False
                self.message = "Point and draw your gesture."
        return True, None
