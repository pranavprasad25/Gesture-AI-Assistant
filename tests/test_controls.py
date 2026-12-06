import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from src.actions import ActionDispatcher, GestureHold
from src.desktop_settings import DesktopSettings
from src.gesture_recognizer import PinchDetector, recognize
from src.mouse_controller import MouseController


def pose_points(raised, thumb="tucked", mirror=False):
    points = [SimpleNamespace(x=50, y=70) for _ in range(21)]

    def point(index, x, y):
        points[index] = SimpleNamespace(x=100 - x if mirror else x, y=y)

    for index, base in enumerate((5, 9, 13, 17)):
        x = 43 + index * 5.5
        point(base, x, 51)
        point(base + 1, x, 41)
        point(base + 3, x if raised[index] else x + 1.5, 28 if raised[index] else 53)

    point(2, 43, 62)
    positions = {
        "wide": ((38, 59), (30, 55)),
        "up": ((40, 56), (37, 47)),
        "down": ((40, 69), (37, 78)),
        "tucked": ((39, 62), (44, 59)),
    }
    joint, tip = positions[thumb]
    point(3, *joint)
    point(4, *tip)
    return SimpleNamespace(landmarks=points)


class RecognitionTests(unittest.TestCase):
    def test_gestures_work_for_both_hands(self):
        cases = [
            ((1, 0, 0, 0), "tucked", "Point"),
            ((1, 1, 0, 0), "tucked", "Peace sign"),
            ((1, 1, 1, 0), "tucked", "Three fingers"),
            ((1, 1, 1, 1), "tucked", "Four fingers"),
            ((1, 1, 1, 1), "wide", "Open palm"),
            ((0, 0, 0, 0), "tucked", "Fist"),
            ((0, 0, 0, 0), "up", "Thumb up"),
            ((0, 0, 0, 0), "down", "Thumb down"),
        ]
        for fingers, thumb, pose in cases:
            for mirror in (False, True):
                with self.subTest(pose=pose, mirror=mirror):
                    self.assertEqual(recognize(pose_points(fingers, thumb, mirror)), pose)

    def test_incomplete_and_unmapped_poses(self):
        self.assertIsNone(recognize(SimpleNamespace(landmarks=[])))
        self.assertIsNone(recognize(pose_points((0, 1, 0, 0))))


class PinchTests(unittest.TestCase):
    def setUp(self):
        self.detector = PinchDetector()
        self.point = pose_points((1, 0, 0, 0))
        self.point.handedness = "Right"

        def pinch(thumb_x):
            hand = pose_points((1, 0, 0, 0))
            hand.handedness = "Right"
            hand.landmarks[8] = SimpleNamespace(x=42, y=39)
            hand.landmarks[4] = SimpleNamespace(x=thumb_x, y=39)
            return hand

        self.closed = pinch(39)
        self.near = pinch(37)
        self.fist = pose_points((0, 0, 0, 0))
        self.fist.handedness = "Right"
        self.fist.landmarks[4] = self.fist.landmarks[8]
        self.peace = pose_points((1, 1, 0, 0))
        self.peace.handedness = "Right"

    def test_pinch_requires_pointing_and_stays_closed_through_small_jitter(self):
        self.assertNotEqual(recognize(self.closed), "Pinch")
        self.assertNotEqual(recognize(self.closed, self.detector, now=0.0), "Pinch")
        self.assertEqual(recognize(self.point, self.detector, now=0.1), "Point")
        self.assertNotEqual(recognize(self.near, self.detector, now=0.15), "Pinch")
        self.assertEqual(recognize(self.closed, self.detector, now=0.20), "Pinch")
        self.assertEqual(recognize(self.near, self.detector, now=0.25), "Pinch")
        self.assertEqual(recognize(self.point, self.detector, now=0.30), "Point")
        self.assertNotEqual(recognize(self.near, self.detector, now=0.34), "Pinch")
        self.assertEqual(recognize(self.closed, self.detector, now=0.38), "Pinch")

    def test_hand_loss_hand_change_and_fist_disarm_pinch(self):
        recognize(self.point, self.detector, now=0.0)
        self.assertEqual(recognize(self.fist, self.detector, now=0.10), "Fist")
        self.assertNotEqual(recognize(self.closed, self.detector, now=0.15), "Pinch")
        recognize(self.point, self.detector, now=0.20)
        self.assertIsNone(recognize(None, self.detector, now=0.22))
        self.assertNotEqual(recognize(self.closed, self.detector, now=0.24), "Pinch")
        recognize(self.point, self.detector, now=0.30)
        self.closed.handedness = "Left"
        self.assertNotEqual(recognize(self.closed, self.detector, now=0.35), "Pinch")
        recognize(self.point, self.detector, now=0.4)
        self.closed.handedness = "Right"
        self.assertNotEqual(recognize(self.closed, self.detector, now=0.8), "Pinch")
        self.assertEqual(recognize(self.peace, self.detector, now=0.84), "Peace sign")

    @patch("src.actions.time.monotonic", side_effect=[0.0, 0.24, 0.30, 0.55, 0.64, 0.70, 0.95])
    def test_optional_pinch_dispatch_clicks_once_without_moving_and_leaves_peace_available(self, _clock):
        mouse = Mock()
        settings = DesktopSettings()
        dispatcher = ActionDispatcher(mouse, settings)
        self.addCleanup(dispatcher.close)
        dispatcher.configure(enabled=True)
        dispatcher.update("Pinch", "Right")
        dispatcher.update("Pinch", "Right")
        mouse.click.assert_not_called()

        settings.pinch_click = True
        dispatcher.update("Pinch", "Right", 0.25, 0.75)
        dispatcher.update("Pinch", "Right", 0.25, 0.75)
        self.assertEqual(mouse.click.call_count, 1)
        dispatcher.update("Pinch", "Right", 0.75, 0.25)
        self.assertEqual(mouse.click.call_count, 1)
        mouse.move.assert_not_called()

        dispatcher.update("Peace sign", "Right")
        dispatcher.update("Peace sign", "Right")
        self.assertEqual(mouse.click.call_count, 2)

    def test_an_open_point_rearms_a_pinch_click_after_one_sample(self):
        hold = GestureHold()
        hold.update("Pinch", 0.0)
        self.assertEqual(hold.update("Pinch", 0.24), "Pinch")
        self.assertIsNone(hold.update("Point", 0.27))
        self.assertIsNone(hold.update("Pinch", 0.29))
        self.assertEqual(hold.update("Pinch", 0.53), "Pinch")


