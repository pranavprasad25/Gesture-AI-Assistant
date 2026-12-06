"""Run the Gesture AI Assistant on the desktop."""

from __future__ import annotations

import logging
import sys
from contextlib import ExitStack

import cv2
import numpy as np

from src.actions import CONTROLS, ActionDispatcher
from src.camera import DesktopCamera
from src.config import WINDOW_NAME
from src.desktop_settings import DesktopSettings, settings_path
from src.display import ControlPanel
from src.fps_counter import FPSCounter
from src.hand_tracker import HandTracker
from src.mouse_controller import MouseController
from src.pause_hotkey import GlobalPauseHotkey

logger = logging.getLogger(__name__)


def main() -> int:
    camera = DesktopCamera()
    dispatcher = None
    window_open = False
    try:
        path = settings_path()
        settings = DesktopSettings.load(path)
        dispatcher = ActionDispatcher(MouseController(settings), settings)
        panel = ControlPanel(dispatcher, settings)
        cv2.namedWindow(WINDOW_NAME, cv2.WINDOW_NORMAL)
        window_open = True
        cv2.setMouseCallback(WINDOW_NAME, panel.on_click)
        fps = FPSCounter()
        failures = 0
        viewport = None
        tracker = None
        idle_frame = np.full((480, 640, 3), (30, 23, 16), dtype=np.uint8)
        panel.camera_request = settings.camera_index

        with GlobalPauseHotkey() as hotkey, ExitStack() as tracking:
            while True:
                requested = panel.camera_request
                if requested is not None:
                    panel.camera_request = None
                    dispatcher.pause("Actions paused")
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

                if panel.save_requested:
                    panel.save_requested = False
                    try:
                        settings.save(path)
                    except OSError as error:
                        logger.warning("Could not save desktop settings: %s", error)
                        dispatcher.pause("Settings applied. Could not save.")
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

                hand = None
                if live:
                    failures = 0
                    if tracker is None:
                        tracker = tracking.enter_context(HandTracker())
                    # Keep the guide and cursor mapping in the same mirrored coordinates.
                    cv2.flip(frame, 1, dst=frame)
                    hand = tracker.process(frame)
                    fps.tick()

                # The shortcut may have arrived while the camera or tracker was working.
                if hotkey.take_pause_request():
                    dispatcher.pause("Actions paused by global shortcut")
                pose = dispatcher.recognize_pose(hand)
                if hand:
                    tip = hand.landmarks[8]
                    dispatcher.update(
                        pose, hand.handedness, tip.x / width, tip.y / height, hand.landmarks[0].y / height,
                    )
                else:
                    dispatcher.update(None, None)
                preview = panel.draw(
                    frame, hand, pose, fps.get_fps(),
                    global_pause=hotkey.available, camera_index=camera.index if live else None,
                )
                cv2.imshow(WINDOW_NAME, preview)

                key = cv2.waitKey(1 if live else 30) & 0xFF
                if key in (ord("q"), ord("Q"), 27) or cv2.getWindowProperty(WINDOW_NAME, cv2.WND_PROP_VISIBLE) < 1:
                    return 0
                if not panel.calibrating:
                    if key in (ord("s"), ord("S")):
                        panel.open_calibration()
                    elif key == ord(" "):
                        panel.toggle_actions()
                    elif ord("1") <= key <= ord("3"):
                        dispatcher.configure(mode=tuple(CONTROLS)[key - ord("1")])
    except (OSError, RuntimeError, ValueError, cv2.error):
        logger.exception("Gesture AI could not continue")
        return 1
    finally:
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
