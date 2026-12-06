"""Track one hand using the MediaPipe video pipeline."""

from __future__ import annotations

import time
from typing import NamedTuple

import cv2
import mediapipe as mp
import numpy as np

from src.config import HAND_LANDMARKER_MODEL


class Landmark(NamedTuple):
    x: float
    y: float


class HandResult(NamedTuple):
    landmarks: list[Landmark]
    handedness: str


class HandTracker:
    def __init__(self, model_path: str = HAND_LANDMARKER_MODEL) -> None:
        self._landmarker = mp.tasks.vision.HandLandmarker.create_from_options(
            mp.tasks.vision.HandLandmarkerOptions(
                base_options=mp.tasks.BaseOptions(model_asset_path=model_path),
                running_mode=mp.tasks.vision.RunningMode.VIDEO,
                num_hands=1,
                min_hand_detection_confidence=0.6,
                min_hand_presence_confidence=0.6,
                min_tracking_confidence=0.5,
            )
        )
        self._started = time.monotonic_ns()
        self._last_timestamp = -1
        self._rgb = None

    def process(self, frame: np.ndarray) -> HandResult | None:
        if self._rgb is None or self._rgb.shape != frame.shape:
            self._rgb = np.empty_like(frame)
        cv2.cvtColor(frame, cv2.COLOR_BGR2RGB, dst=self._rgb)
        image = mp.Image(image_format=mp.ImageFormat.SRGB, data=self._rgb)
        elapsed_ms = (time.monotonic_ns() - self._started) // 1_000_000
        self._last_timestamp = max(elapsed_ms, self._last_timestamp + 1)
        result = self._landmarker.detect_for_video(image, self._last_timestamp)
        if not result.hand_landmarks:
            return None
        height, width = frame.shape[:2]
        return HandResult(
            [Landmark(point.x * width, point.y * height) for point in result.hand_landmarks[0]],
            result.handedness[0][0].category_name or "Hand",
        )

    def __enter__(self) -> HandTracker:
        return self

    def __exit__(self, *exc: object) -> None:
        self._landmarker.close()
