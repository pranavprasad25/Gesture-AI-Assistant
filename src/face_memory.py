"""Detect a single usable face and show a name only after repeated agreement."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from enum import Enum
import logging
from pathlib import Path
import sqlite3
import time

import cv2
import numpy as np

from src.face_profiles import FaceProfile, FaceProfiles, MIN_SIMILARITY, SAMPLE_COUNT, match_profile

_MODEL_DIR = Path(__file__).resolve().parents[1] / "models"
_SCAN_INTERVAL = 0.18
_FRESH_FOR = 0.65
_MATCH_FRAMES = 3
_AUTO_PROMPT_DELAY = 1.25
_SAMPLE_INTERVAL = 0.28
_CAPTURE_TIMEOUT = 12
logger = logging.getLogger(__name__)


class FaceAction(Enum):
    ENABLE = "Enable recognition"
    DISABLE = "Turn off"
    REMEMBER = "Remember face"
    CANCEL = "Cancel capture"
    MANAGE = "Manage"
    RETRY = "Retry"


@dataclass(frozen=True)
class FaceView:
    status: str
    hint: str = ""
    action: FaceAction | None = None
    name: str | None = None


@dataclass(frozen=True)
class FaceSample:
    embedding: np.ndarray
    portrait: np.ndarray


@dataclass(frozen=True)
class FacePresence:
    embedding: np.ndarray
    profile_id: int | None = None
    name: str | None = None


@dataclass(frozen=True)
class FaceScan:
    status: str
    hint: str
    sample: FaceSample | None = None


@dataclass(frozen=True)
class FaceEnrollment:
    embeddings: list[np.ndarray]
    portrait: np.ndarray


class FaceAnalyzer:
    def __init__(self, model_dir: Path = _MODEL_DIR) -> None:
        detector = model_dir / "yunet.onnx"
        recognizer = model_dir / "sface.onnx"
        if not detector.is_file() or not recognizer.is_file():
            raise FileNotFoundError("Face models are missing")
        self._detector = cv2.FaceDetectorYN.create(str(detector), "", (320, 320), 0.60)
        self._recognizer = cv2.FaceRecognizerSF.create(str(recognizer), "")

    def scan(self, frame: np.ndarray) -> FaceScan:
        height, width = frame.shape[:2]
        if max(width, height) > 640:
            scale = 640 / max(width, height)
            width, height = round(width * scale), round(height * scale)
            frame = cv2.resize(frame, (width, height), interpolation=cv2.INTER_AREA)
        self._detector.setInputSize((width, height))
        _, faces = self._detector.detect(frame)
        if faces is None or not len(faces):
            return FaceScan("No face in view", "Look toward the camera.")
        if len(faces) > 1:
            return FaceScan("Multiple faces in view", "Show one person at a time.")

        face = faces[0]
        x, y, w, h = face[:4]
        if min(w, h) < 78:
            return FaceScan("Unknown person", "Move a little closer.")
        if face[14] < 0.78 or x < 2 or y < 2 or x + w > width - 2 or y + h > height - 2:
            return FaceScan("Unknown person", "Keep your full face in view.")

        portrait = self._recognizer.alignCrop(frame, face)
        gray = cv2.cvtColor(portrait, cv2.COLOR_BGR2GRAY)
        if not 38 <= gray.mean() <= 218:
            return FaceScan("Unknown person", "Try facing an even light.")
        if cv2.Laplacian(gray, cv2.CV_32F).var() < 24:
            return FaceScan("Unknown person", "Hold still for a clearer view.")

        embedding = self._recognizer.feature(portrait).reshape(-1)
        norm = np.linalg.norm(embedding)
        if not np.isfinite(norm) or norm <= 0:
            return FaceScan("Unknown person", "Try looking straight ahead.")
        return FaceScan("Unknown person", "", FaceSample(embedding / norm, portrait))


class FaceMemory:
    def __init__(self, profiles: FaceProfiles, enabled: bool = True) -> None:
        self.profiles = profiles
        self.enabled = enabled
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="face-analysis")
        self._analyzer = None
        self._pending = None
        self._submitted_at = 0.0
        self._failure = None
        self._previous_prompts: list[np.ndarray] = []
        self.reset()

    @property
    def capturing(self) -> bool:
        return self._capture_seed is not None

    def close(self) -> None:
        self._executor.shutdown(cancel_futures=True)

    def reset(self) -> None:
        self._valid_after = time.monotonic()
        self._last_scan_at = None
        self._last_sample = None
        self.presence = None
        self._candidate_id = None
        self._candidate_frames = 0
        self._unknown_since = None
        self._capture_seed = None
        self._samples = []
        self.view = (FaceView("Checking for a face") if self.enabled else
                     FaceView("Recognition off", "Remember people on this device.", FaceAction.ENABLE))

    def set_enabled(self, enabled: bool) -> None:
        self.enabled = enabled
        self._failure = None
        self.reset()

    def start_capture(self) -> bool:
        now = time.monotonic()
        if (self.view.action is not FaceAction.REMEMBER or self._last_sample is None
                or self._last_scan_at is None
                or now - self._last_scan_at > _FRESH_FOR):
            return False
        self._begin_capture(self._last_sample, now)
        return True

    def cancel_capture(self) -> None:
        if self._capture_seed is not None:
            self._previous_prompts.append(self._capture_seed)
        self.reset()

    def _begin_capture(self, sample: FaceSample, now: float) -> None:
        self._capture_seed = sample.embedding
        self._capture_started = now
        self._last_saved_at = now
        self.view = FaceView("Capturing face", "Look ahead, then turn slightly.", FaceAction.CANCEL)

    def update(self, frame: np.ndarray | None, *, auto_prompt: bool = True) -> FaceEnrollment | None:
        if not self.enabled:
            return None
        if frame is None:
            if self._last_scan_at is not None or self.capturing:
                self.reset()
            self._valid_after = time.monotonic()
            self.view = FaceView("Camera unavailable")
            return None
        if self._failure:
            self.view = self._failure
            return None

        now = time.monotonic()
        if self.capturing and now - self._capture_started > _CAPTURE_TIMEOUT:
            self.reset()
        if self._last_scan_at is not None and now - self._last_scan_at > _FRESH_FOR:
            self.reset()

        enrollment = None
        if self._pending is not None and self._pending.done():
            pending, self._pending = self._pending, None
            if self._submitted_at >= self._valid_after:
                try:
                    scan, profile = pending.result()
                    if now - self._submitted_at <= _FRESH_FOR:
                        enrollment = self._observe(scan, profile, self._submitted_at, auto_prompt=auto_prompt)
                except (OSError, ValueError, TypeError, sqlite3.Error, cv2.error) as error:
                    logger.warning("Face recognition could not run: %s", error)
                    self.reset()
                    hint = ("Run scripts/download_models.py." if isinstance(error, FileNotFoundError)
                            else "Check the face models and saved profiles.")
                    self._failure = self.view = FaceView("Recognition unavailable", hint, FaceAction.RETRY)
                    return None
        if enrollment is None and self._pending is None and now - self._submitted_at >= _SCAN_INTERVAL:
            self._submitted_at = now
            self._pending = self._executor.submit(self._scan, frame.copy())
        return enrollment

    def _scan(self, frame: np.ndarray) -> tuple[FaceScan, FaceProfile | None]:
        if self._analyzer is None:
            self._analyzer = FaceAnalyzer()
        scan = self._analyzer.scan(frame)
        profile = match_profile(scan.sample.embedding, self.profiles.list()) if scan.sample else None
        return scan, profile

    def _observe(
        self, scan: FaceScan, profile: FaceProfile | None, captured_at: float,
        *, auto_prompt: bool = True,
    ) -> FaceEnrollment | None:
        self._last_scan_at = captured_at
        previous_sample, self._last_sample = self._last_sample, scan.sample
        self.presence = None
        if self.capturing:
            if captured_at < self._capture_started:
                return None
            return self._capture(scan, profile, captured_at)

        same_face = (
            previous_sample is not None and scan.sample is not None
            and float(previous_sample.embedding @ scan.sample.embedding) >= MIN_SIMILARITY
        )
        if profile is None:
            self._candidate_id = None
            self._candidate_frames = 0
            if scan.sample is None:
                self._unknown_since = None
                self.view = FaceView(scan.status, scan.hint)
            else:
                self.presence = FacePresence(scan.sample.embedding)
                self._observe_unknown(scan.sample, same_face, captured_at, auto_prompt)
            return None

        self._unknown_since = None
        self._candidate_frames = self._candidate_frames + 1 if same_face and self._candidate_id == profile.id else 1
        self._candidate_id = profile.id
        if self._candidate_frames >= _MATCH_FRAMES:
            self.presence = FacePresence(scan.sample.embedding, profile.id, profile.name)
            self.view = FaceView("Person recognized", name=profile.name)
        else:
            self.presence = FacePresence(scan.sample.embedding)
            self.view = FaceView("Checking face", "Hold still for a moment.")
        return None

    def _observe_unknown(self, sample: FaceSample, same_face: bool, captured_at: float, auto_prompt: bool) -> None:
        if not auto_prompt:
            self._unknown_since = None
            self.view = FaceView("Unknown person", "Select Remember face to add a name.", FaceAction.REMEMBER)
            return
        if not same_face or self._unknown_since is None:
            self._unknown_since = captured_at
        prompted = any(float(previous @ sample.embedding) >= MIN_SIMILARITY for previous in self._previous_prompts)
        hint = "Select Remember face to add a name." if prompted else "Hold still to add a name."
        self.view = FaceView("Unknown person", hint, FaceAction.REMEMBER)
        if not prompted and captured_at - self._unknown_since >= _AUTO_PROMPT_DELAY:
            self._begin_capture(sample, captured_at)

    def _capture(
        self, scan: FaceScan, profile: FaceProfile | None, captured_at: float,
    ) -> FaceEnrollment | None:
        sample = scan.sample
        if sample is None:
            if scan.status in ("No face in view", "Multiple faces in view"):
                self.reset()
                self.view = FaceView(scan.status, scan.hint)
            else:
                self.view = FaceView("Capturing face", scan.hint, FaceAction.CANCEL)
            return None

        if profile is not None or any(float(reference @ sample.embedding) < MIN_SIMILARITY
                                      for reference in (self._capture_seed, *self._samples)):
            self.reset()
            self.view = FaceView("Capture stopped", "Keep the same person in view.")
            return None
        if captured_at - self._last_saved_at >= _SAMPLE_INTERVAL:
            self._last_saved_at = captured_at
            self._samples.append(sample.embedding)
        if len(self._samples) < SAMPLE_COUNT:
            self.view = FaceView(f"Capturing face  {len(self._samples)}/{SAMPLE_COUNT}",
                                 "Look ahead, then turn slightly.", FaceAction.CANCEL)
            return None
        enrollment = FaceEnrollment(self._samples, sample.portrait)
        self._previous_prompts.append(sample.embedding)
        self.reset()
        return enrollment
