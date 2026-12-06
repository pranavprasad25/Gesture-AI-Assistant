import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from src.desktop_settings import DesktopSettings
from src.gesture_studio import GestureBinding, GestureStudio, LearnedGestureInput, match_trace, normalize_trace


ZIGZAG = [(0.1, 0.1), (0.2, 0.1), (0.3, 0.1), (0.4, 0.1),
          (0.3, 0.2), (0.2, 0.3), (0.1, 0.4), (0.25, 0.4), (0.4, 0.4)]


class GestureStudioTests(unittest.TestCase):
    def test_translation_and_size_do_not_change_match_but_direction_does(self):
        trace = normalize_trace(ZIGZAG)
        bindings = {0: GestureBinding(0, (trace,) * 3)}
        resized = normalize_trace([(x * 1.8 + 0.16, y * 1.8 - 0.05) for x, y in ZIGZAG])
        self.assertEqual(match_trace(resized, bindings).label, "Study setup")
        self.assertIsNone(match_trace(normalize_trace(list(reversed(ZIGZAG))), bindings))
        self.assertIsNone(match_trace(trace, {**bindings, 1: GestureBinding(1, (trace,) * 3)}))

    def test_three_recordings_save_and_survive_reload(self):
        settings = DesktopSettings()
        studio = GestureStudio(settings.gesture_bindings)
        for repetition in range(3):
            start = repetition * 5
            studio.start(start)
            for index, (x, y) in enumerate(ZIGZAG):
                studio.update(self._hand(x, y), "Point", 1000, start + index * 0.08)
            studio.update(None, None, 1000, start + 1)
        self.assertTrue(studio.save())
        with TemporaryDirectory() as folder:
            path = Path(folder) / "settings.json"
            settings.save(path)
            self.assertEqual(DesktopSettings.load(path).gesture_bindings, settings.gesture_bindings)

    def test_shortcut_only_runs_after_arming_and_lowers_hand(self):
        trace = normalize_trace(ZIGZAG)
        player = LearnedGestureInput({0: GestureBinding(1, (trace,) * 3)})
        hand = self._hand(0.4, 0.4)
        self.assertEqual(player.update(hand, "Point", 1000, 0.0, available=True), (False, None))
        with patch("src.gesture_studio.foreground_window", return_value=42):
            for now in (0.1, 0.33, 0.57):
                player.update(hand, "Four fingers", 1000, now, available=True)
            for index, (x, y) in enumerate(ZIGZAG):
                self.assertEqual(
                    player.update(self._hand(x, y), "Point", 1000, 0.7 + index * 0.08, available=True),
                    (True, None),
                )
            consumed, shortcut = player.update(None, None, 1000, 1.6, available=True)
            self.assertTrue(consumed)
            self.assertEqual(shortcut.label, "Screenshot")

    @staticmethod
    def _hand(x: float, y: float):
        return SimpleNamespace(handedness="Right", landmarks=[SimpleNamespace(x=x * 1000, y=y * 1000)] * 21)
