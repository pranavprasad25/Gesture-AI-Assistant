"""Track one or two hands using the MediaPipe video pipeline."""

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
    def __init__(
        self, model_path: str = HAND_LANDMARKER_MODEL, *, max_hands: int = 1, mirrored: bool = False,
    ) -> None:
        self._landmarker = mp.tasks.vision.HandLandmarker.create_from_options(
            mp.tasks.vision.HandLandmarkerOptions(
                base_options=mp.tasks.BaseOptions(model_asset_path=model_path),
                running_mode=mp.tasks.vision.RunningMode.VIDEO,
                num_hands=max_hands,
                min_hand_detection_confidence=0.6,
                min_hand_presence_confidence=0.6,
                min_tracking_confidence=0.5,
            )
        )
        self._started = time.monotonic_ns()
        self._last_timestamp = -1
        self._rgb = None
        self._mirrored = mirrored

    def process(self, frame: np.ndarray) -> HandResult | None:
        hands = self.process_all(frame)
        return hands[0] if hands else None

    def process_all(self, frame: np.ndarray) -> tuple[HandResult, ...]:
        if self._rgb is None or self._rgb.shape != frame.shape:
            self._rgb = np.empty_like(frame)
        cv2.cvtColor(frame, cv2.COLOR_BGR2RGB, dst=self._rgb)
        image = mp.Image(image_format=mp.ImageFormat.SRGB, data=self._rgb)
        elapsed_ms = (time.monotonic_ns() - self._started) // 1_000_000
        self._last_timestamp = max(elapsed_ms, self._last_timestamp + 1)
        result = self._landmarker.detect_for_video(image, self._last_timestamp)
        height, width = frame.shape[:2]
        return tuple(
            HandResult(
                [Landmark(point.x * width, point.y * height) for point in landmarks],
                self._side(result.handedness[index] if index < len(result.handedness) else []),
            )
            for index, landmarks in enumerate(result.hand_landmarks)
        )

    def _side(self, labels) -> str:
        side = (labels[0].category_name or "Hand") if labels else "Hand"
        if self._mirrored:
            return {"Left": "Right", "Right": "Left"}.get(side, side)
        return side

    def __enter__(self) -> HandTracker:
        return self

    def __exit__(self, *exc: object) -> None:
        self._landmarker.close()
