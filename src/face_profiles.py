"""Keep named SFace templates in the current user's local app data."""

from __future__ import annotations

from contextlib import closing, contextmanager
from dataclasses import dataclass
import json
from pathlib import Path
import sqlite3
import unicodedata

import numpy as np

SAMPLE_COUNT = 5
EMBEDDING_SIZE = 128
MIN_SIMILARITY = 0.55
MATCH_MARGIN = 0.08
_ENCODING = np.dtype("<f4")


@dataclass(frozen=True)
class FaceProfile:
    id: int
    name: str
    samples: np.ndarray

    def score(self, embedding: np.ndarray) -> float:
        # Two reference views must support a match. One unusually high score is insufficient.
        return float(np.partition(self.samples @ embedding, -2)[-2])


def match_profile(embedding: np.ndarray, profiles: list[FaceProfile]) -> FaceProfile | None:
    ranked = sorted(((profile.score(embedding), profile) for profile in profiles),
                    key=lambda result: result[0], reverse=True)
    if not ranked or ranked[0][0] < MIN_SIMILARITY:
        return None
    if len(ranked) > 1 and ranked[0][0] - ranked[1][0] < MATCH_MARGIN:
        return None
    return ranked[0][1]


class FaceProfiles:
    def __init__(self, path: Path) -> None:
        self.path = path

    @contextmanager
    def _connect(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path, timeout=0.2)) as db, db:
            db.execute("PRAGMA foreign_keys = ON")
            db.execute("""
                CREATE TABLE IF NOT EXISTS sface_profiles (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    name_key TEXT NOT NULL UNIQUE,
                    samples BLOB NOT NULL
                )
            """)
            db.execute("""
                CREATE TABLE IF NOT EXISTS profile_controls (
                    profile_id INTEGER PRIMARY KEY REFERENCES sface_profiles(id) ON DELETE CASCADE,
                    settings TEXT NOT NULL
                )
            """)
            yield db

    @staticmethod
    def _profiles(db: sqlite3.Connection) -> list[FaceProfile]:
        rows = db.execute("SELECT id, name, samples FROM sface_profiles ORDER BY name_key")
        return [FaceProfile(profile_id, name, _validate_samples(np.frombuffer(samples, dtype=_ENCODING)))
                for profile_id, name, samples in rows]

    def list(self) -> list[FaceProfile]:
        with self._connect() as db:
            return self._profiles(db)

    def add(self, name: str, samples: list[np.ndarray]) -> None:
        name = unicodedata.normalize("NFC", " ".join(name.split()))
        if not 1 <= len(name) <= 48 or not name.isprintable():
            raise ValueError("Enter a name of 1 to 48 characters.")
        samples = _validate_samples(np.asarray(samples, dtype=_ENCODING))
        if np.min(samples @ samples.T) < MIN_SIMILARITY:
            raise ValueError("Face views did not agree. Cancel and capture the same person again.")
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            profiles = self._profiles(db)
            if any(profile.name.casefold() == name.casefold() for profile in profiles):
                raise ValueError("That name is already saved. Enter a distinct display name.")
            # Check the latest profiles inside the write transaction, including other app instances.
            for profile in profiles:
                matching_views = sum(profile.score(sample) >= MIN_SIMILARITY for sample in samples)
                if matching_views >= 2:
                    raise ValueError("This face is already saved or is too similar to a saved face.")
            db.execute("INSERT INTO sface_profiles (name, name_key, samples) VALUES (?, ?, ?)",
                       (name, name.casefold(), samples.tobytes()))

    def remove(self, profile_id: int) -> None:
        with self._connect() as db:
            db.execute("PRAGMA secure_delete = ON")
            db.execute("DELETE FROM sface_profiles WHERE id = ?", (profile_id,))

    def load_controls(self, profile_id: int) -> dict | None:
        with self._connect() as db:
            row = db.execute("SELECT settings FROM profile_controls WHERE profile_id = ?", (profile_id,)).fetchone()
            return json.loads(row[0]) if row else None

    def save_controls(self, profile_id: int, controls: dict) -> None:
        with self._connect() as db:
            db.execute("""
                INSERT INTO profile_controls (profile_id, settings) VALUES (?, ?)
                ON CONFLICT(profile_id) DO UPDATE SET settings = excluded.settings
            """, (profile_id, json.dumps(controls)))


def _validate_samples(samples: np.ndarray) -> np.ndarray:
    if samples.size == SAMPLE_COUNT * EMBEDDING_SIZE:
        samples = samples.reshape(SAMPLE_COUNT, EMBEDDING_SIZE)
        if np.allclose(np.linalg.norm(samples, axis=1), 1.0, atol=0.001):
            return samples
    raise ValueError("Saved face templates are invalid.")
