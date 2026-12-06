"""Pinch drawing, a laser pointer, and horizontal slide swipes."""

from math import hypot

from PIL import Image, ImageDraw

from src.actions import GestureHold
from src.command_wheel import Shortcut
from src.gesture_recognizer import PinchDetector, recognize
from src.win_desktop import foreground_window

_INK = "#5ae2ff"
_LASER = "#ff586c"


class AirInk:
    def __init__(self, size: tuple[int, int]) -> None:
        self.size = size
        self.tool = "Pen"
        self._pinch = PinchDetector()
        self._buttons = GestureHold()
        self._strokes: list[list[tuple[int, int]]] = []
        self._image = None
        self._bounds = None
        self._cursor = None
        self.revision = 0
        self.reset_tracking()

    def reset_tracking(self) -> None:
        self._pinch.reset()
        self._buttons.reset()
        self._stroke = None
        self._swipe_anchor = None
        self._swipe_fired = False
        self._set_cursor(None)

    def set_tool(self, tool: str) -> None:
        self.tool = tool
        self._stroke = None
        self._pinch.reset()
        self._set_cursor(None)
        self.revision += 1

    def clear(self) -> None:
        self._strokes.clear()
        self._image = self._bounds = None
        self.reset_tracking()
        self.revision += 1

    def undo(self) -> None:
        if not self._strokes:
            return
        self._strokes.pop()
        self._image = self._bounds = None
        self._stroke = None
        self._pinch.reset()
        for stroke in self._strokes:
            self._draw_segment(stroke[0], stroke[0])
            for start, end in zip(stroke, stroke[1:]):
                self._draw_segment(start, end)
        self.revision += 1

    def snapshot(self) -> Image.Image | None:
        return self._image.copy() if self._image is not None else None

    def surface(self) -> tuple[Image.Image, tuple[int, int]] | None:
        bounds = self._bounds
        if self._cursor:
            bounds = self._include_point(bounds, self._cursor, 15)
        if bounds is None:
            return None
        x, y, right, bottom = bounds
        image = (self._image.crop(bounds) if self._image is not None
                 else Image.new("RGBA", (right - x, bottom - y)))
        if self._cursor:
            dx, dy = self._cursor[0] - x, self._cursor[1] - y
            radius = 8 if self.tool == "Laser" else 4
            color = _LASER if self.tool == "Laser" else _INK
            ImageDraw.Draw(image).ellipse(
                (dx - radius, dy - radius, dx + radius, dy + radius), fill=color, outline="white", width=1,
            )
        return image, (x, y)

    def update(self, hand, frame_size, mouse, dispatcher, now: float) -> None:
        if not dispatcher.enabled:
            self.reset_tracking()
            return
        pose = recognize(hand, self._pinch, now=now)
        if hand is None:
            self.reset_tracking()
            return
        width, height = frame_size
        tip = hand.landmarks[8]
        point = tuple(round(value) for value in mouse.target(tip.x / width, tip.y / height))
        if pose == "Pinch" and self.tool == "Pen":
            self._add_point(point)
        else:
            self._stroke = None
        self._set_cursor(point if pose in ("Point", "Pinch") else None)
        if pose == "Open palm":
            self._track_swipe(hand, width, now, dispatcher)
        else:
            self._swipe_anchor = None
            self._swipe_fired = False

        command = self._buttons.update(pose if pose in ("Four fingers", "Peace sign", "Thumb up") else None, now)
        if command == "Four fingers" and self._image is not None:
            dispatcher.request_screenshot(self.snapshot())
        elif command == "Peace sign":
            self.undo()
        elif command == "Thumb up":
            self.set_tool("Laser" if self.tool == "Pen" else "Pen")

    def _add_point(self, point) -> None:
        if self._stroke is None:
            if len(self._strokes) >= 250:
                return
            self._stroke = []
            self._strokes.append(self._stroke)
        previous = self._stroke[-1] if self._stroke else point
        if self._stroke and (len(self._stroke) >= 2400 or hypot(point[0] - previous[0], point[1] - previous[1]) < 2):
            return
        self._stroke.append(point)
        self._draw_segment(previous, point)
        self.revision += 1

    def _draw_segment(self, start, end) -> None:
        if self._image is None:
            self._image = Image.new("RGBA", self.size)
        draw = ImageDraw.Draw(self._image)
        draw.line((start, end), fill=_INK, width=5)
        draw.ellipse((end[0] - 2, end[1] - 2, end[0] + 2, end[1] + 2), fill=_INK)
        self._bounds = self._include_point(self._include_point(self._bounds, start, 5), end, 5)

    def _include_point(self, bounds, point, padding):
        x, y = point
        around = (x - padding, y - padding, x + padding + 1, y + padding + 1)
        if bounds:
            around = (min(bounds[0], around[0]), min(bounds[1], around[1]),
                      max(bounds[2], around[2]), max(bounds[3], around[3]))
        return max(0, around[0]), max(0, around[1]), min(self.size[0], around[2]), min(self.size[1], around[3])

    def _set_cursor(self, point) -> None:
        if point != self._cursor:
            self._cursor = point
            self.revision += 1

    def _track_swipe(self, hand, width: int, now: float, dispatcher) -> None:
        if self._swipe_fired:
            return
        point = hand.landmarks[0]
        if (self._swipe_anchor is None or now - self._swipe_anchor[1] > 0.75
                or now - self._swipe_sample > 0.25 or hand.handedness != self._swipe_anchor[2]):
            self._swipe_anchor = point, now, hand.handedness, foreground_window()
        self._swipe_sample = now
        origin, _, _, target = self._swipe_anchor
        dx, dy = point.x - origin.x, point.y - origin.y
        if target is not None and abs(dx) >= 0.15 * width and abs(dx) > 1.8 * abs(dy):
            shortcut = Shortcut("Next slide", ("pagedown",)) if dx < 0 else Shortcut("Previous slide", ("pageup",))
            dispatcher.run_shortcut(shortcut, target)
            self._swipe_fired = True
