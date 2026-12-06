"""Run the Gesture AI Assistant on the desktop."""

from __future__ import annotations

import logging

import cv2

from src.actions import CONTROLS, ActionDispatcher
from src.config import CAMERA_INDEX, FRAME_HEIGHT, FRAME_WIDTH, WINDOW_NAME
from src.display import ControlPanel
from src.fps_counter import FPSCounter
from src.gesture_recognizer import recognize
from src.hand_tracker import HandTracker
from src.mouse_controller import MouseController
from src.pause_hotkey import GlobalPauseHotkey

logger = logging.getLogger(__name__)


def main() -> int:
    camera = cv2.VideoCapture(CAMERA_INDEX)
    dispatcher = None
    window_open = False
    try:
        if not camera.isOpened():
            logger.error("Could not open camera %s. Check camera access or set CAMERA_INDEX.", CAMERA_INDEX)
            return 1

        camera.set(cv2.CAP_PROP_FRAME_WIDTH, FRAME_WIDTH)
        camera.set(cv2.CAP_PROP_FRAME_HEIGHT, FRAME_HEIGHT)
        dispatcher = ActionDispatcher(MouseController())
        panel = ControlPanel(dispatcher)
        cv2.namedWindow(WINDOW_NAME, cv2.WINDOW_NORMAL)
        window_open = True
        cv2.setMouseCallback(WINDOW_NAME, panel.on_click)
        fps = FPSCounter()
        failures = 0
        first_frame = True

        with HandTracker() as tracker, GlobalPauseHotkey() as hotkey:
            while True:
                ok, frame = camera.read()
                if ok:
                    failures = 0
                    height, width = frame.shape[:2]
                    if first_frame:
                        cv2.resizeWindow(WINDOW_NAME, width + panel.WIDTH, max(height, 412))
                        first_frame = False
                    # Keep preview and controls in the same mirrored coordinates.
                    cv2.flip(frame, 1, dst=frame)
                    hand = tracker.process(frame)
                    pose = recognize(hand) if hand else None
                    if hotkey.take_pause_request():
                        dispatcher.pause("Actions paused by global shortcut")
                    if hand:
                        tip = hand.landmarks[8]
                        dispatcher.update(pose, hand.handedness, tip.x / width, tip.y / height, hand.landmarks[0].y / height)
                    else:
                        dispatcher.update(None, None)
                    fps.tick()
                    preview = panel.draw(
                        frame, hand, pose, fps.get_fps(), global_pause=hotkey.available,
                    )
                    cv2.imshow(WINDOW_NAME, preview)
                else:
                    failures += 1
                    if failures == 1 and dispatcher.enabled:
                        dispatcher.pause("Camera interrupted. Actions paused.")
                    if failures >= 10:
                        logger.error("The camera stopped returning frames. Reconnect it and restart the app.")
                        return 1

                key = cv2.waitKey(1 if ok else 30) & 0xFF
                if key in (ord("q"), ord("Q"), 27) or cv2.getWindowProperty(WINDOW_NAME, cv2.WND_PROP_VISIBLE) < 1:
                    return 0
                if key == ord(" "):
                    dispatcher.configure(enabled=not dispatcher.enabled)
                elif ord("1") <= key <= ord("3"):
                    dispatcher.configure(mode=tuple(CONTROLS)[key - ord("1")])
    except (OSError, RuntimeError, ValueError, cv2.error):
        logger.exception("Gesture AI could not continue")
        return 1
    finally:
        camera.release()
        if window_open:
            cv2.destroyAllWindows()
        if dispatcher is not None:
            dispatcher.close()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s  %(message)s")
    raise SystemExit(main())
