import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

import numpy as np

from src.actions import ActionDispatcher
from src.control_handoff import ControlHandoff
from src.desktop_settings import DesktopSettings
from src.face_memory import FacePresence
from src.face_profiles import EMBEDDING_SIZE, SAMPLE_COUNT, FaceProfiles


class ControlHandoffTests(unittest.TestCase):
    def setUp(self):
        self.settings = DesktopSettings()
        self.dispatcher = ActionDispatcher(Mock(), self.settings)
        self.addCleanup(self.dispatcher.close)
        self.profiles = Mock()
        self.profiles.load_controls.return_value = {"mode": "Media", "sensitivity": 0.64}
        self.handoff = ControlHandoff(self.settings, self.dispatcher, self.profiles)
        vectors = np.eye(2, EMBEDDING_SIZE, dtype=np.float32)
        self.alex = FacePresence(vectors[0], 1, "Alex")
        self.guest = FacePresence(vectors[1])
        self.handoff.toggle()

    def claim(self, face, start):
        for interval in (0.0, 0.26, 0.53, 0.80):
            self.assertTrue(self.handoff.update(face, "Right", "Thumb up", start + interval, available=True))
            self.assertFalse(self.dispatcher.enabled)
        self.assertTrue(self.handoff.update(face, None, None, start + 0.86, available=True))
        self.assertTrue(self.dispatcher.enabled)

    def test_named_operator_loads_preferences_then_switches_to_a_guest(self):
        self.claim(self.alex, 0)
        self.assertEqual(self.dispatcher.mode, "Media")
        self.assertEqual(self.settings.sensitivity, 0.64)
        self.assertEqual(self.handoff.global_settings().sensitivity, 0.45)
        self.assertTrue(self.handoff.save_controls())
        self.profiles.save_controls.assert_called_once()
        self.assertTrue(self.handoff.update(self.guest, None, None, 0.90, available=True))
        self.assertFalse(self.dispatcher.enabled)
        self.claim(self.guest, 1)
        self.assertEqual(self.dispatcher.mode, "Pointer")
        self.assertEqual(self.settings.sensitivity, 0.45)
        self.assertFalse(self.handoff.can_save)

    def test_no_face_and_manual_pause_require_a_new_deliberate_claim(self):
        self.claim(self.alex, 0)
        self.dispatcher.pause("Global pause")
        for now in (0.91, 1.1, 1.35, 1.6, 1.85):
            self.handoff.update(self.alex, "Right", "Thumb up", now, available=True)
        self.assertFalse(self.dispatcher.enabled)
        self.handoff.update(self.alex, None, None, 1.95, available=True)
        self.claim(self.alex, 2)
        self.handoff.update(None, "Right", "Point", 2.97, available=True)
        self.assertFalse(self.dispatcher.enabled)
        self.assertIsNone(self.handoff.owner)

    def test_forgetting_a_face_removes_its_control_preferences(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "faces.sqlite3"
            profiles = FaceProfiles(path)
            profiles.add("Alex", [self.alex.embedding] * SAMPLE_COUNT)
            person, = profiles.list()
            profiles.save_controls(person.id, {"sensitivity": 0.64})
            self.assertEqual(FaceProfiles(path).load_controls(person.id), {"sensitivity": 0.64})
            profiles.remove(person.id)
            self.assertIsNone(profiles.load_controls(person.id))
