"""Draw the desktop preview, controls, and calibration guide."""

from functools import lru_cache
from time import monotonic

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from src.actions import CONTROLS, ActionDispatcher
from src.air_ink import AirInk
from src.desktop_settings import (
    CLICK_HOLD_RANGE, MAX_CAMERA_INDEX, REACH_RANGE, SENSITIVITY_RANGE, DesktopSettings,
)
from src.face_memory import FaceAction, FaceView
from src.gesture_studio import EXAMPLE_COUNT, SHORTCUTS, SLOT_COUNT, GestureStudio
from src.hand_tracker import HandResult
from src.pause_hotkey import PAUSE_SHORTCUT
from src.two_hand_mixer import TwoHandMixer

_CONNECTIONS = (
    (0, 1), (1, 2), (2, 3), (3, 4), (0, 5), (5, 6), (6, 7), (7, 8),
    (5, 9), (9, 10), (10, 11), (11, 12), (9, 13), (13, 14), (14, 15),
    (15, 16), (13, 17), (17, 18), (18, 19), (19, 20), (17, 0),
)
_BACKGROUND = (36, 27, 19)
_TEXT = (245, 240, 233)
_MUTED = (181, 169, 154)
_BLUE = (255, 180, 92)
_GREEN = (170, 225, 108)
_MATCH = (78, 56, 32)
_RING_TRACK = (122, 94, 62)
_POSE_MODES = {pose: mode for mode, gestures in CONTROLS.items() for pose in gestures}
_POSE_MODES["Pinch"] = "Pointer"
_BUTTON = (95, 67, 41)
_SLIDERS = (
    ("Reach", "reach", REACH_RANGE, 155),
    ("Sensitivity", "sensitivity", SENSITIVITY_RANGE, 212),
    ("Click hold", "click_hold", CLICK_HOLD_RANGE, 269),
)
_SLIDER_LEFT = 25
_SLIDER_RIGHT = 294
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


def _button(image, text, x1, y1, x2, y2, color=_BUTTON) -> None:
    cv2.rectangle(image, (x1, y1), (x2, y2), color, cv2.FILLED)
    _text(image, text, x1 + 9, y1 + 20, 0.46)


def _hold_ring(panel, x: int, y: int, progress: float, latched: bool) -> None:
    center = (x, y)
    cv2.circle(panel, center, 12, _RING_TRACK, 2, cv2.LINE_AA)
    if progress >= 1:
        cv2.circle(panel, center, 12, _GREEN, 2, cv2.LINE_AA)
    elif progress > 0:
        cv2.ellipse(panel, center, (12, 12), -90, 0, 360 * progress, _BLUE, 2, cv2.LINE_AA)
    if latched:
        cv2.line(panel, (x - 5, y), (x - 1, y + 4), _GREEN, 2, cv2.LINE_AA)
        cv2.line(panel, (x - 1, y + 4), (x + 5, y - 4), _GREEN, 2, cv2.LINE_AA)


_FACE_BUTTON_TOP = 483
_FACE_BUTTON_BOTTOM = 512


@lru_cache(maxsize=1)
def _name_image(name: str) -> np.ndarray:
    for filename in ("Nirmala.ttc", "Nirmala.ttf", "segoeui.ttf"):
        try:
            font = ImageFont.truetype(filename, 17)
            break
        except OSError:
            continue
    else:
        font = ImageFont.load_default()
    text = name
    while font.getlength(text) > 288:
        name = name[:-1]
        text = name + "…"
    image = Image.new("RGB", (288, 25), _BACKGROUND[::-1])
    ImageDraw.Draw(image).text((0, 1), text, font=font, fill=_GREEN[::-1])
    return np.asarray(image)[:, :, ::-1]


