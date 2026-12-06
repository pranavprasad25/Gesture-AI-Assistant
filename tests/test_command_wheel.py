import unittest
from types import SimpleNamespace
from unittest.mock import patch

from src.command_wheel import CommandWheel


class CommandWheelTests(unittest.TestCase):
    def setUp(self):
        self.wheel = CommandWheel()
        self.hand = SimpleNamespace(
            handedness="Right", landmarks=[SimpleNamespace(x=30, y=30) for _ in range(21)],
        )
        self.window = self.enterContext(patch("src.command_wheel.foreground_window", return_value=42))
        self.enterContext(patch("src.command_wheel.window_application", return_value="chrome.exe"))
        self.enterContext(patch("src.command_wheel.pyautogui.position", return_value=(400, 300)))

    def open_wheel(self):
        for now in (0.0, 0.24, 0.48):
            self.assertEqual(self.wheel.update(self.hand, "Open palm", now, available=True), (True, None))
        self.assertEqual(self.wheel.view.title, "Browser")

    def test_point_and_pinch_select_one_shortcut(self):
        self.open_wheel()
        self.hand.landmarks[8] = SimpleNamespace(x=70, y=30)
        with patch("src.command_wheel.recognize", side_effect=("Point", "Pinch", "Pinch")):
            self.wheel.update(self.hand, "Point", 0.55, available=True)
            self.assertEqual(self.wheel.view.selected, 1)
            consumed, shortcut = self.wheel.update(self.hand, None, 0.60, available=True)
            self.assertTrue(consumed)
            self.assertEqual(shortcut.keys, ("ctrl", "tab"))
            self.assertIsNone(self.wheel.view)
            self.assertEqual(self.wheel.update(self.hand, None, 0.64, available=True), (True, None))

    def test_focus_or_tracking_loss_dismisses_the_wheel(self):
        self.open_wheel()
        self.window.return_value = 43
        self.assertEqual(self.wheel.update(self.hand, "Pinch", 0.57, available=True), (True, None))
        self.assertIsNone(self.wheel.view)
        self.wheel.reset()
        self.open_wheel()
        self.assertEqual(self.wheel.update(None, None, 0.9, available=True), (True, None))
        self.assertIsNone(self.wheel.view)
