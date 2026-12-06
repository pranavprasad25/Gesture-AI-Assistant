import unittest
from concurrent.futures import Future
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np

from src.face_memory import FaceAction, FaceMemory, FaceSample, FaceScan
from src.face_profiles import EMBEDDING_SIZE, SAMPLE_COUNT, FaceProfile, FaceProfiles, match_profile


def embedding(*components: float) -> np.ndarray:
    vector = np.zeros(EMBEDDING_SIZE, dtype=np.float32)
    vector[:len(components)] = components
    return vector / np.linalg.norm(vector)


def profile(profile_id: int, name: str, vector: np.ndarray) -> FaceProfile:
    return FaceProfile(profile_id, name, np.stack([vector] * SAMPLE_COUNT))


class FaceProfilesTests(unittest.TestCase):
    def test_profiles_survive_reopen_and_can_be_forgotten(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "faces.sqlite3"
            vector = embedding(1)
            FaceProfiles(path).add("  José  ", [vector] * SAMPLE_COUNT)

            reopened = FaceProfiles(path)
            saved = match_profile(vector, reopened.list())
            self.assertEqual(saved.name, "José")
            self.assertIsNone(match_profile(embedding(0, 1), reopened.list()))
            with self.assertRaisesRegex(ValueError, "already saved"):
                reopened.add("Another person", [vector] * SAMPLE_COUNT)
            with self.assertRaisesRegex(ValueError, "name is already saved"):
                reopened.add("JOSE\u0301", [embedding(0, 1)] * SAMPLE_COUNT)
            reopened.remove(saved.id)
            self.assertEqual(FaceProfiles(path).list(), [])

    def test_a_single_supporting_view_or_a_close_second_match_stays_unknown(self):
        query = embedding(1)
        unrelated = embedding(0, 1)
        lone_match = FaceProfile(1, "Alex", np.stack([query] + [unrelated] * (SAMPLE_COUNT - 1)))
        self.assertIsNone(match_profile(query, [lone_match]))

        people = [profile(1, "Alex", embedding(0.80, 0.60)),
                  profile(2, "Blair", embedding(0.76, 0.65))]
        self.assertIsNone(match_profile(query, people))


class FaceMemoryTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.memory = FaceMemory(FaceProfiles(Path(folder.name) / "faces.sqlite3"), enabled=True)
        self.addCleanup(self.memory.close)
        self.portrait = np.zeros((112, 112, 3), dtype=np.uint8)
        self.alex = FaceSample(embedding(1), self.portrait)
        self.blair = FaceSample(embedding(0, 1), self.portrait)
        self.alex_profile = profile(1, "Alex", self.alex.embedding)

    def _observe(self, at, sample=None, person=None, status="Unknown person"):
        return self.memory._observe(FaceScan(status, "", sample), person, at)

    def _start(self):
        self._observe(10, self.alex)
        with patch("src.face_memory.time.monotonic", return_value=10.1):
            self.assertTrue(self.memory.start_capture())

    def test_only_repeated_agreement_displays_a_name_and_loss_clears_it(self):
        self._observe(1, self.alex, self.alex_profile)
        self._observe(1.2, self.alex, self.alex_profile)
        self.assertIsNone(self.memory.view.name)
        self._observe(1.4, self.alex, self.alex_profile)
        self.assertEqual(self.memory.view.name, "Alex")

        self._observe(1.6, self.blair)
        self.assertIsNone(self.memory.view.name)
        self.assertEqual(self.memory.view.action, FaceAction.REMEMBER)
        self._observe(1.8, self.alex, self.alex_profile)
        self.assertIsNone(self.memory.view.name)

    def test_enrollment_captures_five_consistent_views_and_waits_to_save(self):
        self._start()
        for timestamp in (10.2, 10.4, 10.8, 11.2, 11.6):
            self.assertIsNone(self._observe(timestamp, self.alex))
        enrollment = self._observe(12.0, self.alex)
        self.assertEqual(len(enrollment.embeddings), SAMPLE_COUNT)
        self.assertFalse(self.memory.capturing)
        self.assertFalse(self.memory.profiles.path.exists())

    def test_unknown_person_is_prompted_automatically_only_once_per_session(self):
        for timestamp in (10.0, 10.45, 10.9):
            self.assertIsNone(self._observe(timestamp, self.alex))
            self.assertEqual(self.memory.view.status, "Unknown person")
        self._observe(11.35, self.alex)
        self.assertTrue(self.memory.capturing)
        for timestamp in (11.7, 12.05, 12.4, 12.75):
            self.assertIsNone(self._observe(timestamp, self.alex))
        self.assertEqual(len(self._observe(13.1, self.alex).embeddings), SAMPLE_COUNT)

        for timestamp in (14.0, 14.45, 14.9, 15.35):
            self.assertIsNone(self._observe(timestamp, self.alex))
        self.assertIs(self.memory.view.action, FaceAction.REMEMBER)
        self.assertFalse(self.memory.capturing)
        self.assertFalse(self.memory.profiles.path.exists())

    def test_cancelled_capture_leaves_another_person_eligible_for_a_prompt(self):
        self._start()
        self.memory.cancel_capture()
        for timestamp in (20.0, 20.45, 20.9, 21.35):
            self._observe(timestamp, self.alex)
        self.assertFalse(self.memory.capturing)

        for timestamp in (22.0, 22.45, 22.9, 23.35):
            self._observe(timestamp, self.blair)
        self.assertTrue(self.memory.capturing)

    def test_a_group_breaks_the_wait_for_an_automatic_prompt(self):
        self._observe(10.0, self.alex)
        self._observe(10.45, self.alex)
        self._observe(10.9, status="Multiple faces in view")
        self._observe(11.35, self.alex)
        self.assertFalse(self.memory.capturing)
        self.assertEqual(self.memory.view.status, "Unknown person")

    def test_capture_cancels_if_a_face_changes_or_more_people_enter(self):
        self._start()
        self._observe(10.5, self.alex)
        self._observe(10.9, self.blair)
        self.assertFalse(self.memory.capturing)
        self.assertEqual(self.memory.view.status, "Capture stopped")

        self._start()
        self._observe(10.5, self.alex)
        self._observe(10.9, status="Multiple faces in view")
        self.assertFalse(self.memory.capturing)
        self.assertIsNone(self.memory.view.name)

    def test_camera_loss_discards_pending_results_and_old_names(self):
        completed = Future()
        completed.set_result((FaceScan("Unknown person", "", self.alex), self.alex_profile))
        for timestamp in (10.0, 10.2, 10.4):
            self._observe(timestamp, self.alex, self.alex_profile)
        self.assertEqual(self.memory.view.name, "Alex")
        self.memory._pending = completed
        self.memory._submitted_at = 10.5

        with patch("src.face_memory.time.monotonic", return_value=10.6):
            self.memory.update(None)
        self.assertIsNone(self.memory.view.name)
        with patch("src.face_memory.time.monotonic", return_value=10.65):
            self.memory.update(self.portrait)
        self.assertIsNone(self.memory.view.name)
        self.assertIsNone(self.memory._candidate_id)


if __name__ == "__main__":
    unittest.main()