class ActionTests(unittest.TestCase):
    def test_one_action_per_hold_until_stable_release(self):
        hold = GestureHold()
        self.assertIsNone(hold.update("Peace sign", 0.0))
        self.assertEqual(hold.update("Peace sign", 0.23), "Peace sign")
        self.assertIsNone(hold.update(None, 0.27))
        self.assertIsNone(hold.update("Peace sign", 0.3))
        self.assertIsNone(hold.update("Peace sign", 0.53))
        self.assertIsNone(hold.update(None, 0.57))
        self.assertIsNone(hold.update(None, 0.81))
        self.assertIsNone(hold.update("Peace sign", 0.85))
        self.assertEqual(hold.update("Peace sign", 1.09), "Peace sign")

    def test_progress_uses_the_click_delay_and_resets_on_tracking_loss(self):
        hold = GestureHold()
        self.assertIsNone(hold.update("Peace sign", 0.0, click_hold=0.50))
        self.assertEqual(hold.progress, 0.0)
        self.assertIsNone(hold.update("Peace sign", 0.25, click_hold=0.50))
        self.assertAlmostEqual(hold.progress, 0.50)
        self.assertEqual(hold.update("Peace sign", 0.50, click_hold=0.50), "Peace sign")
        self.assertTrue(hold.latched)
        self.assertEqual(hold.progress, 1.0)
        self.assertIsNone(hold.update(None, 0.55, click_hold=0.50))
        self.assertFalse(hold.latched)
        self.assertEqual(hold.progress, 0.0)
        self.assertIsNone(hold.update("Peace sign", 0.58, click_hold=0.50))
        self.assertTrue(hold.latched)
        self.assertEqual(hold.progress, 1.0)

    def test_progress_starts_over_after_a_gap_or_a_different_gesture(self):
        hold = GestureHold()
        hold.update("Fist", 0.0)
        hold.update("Fist", 0.11)
        self.assertAlmostEqual(hold.progress, 0.50)
        hold.update("Fist", 0.60)
        self.assertEqual(hold.progress, 0.0)
        hold.update("Fist", 0.71)
        self.assertAlmostEqual(hold.progress, 0.50)
        hold.update("Thumb up", 0.76)
        self.assertEqual(hold.progress, 0.0)

    @patch("src.actions.pyautogui.press")
    @patch("src.actions.time.monotonic", side_effect=[0.0, 0.30, 0.48, 0.72, 0.93, 1.16])
    def test_explicit_enable_and_selected_mode(self, _clock, media_key):
        mouse = Mock()
        dispatcher = ActionDispatcher(mouse)
        self.addCleanup(dispatcher.close)
        dispatcher.update("Peace sign", "Right")
        mouse.click.assert_not_called()
        dispatcher.configure(enabled=True)
        dispatcher.update("Fist", "Right")
        dispatcher.update("Fist", "Right")
        media_key.assert_not_called()
        dispatcher.configure(mode="Media")
        dispatcher.update("Fist", "Right")
        dispatcher.update("Fist", "Right")
        dispatcher.update("Fist", "Right")
        dispatcher.update("Fist", "Right")
        media_key.assert_called_once_with("playpause")

    @patch("src.actions.time.monotonic", side_effect=[0.0, 0.24, 0.48])
    def test_pause_discards_pending_click_until_reenabled(self, _clock):
        mouse = Mock()
        dispatcher = ActionDispatcher(mouse)
        self.addCleanup(dispatcher.close)
        dispatcher.configure(enabled=True)
        dispatcher.update("Peace sign", "Right")
        dispatcher.pause("Actions paused by global shortcut")
        dispatcher.update("Peace sign", "Right")
        self.assertFalse(dispatcher.enabled)
        self.assertEqual(dispatcher.status, "Actions paused by global shortcut")
        mouse.click.assert_not_called()

        dispatcher.configure(enabled=True)
        dispatcher.update("Peace sign", "Right")
        mouse.click.assert_not_called()
        dispatcher.update("Peace sign", "Right")
        mouse.click.assert_called_once()

    @patch("src.mouse_controller.pyautogui.size", return_value=(1920, 1080))
    @patch("src.mouse_controller.pyautogui.scroll")
    def test_scroll_reentry_establishes_fresh_anchor(self, scroll, _screen_size):
        mouse = MouseController()
        self.assertIsNone(mouse.scroll(0.6))
        self.assertEqual(mouse.scroll(0.5), "Scrolled up")
        mouse.reset_scroll()
        self.assertIsNone(mouse.scroll(0.8))
        self.assertEqual(mouse.scroll(0.9), "Scrolled down")
        self.assertEqual([call.args[0] for call in scroll.call_args_list], [2, -2])


if __name__ == "__main__":
    unittest.main()
