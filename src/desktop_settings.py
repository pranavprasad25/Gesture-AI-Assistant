"""Read and save the user's desktop calibration preferences."""

from __future__ import annotations

import json
import logging
import os
from dataclasses import asdict, dataclass, field
from math import isfinite
from pathlib import Path
from tempfile import NamedTemporaryFile

from src.config import CAMERA_INDEX
from src.gesture_studio import GestureBinding, load_bindings

REACH_RANGE = (0.40, 0.88)
SENSITIVITY_RANGE = (0.15, 0.85)
CLICK_HOLD_RANGE = (0.10, 0.75)
DEFAULT_CLICK_HOLD = 0.22
MAX_CAMERA_INDEX = 255

logger = logging.getLogger(__name__)


def settings_path() -> Path:
    local_data = os.getenv("LOCALAPPDATA")
    folder = Path(local_data) if local_data else Path.home() / ".config"
    return folder / "GestureAI" / "settings.json"


@dataclass
class DesktopSettings:
    camera_index: int = max(0, min(MAX_CAMERA_INDEX, CAMERA_INDEX))
    reach: float = 0.72
    sensitivity: float = 0.45
    click_hold: float = DEFAULT_CLICK_HOLD
    pinch_click: bool = False
    face_recognition: bool = True
    gesture_bindings: dict[int, GestureBinding] = field(default_factory=dict)

    @classmethod
    def load(cls, path: Path) -> DesktopSettings:
        defaults = cls()
        try:
            saved = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return defaults
        except (OSError, ValueError) as error:
            logger.warning("Could not load desktop settings: %s", error)
            return defaults
        if not isinstance(saved, dict):
            return defaults

        if type(saved.get("pinch_click")) is bool:
            defaults.pinch_click = saved["pinch_click"]
        if type(saved.get("face_recognition")) is bool:
            defaults.face_recognition = saved["face_recognition"]
        defaults.gesture_bindings = load_bindings(saved.get("gesture_bindings"))
        index = saved.get("camera_index")
        if type(index) is int and 0 <= index <= MAX_CAMERA_INDEX:
            defaults.camera_index = index
        for name, (minimum, maximum) in (
            ("reach", REACH_RANGE), ("sensitivity", SENSITIVITY_RANGE), ("click_hold", CLICK_HOLD_RANGE),
        ):
            value = saved.get(name)
            if type(value) in (int, float) and minimum <= value <= maximum and isfinite(value):
                setattr(defaults, name, float(value))
        return defaults

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        temp_path = None
        try:
            with NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=path.parent, suffix=".tmp", delete=False,
            ) as pending:
                temp_path = Path(pending.name)
                json.dump(asdict(self), pending, indent=2)
                pending.write("\n")
            temp_path.replace(path)
        finally:
            if temp_path is not None:
                temp_path.unlink(missing_ok=True)
