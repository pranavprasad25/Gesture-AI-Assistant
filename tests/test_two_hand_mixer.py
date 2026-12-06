import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np

from src.actions import ActionDispatcher
from src.hand_tracker import HandTracker
from src.two_hand_mixer import TwoHandMixer


def hand(side, height=80):
    return SimpleNamespace(handedness=side, landmarks=[SimpleNamespace(x=20, y=height)] * 21)


class TwoHandMixerTests(unittest.TestCase):
    def setUp(self):
        self.mixer = TwoHandMixer()
        self.mixer.cycle_mode()

    def test_primary_side_is_stable_when_landmarker_order_changes(self):
        right, left = hand("Right"), hand("Left")
        self.assertEqual(self.mixer.select_hands((left, right)), (right, left))
        self.assertEqual(self.mixer.select_hands((right, left)), (right, left))
        self.assertEqual(self.mixer.select_hands((left,)), (None, left))
        self.assertEqual(self.mixer.select_hands((right, hand("Right"))), (None, None))
        self.mixer.switch_pointer()
        self.assertEqual(self.mixer.select_hands((right, left)), (left, right))

    @patch("src.two_hand_mixer.recognize", return_value="Pinch")
    def test_secondary_drag_has_a_dead_zone_and_stops_when_pointer_is_lost(self, _recognize):
        self.assertEqual(self.mixer.update(hand("Left", 80), "Point", 200, 0.0, available=True), 0)
        self.assertEqual(self.mixer.update(hand("Left", 78), "Point", 200, 0.08, available=True), 0)
        self.assertEqual(self.mixer.update(hand("Left", 65), "Point", 200, 0.16, available=True), 3)
        self.assertEqual(self.mixer.update(hand("Left", 64), None, 200, 0.24, available=True), 0)
        self.assertEqual(self.mixer.update(hand("Left", 50), "Point", 200, 0.32, available=True), 0)
        self.assertEqual(self.mixer.update(hand("Left", 58), "Point", 200, 0.40, available=True), -1)

    @patch("src.actions.pyautogui.press")
    @patch("src.actions.pyautogui.scroll")
    def test_mixer_dispatches_volume_and_scroll_only_when_enabled(self, scroll, press):
        dispatcher = ActionDispatcher(Mock())
        self.addCleanup(dispatcher.close)
        dispatcher.mix("Volume", 2)
        press.assert_not_called()
        dispatcher.configure(enabled=True)
        dispatcher.mix("Volume", -2)
        press.assert_called_once_with("volumedown", presses=2)
        dispatcher.mix("Scroll", 3)
        scroll.assert_called_once_with(3)

    @patch("src.hand_tracker.mp.tasks.vision.HandLandmarker.create_from_options")
    def test_two_hand_landmarker_preserves_both_results_and_corrects_mirroring(self, create):
        landmark = SimpleNamespace(x=0.25, y=0.5)
        create.return_value.detect_for_video.return_value = SimpleNamespace(
            hand_landmarks=[[landmark] * 21] * 2,
            handedness=[[SimpleNamespace(category_name="Left")], [SimpleNamespace(category_name="Right")]],
        )
        with HandTracker(max_hands=2, mirrored=True) as tracker:
            hands = tracker.process_all(np.zeros((100, 200, 3), dtype=np.uint8))
        self.assertEqual(create.call_args.args[0].num_hands, 2)
        self.assertEqual([result.handedness for result in hands], ["Right", "Left"])
        self.assertEqual(hands[0].landmarks[8], (50, 50))
