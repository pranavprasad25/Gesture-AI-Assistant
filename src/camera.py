"""Own the active webcam and recover its feed if a switch fails."""

import logging

import cv2

from src.config import FRAME_HEIGHT, FRAME_WIDTH

logger = logging.getLogger(__name__)


class DesktopCamera:
    def __init__(self) -> None:
        self.index = None
        self._capture = None
        self._first_frame = None

    def select(self, index: int) -> bool:
        if index == self.index:
            return True
        previous = self.index
        # Some camera drivers cannot open a second stream until the first is released.
        self.close()
        if self._open(index):
            return True
        if previous is not None:
            self._open(previous)
        return False

    def _open(self, index: int) -> bool:
        capture = cv2.VideoCapture()
        try:
            if not capture.open(index):
                return False
            capture.set(cv2.CAP_PROP_FRAME_WIDTH, FRAME_WIDTH)
            capture.set(cv2.CAP_PROP_FRAME_HEIGHT, FRAME_HEIGHT)
            ok, frame = capture.read()
            if not ok or frame is None or not frame.size:
                return False
            self._capture = capture
            self._first_frame = frame
            self.index = index
            return True
        except cv2.error as error:
            logger.warning("Could not open camera %d: %s", index, error)
            return False
        finally:
            if self._capture is not capture:
                capture.release()

    def read(self):
        if self._first_frame is not None:
            frame = self._first_frame
            self._first_frame = None
            return frame
        if self._capture is None:
            return None
        try:
            ok, frame = self._capture.read()
        except cv2.error as error:
            logger.warning("Could not read webcam frame: %s", error)
            return None
        return frame if ok and frame is not None and frame.size else None

    def close(self) -> None:
        if self._capture is not None:
            self._capture.release()
        self._capture = None
        self._first_frame = None
        self.index = None
