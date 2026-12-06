"""Run the Gesture AI Assistant on the desktop."""

from __future__ import annotations

import logging
import sys
import time
from contextlib import ExitStack, closing
from pathlib import Path
from tkinter import TclError

import cv2
import numpy as np

from src.actions import CONTROLS, ActionDispatcher
from src.camera import DesktopCamera
from src.command_wheel import CommandWheel
from src.config import WINDOW_NAME
from src.control_handoff import ControlHandoff
from src.desktop_overlay import DesktopOverlay
from src.desktop_settings import DesktopSettings, settings_path
from src.display import ControlPanel
from src.face_dialogs import manage_faces, name_face
from src.face_memory import FaceAction, FaceMemory
from src.face_profiles import FaceProfiles
from src.fps_counter import FPSCounter
from src.gesture_studio import LearnedGestureInput
from src.hand_tracker import HandTracker
from src.mouse_controller import MouseController
from src.pause_hotkey import GlobalPauseHotkey

logger = logging.getLogger(__name__)


def _handle_face_request(
    action: FaceAction, faces: FaceMemory, dispatcher: ActionDispatcher, handoff: ControlHandoff, path: Path,
) -> None:
    if action is FaceAction.REMEMBER:
        if faces.start_capture():
            dispatcher.pause("Actions paused for face capture")
    elif action is FaceAction.CANCEL:
        faces.cancel_capture()
    elif action is FaceAction.MANAGE:
        dispatcher.pause("Actions paused for face management")
        faces.reset()
        try:
            manage_faces(faces.profiles)
        except TclError as error:
            logger.warning("Could not open face management: %s", error)
            dispatcher.pause("Could not open remembered faces")
    elif action is FaceAction.RETRY:
        faces.set_enabled(True)
    elif action in (FaceAction.ENABLE, FaceAction.DISABLE):
        settings = handoff.settings
        settings.face_recognition = action is FaceAction.ENABLE
        faces.set_enabled(settings.face_recognition)
        if not faces.enabled and handoff.enabled:
            dispatcher.pause("Face recognition is off")
        try:
            handoff.global_settings().save(path)
        except OSError as error:
            logger.warning("Could not save face recognition preference: %s", error)
            dispatcher.pause("Face setting applied for this session")


