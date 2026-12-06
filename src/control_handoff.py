"""Pause when the current operator leaves and require a deliberate handoff."""

from dataclasses import asdict, dataclass, replace
import logging
import sqlite3

from src.actions import CONTROLS
from src.desktop_settings import CLICK_HOLD_RANGE, REACH_RANGE, SENSITIVITY_RANGE, DesktopSettings
from src.face_memory import FacePresence
from src.face_profiles import MIN_SIMILARITY

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ControlPreset:
    mode: str
    reach: float
    sensitivity: float
    click_hold: float
    pinch_click: bool

    @classmethod
    def from_settings(cls, mode: str, settings: DesktopSettings):
        return cls(mode, settings.reach, settings.sensitivity, settings.click_hold, settings.pinch_click)

    @classmethod
    def load(cls, data, fallback):
        if not isinstance(data, dict):
            return fallback
        valid = asdict(fallback)
        if data.get("mode") in tuple(CONTROLS):
            valid["mode"] = data["mode"]
        if type(data.get("pinch_click")) is bool:
            valid["pinch_click"] = data["pinch_click"]
        for key, (minimum, maximum) in (
            ("reach", REACH_RANGE), ("sensitivity", SENSITIVITY_RANGE), ("click_hold", CLICK_HOLD_RANGE),
        ):
            value = data.get(key)
            if type(value) in (int, float) and minimum <= value <= maximum:
                valid[key] = value
        return cls(**valid)

    def apply(self, settings: DesktopSettings) -> None:
        settings.reach = self.reach
        settings.sensitivity = self.sensitivity
        settings.click_hold = self.click_hold
        settings.pinch_click = self.pinch_click


def _same_face(first: FacePresence, second: FacePresence | None) -> bool:
    if second is None:
        return False
    if first.profile_id is not None and second.profile_id is not None and first.profile_id != second.profile_id:
        return False
    return float(first.embedding @ second.embedding) >= MIN_SIMILARITY


class ControlHandoff:
    def __init__(self, settings, dispatcher, profiles) -> None:
        self.settings = settings
        self.dispatcher = dispatcher
        self.profiles = profiles
        self._default = None
        self.owner = None
        self.message = ""
        self._was_active = False
        self._require_neutral = False
        self._reset_claim()

    @property
    def enabled(self) -> bool:
        return self._default is not None

    @property
    def can_save(self) -> bool:
        return self.owner is not None and self.owner.profile_id is not None

    def toggle(self) -> None:
        self.owner = None
        self._was_active = False
        self._require_neutral = False
        self._reset_claim()
        if self._default is None:
            self._default = ControlPreset.from_settings(self.dispatcher.mode, self.settings)
            self.dispatcher.pause("Hold thumbs up to take controls")
            self.message = "Hold thumbs up to take controls."
        else:
            self._default.apply(self.settings)
            self.dispatcher.configure(mode=self._default.mode, enabled=False)
            self._default = None
            self.message = ""

    def global_settings(self) -> DesktopSettings:
        if self._default is None:
            return self.settings
        settings = replace(self.settings)
        self._default.apply(settings)
        return settings

    def save_controls(self) -> bool:
        if not self.can_save:
            return False
        preset = ControlPreset.from_settings(self.dispatcher.mode, self.settings)
        try:
            self.profiles.save_controls(self.owner.profile_id, asdict(preset))
        except (OSError, sqlite3.Error) as error:
            logger.warning("Could not save operator preferences: %s", error)
            self.dispatcher.status = "Could not save personal controls"
            return False
        self.dispatcher.status = "Personal controls saved"
        return True

    def _reset_claim(self) -> None:
        self._claim_face = None
        self._hand = None
        self._ready = False
        self._last_sample = None

    def update(self, face, handedness, pose, now: float, *, available: bool) -> bool:
        if not self.enabled:
            return False
        if self.owner is not None and not _same_face(self.owner, face):
            self.owner = None
            self._reset_claim()
            self.dispatcher.pause("Operator left. Actions paused.")
        if self.dispatcher.enabled and self.owner is not None and available:
            self._was_active = True
            self.message = "Personal controls active." if self.owner.profile_id is not None else "Guest controls active."
            return False
        if self._was_active:
            self._was_active = False
            self._require_neutral = True
        if self.dispatcher.enabled:
            self.dispatcher.pause("Waiting for an operator")
        if not available or face is None:
            self._reset_claim()
            self.message = "Show one clear face to take controls."
            return True
        if self._require_neutral:
            if pose == "Thumb up":
                self.message = "Lower your thumb before taking controls."
                return True
            self._require_neutral = False

        if self._claim_face is not None and (
            not _same_face(self._claim_face, face) or now - self._last_sample > 0.35
        ):
            self._reset_claim()
        if pose == "Thumb up" and handedness is not None:
            if self._claim_face is None or self._hand != handedness:
                self._claim_face, self._hand = face, handedness
                self._since, self._ready = now, False
            self._last_sample = now
            self._ready = now - self._since >= 0.75
            self.message = "Release to take controls." if self._ready else "Keep holding thumbs up."
        elif self._ready:
            self._claim_controls(face)
        else:
            self._reset_claim()
            self.message = "Hold thumbs up to take controls."
        return True

    def _claim_controls(self, face: FacePresence) -> None:
        if self.owner is not None and face.profile_id is None:
            face = FacePresence(face.embedding, self.owner.profile_id, self.owner.name)
        mode = self.dispatcher.mode
        if self.owner is None or self.owner.profile_id != face.profile_id:
            preset = self._default
            if face.profile_id is not None:
                try:
                    preset = ControlPreset.load(self.profiles.load_controls(face.profile_id), preset)
                except (OSError, sqlite3.Error, ValueError) as error:
                    logger.warning("Could not load operator preferences: %s", error)
            preset.apply(self.settings)
            mode = preset.mode
        self.owner = face
        self._reset_claim()
        self.dispatcher.configure(mode=mode, enabled=True)
        self._was_active = True
        self.message = "Personal controls active." if face.name else "Guest controls active."
