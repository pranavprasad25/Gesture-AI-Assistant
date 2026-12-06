"""Show a mirrored feed, live status and the active gesture guide."""

import cv2
import numpy as np

from src.actions import CONTROLS, ActionDispatcher
from src.hand_tracker import HandResult
from src.pause_hotkey import PAUSE_SHORTCUT

_CONNECTIONS = (
    (0, 1), (1, 2), (2, 3), (3, 4), (0, 5), (5, 6), (6, 7), (7, 8),
    (5, 9), (9, 10), (10, 11), (11, 12), (9, 13), (13, 14), (14, 15),
    (15, 16), (13, 17), (17, 18), (18, 19), (19, 20), (17, 0),
)
_BACKGROUND = (36, 27, 19)
_TEXT = (245, 240, 233)
_MUTED = (181, 169, 154)
_BLUE = (255, 180, 92)
_POSE_LABELS = {
    "Point": "Index only",
    "Peace sign": "Index + middle",
    "Three fingers": "Index + middle + ring",
    "Four fingers": "Four fingers, thumb tucked",
    "Thumb up": "Thumb up only",
    "Thumb down": "Thumb down only",
}


def _text(image, text, x, y, size=0.5, color=_TEXT, thickness=1) -> None:
    cv2.putText(image, text, (x, y), cv2.FONT_HERSHEY_SIMPLEX, size, color, thickness, cv2.LINE_AA)


class ControlPanel:
    WIDTH = 320

    def __init__(self, dispatcher: ActionDispatcher) -> None:
        self._dispatcher = dispatcher
        self._image = None
        self._camera_width = 0

    def on_click(self, event, x, y, *_args) -> None:
        if event != cv2.EVENT_LBUTTONUP:
            return
        x -= self._camera_width
        if 16 <= x < 304 and 58 <= y < 88:
            self._dispatcher.configure(enabled=not self._dispatcher.enabled)
        if 16 <= x < 304 and 120 <= y < 149:
            mode = tuple(CONTROLS)[(x - 16) // 96]
            self._dispatcher.configure(mode=mode)

    def draw(
        self, frame: np.ndarray, hand: HandResult | None, pose: str | None, fps: float,
        *, global_pause: bool,
    ) -> np.ndarray:
        height, width = frame.shape[:2]
        self._camera_width = width
        shape = (max(height, 412), width + self.WIDTH, 3)
        if self._image is None or self._image.shape != shape:
            self._image = np.empty(shape, dtype=np.uint8)
        image = self._image
        image[height:, :width] = _BACKGROUND
        image[:height, :width] = frame
        if hand:
            points = [(round(point.x), round(point.y)) for point in hand.landmarks]
            preview = image[:height, :width]
            for start, end in _CONNECTIONS:
                cv2.line(preview, points[start], points[end], _BLUE, 1, cv2.LINE_AA)
            for point in points:
                cv2.circle(preview, point, 3, _TEXT, cv2.FILLED, cv2.LINE_AA)

        panel = image[:, width:]
        panel[:] = _BACKGROUND
        state = self._dispatcher
        _text(panel, "Gesture AI Assistant", 16, 26, 0.66, thickness=2)
        _text(panel, f"{fps:.0f} FPS  /  {'Hand detected' if hand else 'Show one hand'}", 16, 46, 0.43, _MUTED)
        cv2.rectangle(panel, (16, 58), (303, 87), (95, 67, 41), cv2.FILLED)
        _text(panel, "Pause actions [Space]" if state.enabled else "Enable actions [Space]", 26, 78)
        _text(panel, "Gesture mode", 16, 109, 0.44, _MUTED)
        for index, mode in enumerate(CONTROLS):
            x = 16 + index * 96
            color = (123, 82, 46) if state.mode == mode else (54, 43, 33)
            cv2.rectangle(panel, (x, 120), (x + 91, 148), color, cv2.FILLED)
            _text(panel, f"{index + 1} {mode}", x + 6, 139, 0.45)
        for index, (gesture, action) in enumerate(CONTROLS[state.mode].items()):
            y = 176 + index * 42
            _text(panel, _POSE_LABELS.get(gesture, gesture), 16, y, 0.53, _BLUE if pose == gesture else _TEXT)
            _text(panel, action, 16, y + 16, 0.43, _MUTED)
        _text(panel, pose or ("No mapped gesture" if hand else "Waiting for a hand"), 16, 317, 0.52, _BLUE)
        if state.status:
            _text(panel, state.status[:43], 16, 342, 0.41)
        shortcut = f"Pause anywhere: {PAUSE_SHORTCUT}" if global_pause else "Global pause unavailable"
        _text(panel, shortcut, 16, 369, 0.45, _BLUE if global_pause else _MUTED)
        _text(panel, "Q or Esc to quit", 16, 391, 0.43, _MUTED)
        return image
