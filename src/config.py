"""Camera and hand-tracking configuration."""

import os
import sys
from pathlib import Path

from dotenv import dotenv_values

_local_settings = {} if getattr(sys, "frozen", False) else dotenv_values()


def _setting(name: str, default: str) -> str:
    return os.getenv(name) or _local_settings.get(name) or default


CAMERA_INDEX = int(_setting("CAMERA_INDEX", "0"))
FRAME_WIDTH = int(_setting("FRAME_WIDTH", "640"))
FRAME_HEIGHT = int(_setting("FRAME_HEIGHT", "480"))
HAND_LANDMARKER_MODEL = _setting(
    "HAND_LANDMARKER_MODEL", str(Path(__file__).resolve().parents[1] / "models" / "hand_landmarker.task"),
)
WINDOW_NAME = "Gesture AI Assistant"