class ControlPanel:
    WIDTH = 320
    MIN_HEIGHT = 643

    def __init__(self, dispatcher: ActionDispatcher, settings: DesktopSettings) -> None:
        self._dispatcher = dispatcher
        self._settings = settings
        self._image = None
        self._camera_width = 0
        self.camera_live = False
        self.calibrating = False
        self.camera_notice = ""
        self.camera_request = None
        self.save_requested = False
        self.face_enabled = settings.face_recognition
        self.face_view = (FaceView("Checking for a face") if self.face_enabled else
                          FaceView("Recognition off", action=FaceAction.ENABLE))
        self.face_request = None
        self.studio = GestureStudio(settings.gesture_bindings)
        self.studio_open = False
        self.ink = AirInk(dispatcher.mouse.screen_size)
        self.ink_open = False
        self.ink_available = True
        self.handoff = None
        self.mixer = TwoHandMixer()
        self.motion_hint = ""
        self._selected_camera = settings.camera_index

    def open_calibration(self) -> None:
        if not self.calibrating:
            self._selected_camera = self._settings.camera_index
        self._dispatcher.pause("Actions paused for calibration")
        self.calibrating = True

    def toggle_actions(self) -> None:
        if self.camera_live and not self.calibrating and not self.studio_open and self.face_view.action is not FaceAction.CANCEL:
            if self.handoff and self.handoff.enabled and not self._dispatcher.enabled:
                self._dispatcher.status = "Hold thumbs up to take controls"
                return
            self._dispatcher.configure(enabled=not self._dispatcher.enabled)

    def toggle_studio(self) -> None:
        if self.calibrating or self.ink_open:
            return
        self.studio_open = not self.studio_open
        self.studio.select(self.studio.slot)
        self._dispatcher.pause("Actions paused for Gesture Studio" if self.studio_open else "Actions paused")

    def toggle_ink(self) -> None:
        if self.calibrating or self.studio_open or not self.ink_available:
            return
        self.ink_open = not self.ink_open
        if self.ink_open:
            self.ink.clear()
        self._dispatcher.pause("Actions paused")

    def on_click(self, event, x, y, flags, *_args) -> None:
        x -= self._camera_width
        if self.ink_open:
            if event == cv2.EVENT_LBUTTONUP:
                self._click_ink(x, y)
            return
        if self.studio_open:
            if event == cv2.EVENT_LBUTTONUP:
                self._click_studio(x, y)
            return
        if self.calibrating:
            if event == cv2.EVENT_LBUTTONUP:
                if 49 <= y < 79:
                    if 16 <= x <= 49:
                        self._selected_camera = max(0, self._selected_camera - 1)
                    elif 153 <= x <= 186:
                        self._selected_camera = min(MAX_CAMERA_INDEX, self._selected_camera + 1)
                    elif 205 <= x <= 303:
                        self.camera_request = self._selected_camera
                if 16 <= x <= 303 and 286 <= y <= 316:
                    self._settings.pinch_click = not self._settings.pinch_click
                    return
                if 16 <= x <= 303 and 336 <= y <= 366:
                    self.save_requested = True
                    self.calibrating = False
            if event == cv2.EVENT_LBUTTONUP or (
                event == cv2.EVENT_MOUSEMOVE and flags & cv2.EVENT_FLAG_LBUTTON
            ):
                self._adjust_slider(x, y)
            return

        if event != cv2.EVENT_LBUTTONUP:
            return
        if 58 <= y < 88:
            if 16 <= x < 205:
                self.toggle_actions()
            elif 213 <= x <= 303:
                self.open_calibration()
        if 16 <= x < 304 and 120 <= y < 149:
            mode = tuple(CONTROLS)[(x - 16) // 96]
            self._dispatcher.configure(mode=mode)
        if _FACE_BUTTON_TOP <= y <= _FACE_BUTTON_BOTTOM:
            for action, left, right in self._face_buttons():
                if left <= x <= right:
                    self.face_request = action
                    break
        if 16 <= x <= 153 and 522 <= y <= 550:
            self.toggle_studio()
        elif 162 <= x <= 303 and 522 <= y <= 550:
            self.toggle_ink()
        if self.handoff and 554 <= y <= 582:
            if 16 <= x <= 153:
                self.handoff.toggle()
            elif 162 <= x <= 303 and self.handoff.can_save:
                self.handoff.save_controls()
        if 586 <= y <= 614:
            if 16 <= x <= 153:
                self.mixer.cycle_mode()
                self._dispatcher.reset_tracking()
            elif 162 <= x <= 303 and self.mixer.enabled:
                self.mixer.switch_pointer()
                self._dispatcher.reset_tracking()

    def _click_ink(self, x: int, y: int) -> None:
        if not 16 <= x <= 303:
            return
        if 56 <= y <= 85:
            self.toggle_actions()
        elif 112 <= y <= 141:
            if x <= 153:
                self.ink.set_tool("Pen")
            elif x >= 162:
                self.ink.set_tool("Laser")
        elif 251 <= y <= 280:
            if x <= 100:
                self.ink.undo()
            elif 110 <= x <= 199:
                self.ink.clear()
            elif x >= 209:
                image = self.ink.snapshot()
                if image is not None:
                    self._dispatcher.request_screenshot(image)
        elif 332 <= y <= 361:
            self.toggle_ink()

    def _click_studio(self, x: int, y: int) -> None:
        if 16 <= x < 304 and 65 <= y <= 94:
            self.studio.select((x - 16) // 96)
        elif 16 <= x <= 303 and 142 <= y <= 170 and self.camera_live:
            self.studio.start(monotonic())
        elif 16 <= x <= 303 and 222 <= y <= 251:
            if x <= 48:
                self.studio.action = (self.studio.action - 1) % len(SHORTCUTS)
            elif x >= 271:
                self.studio.action = (self.studio.action + 1) % len(SHORTCUTS)
        elif 16 <= x <= 303 and 280 <= y <= 309:
            if x <= 159:
                self.save_requested = self.studio.save() or self.save_requested
            elif x >= 168:
                self.save_requested = self.studio.clear() or self.save_requested
        elif 16 <= x <= 303 and 351 <= y <= 380:
            self.toggle_studio()

    def _face_buttons(self):
        if self.face_view.action:
            yield self.face_view.action, 16, 153
        yield FaceAction.MANAGE, 161, 232
        if self.face_enabled:
            yield FaceAction.DISABLE, 240, 303

    def _adjust_slider(self, x: int, y: int) -> None:
        if not 16 <= x <= 303:
            return
        for _, name, (minimum, maximum), line in _SLIDERS:
            if abs(y - line) <= 13:
                ratio = max(0, min(1, (x - _SLIDER_LEFT) / (_SLIDER_RIGHT - _SLIDER_LEFT)))
                setattr(self._settings, name, round(minimum + ratio * (maximum - minimum), 3))
                return

    def draw(
        self, frame: np.ndarray, hand: HandResult | None, pose: str | None, fps: float,
        *, global_pause: bool, camera_index: int | None, secondary: HandResult | None = None,
    ) -> np.ndarray:
        height, width = frame.shape[:2]
        self._camera_width = width
        self.camera_live = camera_index is not None
        shape = (max(height, self.MIN_HEIGHT), width + self.WIDTH, 3)
        if self._image is None or self._image.shape != shape:
            self._image = np.empty(shape, dtype=np.uint8)
        image = self._image
        image[height:, :width] = _BACKGROUND
        preview = image[:height, :width]
        preview[:] = frame

        if self.calibrating and self.camera_live:
            margin = (1 - self._settings.reach) / 2
            corner = (round(width * margin), round(height * margin))
            opposite = (round(width * (1 - margin)), round(height * (1 - margin)))
            cv2.rectangle(preview, corner, opposite, _BLUE, 2, cv2.LINE_AA)
            guidance = "Point toward the blue corners. Adjust Reach for comfort."
            cv2.rectangle(preview, (0, height - 29), (width - 1, height - 1), _BACKGROUND, cv2.FILLED)
            _text(preview, guidance, 12, height - 10, 0.40, _TEXT)
            for x in (corner[0], opposite[0]):
                for y in (corner[1], opposite[1]):
                    cv2.circle(preview, (x, y), 6, _BLUE, cv2.FILLED, cv2.LINE_AA)
        for tracked_hand, color in ((hand, _BLUE), (secondary, _GREEN)):
            if tracked_hand is None:
                continue
            points = [(round(point.x), round(point.y)) for point in tracked_hand.landmarks]
            for start, end in _CONNECTIONS:
                cv2.line(preview, points[start], points[end], color, 1, cv2.LINE_AA)
            for point in points:
                cv2.circle(preview, point, 3, _TEXT, cv2.FILLED, cv2.LINE_AA)
            if self.calibrating:
                cv2.circle(preview, points[8], 9, _BLUE, 2, cv2.LINE_AA)
        if self.studio_open and self.studio.capture and len(self.studio.capture.points) > 1:
            trace = np.rint(np.asarray(self.studio.capture.points) * max(width, height)).astype(np.int32)
            cv2.polylines(preview, [trace], False, _GREEN, 2, cv2.LINE_AA)
        if not self.camera_live:
            _text(preview, "Waiting for a camera", 24, 44, 0.75, _TEXT, 2)
            hint = ("Choose a camera and select Preview." if self.calibrating
                    else "Open Calibrate to choose a camera.")
            _text(preview, hint, 25, 72, 0.5, _MUTED)

        panel = image[:, width:]
        panel[:] = _BACKGROUND
        if self.ink_open:
            self._draw_ink(panel)
        elif self.studio_open:
            self._draw_studio(panel)
        elif self.calibrating:
            self._draw_calibration(panel, camera_index)
        else:
            self._draw_controls(panel, hand, pose, fps, global_pause)
            self._draw_face_memory(panel)
            _button(panel, "Gesture Studio [T]", 16, 522, 153, 550)
            _button(panel, "Air Ink [I]" if self.ink_available else "Air Ink unavailable", 162, 522, 303, 550)
            if self.handoff:
                label = "End handoff [H]" if self.handoff.enabled else "Pass Controls [H]"
                _button(panel, label, 16, 554, 153, 582)
                if self.handoff.can_save:
                    _button(panel, "Save my controls", 162, 554, 303, 582)
            _button(panel, f"Mixer {self.mixer.mode} [M]", 16, 586, 153, 614)
            if self.mixer.enabled:
                _button(panel, f"{self.mixer.primary_hand} pointer [D]", 162, 586, 303, 614)
            if self.handoff and self.handoff.enabled:
                _text(panel, self.handoff.message, 16, 633, 0.42, _BLUE)
            elif self._dispatcher.study_label:
                _text(panel, self._dispatcher.study_label, 16, 633, 0.43, _GREEN)
        return image

    def _draw_ink(self, panel) -> None:
        enabled = self._dispatcher.enabled
        _text(panel, "Air Ink", 16, 28, 0.7, thickness=2)
        label = "Pause actions [Space]" if enabled else "Enable actions [Space]"
        if not enabled and self.handoff and self.handoff.enabled:
            label = "Hold thumbs up to take controls"
        _button(panel, label, 16, 56, 303, 85)
        for tool, left in (("Pen", 16), ("Laser", 162)):
            _button(panel, tool, left, 112, left + 137, 141, _MATCH if self.ink.tool == tool else _BUTTON)
        for index, line in enumerate((
            "Move to your slides after enabling actions.",
            "Point, then pinch to draw. Release to lift.",
            "Swipe with an open palm to change slides.",
            "Thumb up swaps tools. Peace sign undoes.",
            "Hold four fingers to save a screenshot.",
        )):
            _text(panel, line, 16, 163 + index * 17, 0.39, _MUTED)
        for label, left, right in (("Undo", 16, 100), ("Clear", 110, 199), ("Save PNG", 209, 303)):
            _button(panel, label, left, 251, right, 280)
        _text(panel, self._dispatcher.status[:38], 16, 308, 0.40, _BLUE)
        _button(panel, "Done [I]", 16, 332, 303, 361)
        if self.handoff and self.handoff.enabled:
            _text(panel, self.handoff.message, 16, 385, 0.42, _BLUE)

    def _draw_studio(self, panel) -> None:
        studio = self.studio
        _text(panel, "Gesture Studio", 16, 28, 0.7, thickness=2)
        _text(panel, "Pick a shortcut slot", 16, 52, 0.46, _MUTED)
        for slot in range(SLOT_COUNT):
            left = 16 + slot * 96
            label = f"{slot + 1} {'Saved' if slot in studio.bindings else 'Empty'}"
            _button(panel, label, left, 65, left + 91, 94, _MATCH if slot == studio.slot else _BUTTON)
        _text(panel, f"Examples  {len(studio.examples)}/{EXAMPLE_COUNT}", 16, 126, 0.49, _BLUE)
        label = "Restart examples" if len(studio.examples) == EXAMPLE_COUNT else "Record example"
        _button(panel, label if self.camera_live else "Camera required", 16, 142, 303, 170)
        _text(panel, studio.message, 16, 193, 0.39, _MUTED)
        _text(panel, "Assigned shortcut", 16, 215, 0.43, _MUTED)
        _button(panel, "<", 16, 222, 48, 251)
        _text(panel, SHORTCUTS[studio.action].label, 62, 242, 0.51)
        _button(panel, ">", 271, 222, 303, 251)
        _button(panel, "Save gesture", 16, 280, 159, 309)
        _button(panel, "Clear slot", 168, 280, 303, 309)
        _button(panel, "Done [T]", 16, 351, 303, 380)
        _text(panel, "In Pointer, hold four fingers to start a trace.", 16, 410, 0.39, _MUTED)

    def _draw_face_memory(self, panel) -> None:
        cv2.line(panel, (16, 408), (303, 408), _RING_TRACK, 1, cv2.LINE_AA)
        _text(panel, "Face memory", 16, 429, 0.49, _MUTED)
        _text(panel, self.face_view.status, 16, 451, 0.53)
        if self.face_view.name:
            panel[452:477, 16:304] = _name_image(f"Hi, {self.face_view.name}!")
        else:
            _text(panel, self.face_view.hint, 16, 472, 0.42, _MUTED)
        for action, left, right in self._face_buttons():
            _button(panel, action.value, left, _FACE_BUTTON_TOP, right, _FACE_BUTTON_BOTTOM)

    def _draw_calibration(self, panel, camera_index: int | None) -> None:
        _text(panel, "Camera & calibration", 16, 27, 0.68, thickness=2)
        _button(panel, "<", 16, 49, 49, 78)
        _text(panel, f"Camera {self._selected_camera + 1}", 63, 69)
        _button(panel, ">", 153, 49, 186, 78)
        _button(panel, "Preview", 205, 49, 303, 78)
        active = "No live camera" if camera_index is None else f"Using camera {camera_index + 1}"
        _text(panel, active, 16, 98, 0.46, _BLUE)
        _text(panel, self.camera_notice, 16, 116, 0.42, _MUTED)

        for label, name, (minimum, maximum), line in _SLIDERS:
            value = getattr(self._settings, name)
            text = f"{value * 1000:.0f} ms" if name == "click_hold" else f"{value:.0%}"
            _text(panel, label, 16, line - 15)
            _text(panel, text, 235, line - 15, 0.47, _BLUE)
            cv2.line(panel, (_SLIDER_LEFT, line), (_SLIDER_RIGHT, line), (123, 91, 60), 3, cv2.LINE_AA)
            progress = (value - minimum) / (maximum - minimum)
            position = round(_SLIDER_LEFT + (_SLIDER_RIGHT - _SLIDER_LEFT) * progress)
            cv2.circle(panel, (position, line), 6, _BLUE, cv2.FILLED, cv2.LINE_AA)

        pinch_status = "On" if self._settings.pinch_click else "Off"
        pinch_color = (123, 82, 46) if self._settings.pinch_click else _BUTTON
        _button(panel, f"Pinch to click [{pinch_status}]", 16, 286, 303, 316, pinch_color)
        _button(panel, "Save & close", 16, 336, 303, 366)
        _text(panel, "Gesture actions stay paused in setup.", 16, 391, 0.43, _MUTED)

    def _draw_controls(self, panel, hand, pose, fps: float, global_pause: bool) -> None:
        state = self._dispatcher
        _text(panel, "Gesture AI Assistant", 16, 26, 0.66, thickness=2)
        detection = "Hand detected" if hand else "Show one hand"
        label = f"{fps:.0f} FPS  /  {detection}" if self.camera_live else "Camera unavailable"
        _text(panel, label, 16, 46, 0.43, _MUTED)
        if self.face_view.action is FaceAction.CANCEL:
            _button(panel, "Paused for face capture", 16, 58, 204, 87, (54, 43, 33))
        elif self.camera_live:
            label = "Pause actions [Space]" if state.enabled else "Enable actions [Space]"
            if not state.enabled and self.handoff and self.handoff.enabled:
                label = "Thumbs up to take over"
            _button(panel, label, 16, 58, 204, 87)
        else:
            _button(panel, "Camera required", 16, 58, 204, 87, (54, 43, 33))
        _button(panel, "Calibrate", 213, 58, 303, 87)
        _text(panel, "Gesture mode", 16, 109, 0.44, _MUTED)
        for index, mode in enumerate(CONTROLS):
            x = 16 + index * 96
            color = (123, 82, 46) if state.mode == mode else (54, 43, 33)
            _button(panel, f"{index + 1} {mode}", x, 120, x + 91, 148, color)
        progress, latched = state.hold_feedback
        for index, (gesture, action) in enumerate(CONTROLS[state.mode].items()):
            y = 176 + index * 42
            pinch_alternative = gesture == "Peace sign" and self._settings.pinch_click
            matched = pose == gesture or (pinch_alternative and pose == "Pinch")
            if matched:
                cv2.rectangle(panel, (12, y - 20), (307, y + 19), _MATCH, cv2.FILLED)
                cv2.line(panel, (13, y - 18), (13, y + 17), _BLUE, 2, cv2.LINE_AA)
                if state.enabled:
                    _hold_ring(panel, 282, y - 1, progress, latched)
            description = "Peace sign or pinch" if pinch_alternative else _POSE_LABELS.get(gesture, gesture)
            _text(panel, description, 21, y, 0.51, _BLUE if matched else _TEXT)
            _text(panel, action, 21, y + 15, 0.43, _TEXT if matched else _MUTED)

        pose_name = pose or ("No mapped gesture" if hand else "Waiting for a hand")
        _text(panel, pose_name, 16, 309, 0.52, _BLUE)
        pose_mode = _POSE_MODES.get(pose)
        if pose_mode and pose_mode != state.mode:
            hint = f"Use {pose_mode} mode for this gesture"
        elif pose_mode:
            if not state.enabled:
                hint = "Actions paused"
            elif latched:
                hint = "Release to repeat"
            else:
                hint = "Gesture active" if progress >= 1 else "Keep holding"
        else:
            hint = ""
        _text(panel, hint, 16, 327, 0.43, _GREEN if pose_mode == state.mode and progress >= 1 else _MUTED)
        if state.status:
            _text(panel, state.status[:43], 16, 348, 0.41)
        shortcut = f"Pause anywhere: {PAUSE_SHORTCUT}" if global_pause else "Global pause unavailable"
        _text(panel, shortcut, 16, 369, 0.45, _BLUE if global_pause else _MUTED)
        hint = ("Open palm for wheel  /  S for setup" if state.mode != "Tools"
                else "S to calibrate  /  Q or Esc to quit")
        if self.mixer.enabled and state.mode == "Pointer":
            hint = "Point and pinch with your other hand."
        if self.handoff and self.handoff.enabled and state.study_label:
            hint = state.study_label
        _text(panel, self.motion_hint or hint, 16, 391, 0.43, _MUTED)