def main() -> int:
    camera = DesktopCamera()
    overlay = DesktopOverlay()
    wheel = CommandWheel()
    wheel_available = True
    dispatcher = None
    window_open = False
    try:
        path = settings_path()
        settings = DesktopSettings.load(path)
        dispatcher = ActionDispatcher(MouseController(settings), settings)
        panel = ControlPanel(dispatcher, settings)
        learned = LearnedGestureInput(settings.gesture_bindings)
        cv2.namedWindow(WINDOW_NAME, cv2.WINDOW_NORMAL)
        window_open = True
        cv2.setMouseCallback(WINDOW_NAME, panel.on_click)
        fps = FPSCounter()
        failures = 0
        viewport = None
        tracker = None
        tracked_hands = 1
        idle_frame = np.full((480, 640, 3), (30, 23, 16), dtype=np.uint8)
        panel.camera_request = settings.camera_index

        profiles = FaceProfiles(path.with_name("faces-sface.sqlite3"))
        handoff = panel.handoff = ControlHandoff(settings, dispatcher, profiles)
        with GlobalPauseHotkey() as hotkey, ExitStack() as tracking, closing(
            FaceMemory(profiles, settings.face_recognition),
        ) as faces:
            while True:
                requested = panel.camera_request
                if requested is not None:
                    panel.camera_request = None
                    dispatcher.pause("Actions paused")
                    faces.reset()
                    tracking.close()
                    tracker = None
                    failures = 0
                    fps = FPSCounter()
                    if camera.select(requested):
                        settings.camera_index = requested
                        panel.camera_notice = ""
                    else:
                        panel.camera_notice = f"Camera {requested + 1} did not start."
                        if camera.index is None:
                            panel.open_calibration()

                if panel.face_request is not None:
                    action, panel.face_request = panel.face_request, None
                    overlay.hide()
                    wheel.reset()
                    _handle_face_request(action, faces, dispatcher, handoff, path)

                if panel.save_requested:
                    panel.save_requested = False
                    try:
                        if handoff.enabled and not panel.studio_open:
                            handoff.save_controls()
                        handoff.global_settings().save(path)
                    except OSError as error:
                        logger.warning("Could not save desktop settings: %s", error)
                        dispatcher.pause("Settings applied. Could not save.")
                        if panel.studio_open:
                            panel.studio.message = "Could not save. Changes are session only."
                    else:
                        dispatcher.pause("Settings saved. Actions paused.")

                if hotkey.take_pause_request():
                    dispatcher.pause("Actions paused by global shortcut")

                frame = camera.read()
                live = frame is not None
                if not live:
                    if camera.index is not None:
                        failures += 1
                        if failures == 1:
                            dispatcher.pause("Camera interrupted. Actions paused.")
                        if failures >= 10:
                            disconnected = camera.index
                            camera.close()
                            tracking.close()
                            tracker = None
                            panel.open_calibration()
                            panel.camera_notice = f"Camera {disconnected + 1} disconnected."
                    frame = idle_frame

                height, width = frame.shape[:2]
                if (width, height) != viewport:
                    viewport = width, height
                    cv2.resizeWindow(WINDOW_NAME, width + panel.WIDTH, max(height, panel.MIN_HEIGHT))

                hand = secondary = None
                was_capturing = faces.capturing
                setup_open = panel.calibrating or panel.studio_open or panel.ink_open
                enrollment = faces.update(
                    frame if live and (not setup_open or handoff.enabled) else None,
                    auto_prompt=not handoff.enabled and not setup_open,
                )
                if faces.capturing and not was_capturing:
                    dispatcher.pause("Actions paused for face capture")
                panel.face_enabled = faces.enabled
                panel.face_view = faces.view
                if enrollment is not None:
                    dispatcher.pause("Actions paused for name entry")
                    overlay.hide()
                    wheel.reset()
                    try:
                        if name_face(faces.profiles, enrollment):
                            dispatcher.pause("Face saved. Actions paused.")
                    except TclError as error:
                        logger.warning("Could not open name entry: %s", error)
                        dispatcher.pause("Could not open face name entry")
                    continue
                if live:
                    failures = 0
                    hand_count = 2 if panel.mixer.enabled and dispatcher.mode == "Pointer" and not setup_open else 1
                    if tracker is None or hand_count != tracked_hands:
                        tracking.close()
                        tracker = tracking.enter_context(HandTracker(max_hands=hand_count, mirrored=True))
                        tracked_hands = hand_count
                        dispatcher.reset_tracking()
                        panel.mixer.reset()
                    # Keep the guide and cursor mapping in the same mirrored coordinates.
                    cv2.flip(frame, 1, dst=frame)
                    if hand_count == 2:
                        hand, secondary = panel.mixer.select_hands(tracker.process_all(frame))
                    else:
                        hand = tracker.process(frame)
                    fps.tick()

                # The shortcut may have arrived while the camera or tracker was working.
                if hotkey.take_pause_request():
                    dispatcher.pause("Actions paused by global shortcut")
                pose = dispatcher.recognize_pose(hand)
                now = time.monotonic()
                handoff_control = handoff.update(
                    faces.presence, hand.handedness if hand else None, pose, now,
                    available=live and not panel.calibrating and not panel.studio_open and not faces.capturing,
                )
                if panel.studio_open:
                    panel.studio.update(hand, pose, max(width, height), now)
                learned_control, learned_shortcut = learned.update(
                    hand, pose, max(width, height), now,
                    available=dispatcher.enabled and dispatcher.mode == "Pointer" and not panel.ink_open
                    and not handoff_control and wheel.view is None,
                )
                panel.motion_hint = learned.message
                consumed, shortcut = wheel.update(
                    hand, pose, now,
                    available=wheel_available and dispatcher.enabled and dispatcher.mode != "Tools"
                    and not learned_control and not handoff_control and not panel.ink_open,
                )
                try:
                    if panel.ink_open:
                        panel.ink.update(None if handoff_control else hand, (width, height), dispatcher.mouse,
                                         dispatcher, now)
                        overlay.render_ink(panel.ink, visible=dispatcher.enabled)
                    else:
                        overlay.render_wheel(wheel.view)
                except (OSError, TclError, ValueError) as error:
                    logger.warning("Could not show the desktop overlay: %s", error)
                    overlay.close()
                    wheel.reset()
                    wheel_available = False
                    panel.ink_available = panel.ink_open = False
                    dispatcher.pause("Overlay unavailable. Actions paused.")
                if shortcut is not None:
                    dispatcher.run_shortcut(shortcut, wheel.target)
                if learned_shortcut is not None:
                    dispatcher.run_shortcut(learned_shortcut, learned.target)
                steps = panel.mixer.update(
                    secondary, pose, height, now, available=dispatcher.enabled and dispatcher.mode == "Pointer"
                    and not consumed and not handoff_control and not learned_control and not panel.ink_open,
                )
                dispatcher.mix(panel.mixer.mode, steps)
                if hand and not consumed and not learned_control and not handoff_control and not panel.ink_open:
                    tip = hand.landmarks[8]
                    dispatcher.update(
                        pose, hand.handedness, tip.x / width, tip.y / height, hand.landmarks[0].y / height,
                    )
                else:
                    dispatcher.update(None, None)
                preview = panel.draw(
                    frame, hand, pose, fps.get_fps(),
                    global_pause=hotkey.available, camera_index=camera.index if live else None, secondary=secondary,
                )
                cv2.imshow(WINDOW_NAME, preview)

                key = cv2.waitKey(1 if live else 30) & 0xFF
                if key in (ord("q"), ord("Q"), 27) or cv2.getWindowProperty(WINDOW_NAME, cv2.WND_PROP_VISIBLE) < 1:
                    return 0
                if not panel.calibrating:
                    if key in (ord("h"), ord("H")) and not panel.studio_open:
                        handoff.toggle()
                    elif key in (ord("i"), ord("I")):
                        panel.toggle_ink()
                    elif panel.ink_open:
                        if key == ord(" "):
                            panel.toggle_actions()
                    elif key in (ord("t"), ord("T")):
                        panel.toggle_studio()
                    elif panel.studio_open:
                        continue
                    elif key in (ord("s"), ord("S")):
                        panel.open_calibration()
                    elif key in (ord("m"), ord("M")):
                        panel.mixer.cycle_mode()
                        dispatcher.reset_tracking()
                    elif key in (ord("d"), ord("D")) and panel.mixer.enabled:
                        panel.mixer.switch_pointer()
                        dispatcher.reset_tracking()
                    elif key == ord(" "):
                        panel.toggle_actions()
                    elif ord("1") <= key <= ord("3"):
                        dispatcher.configure(mode=tuple(CONTROLS)[key - ord("1")])
    except (OSError, RuntimeError, ValueError, cv2.error):
        logger.exception("Gesture AI could not continue")
        return 1
    finally:
        overlay.close()
        camera.close()
        if window_open:
            cv2.destroyAllWindows()
        if dispatcher is not None:
            dispatcher.close()


def configure_logging() -> None:
    options = {"level": logging.INFO, "format": "%(levelname)s  %(message)s"}
    if getattr(sys, "frozen", False):
        log_path = settings_path().with_name("gesture-ai.log")
        try:
            log_path.parent.mkdir(parents=True, exist_ok=True)
            logging.basicConfig(**options, filename=log_path, encoding="utf-8")
            return
        except OSError:
            pass
    logging.basicConfig(**options)


if __name__ == "__main__":
    configure_logging()
    raise SystemExit(main())
