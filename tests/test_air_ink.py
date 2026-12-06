import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PIL import Image

from src.actions import save_screenshot
from src.air_ink import AirInk


class AirInkTests(unittest.TestCase):
    def setUp(self):
        self.ink = AirInk((200, 160))
        self.mouse = Mock()
        self.mouse.target.side_effect = lambda x, y: (x * 200, y * 160)
        self.dispatcher = Mock(enabled=True)

    def step(self, pose, x, y, now):
        hand = SimpleNamespace(handedness="Right", landmarks=[SimpleNamespace(x=x, y=y)] * 21)
        with patch("src.air_ink.recognize", return_value=pose):
            self.ink.update(hand, (200, 160), self.mouse, self.dispatcher, now)

    def test_pen_lifts_between_strokes_and_undo_removes_only_the_last_one(self):
        self.step("Pinch", 15, 25, 0.0)
        self.step("Pinch", 40, 25, 0.1)
        self.step("Point", 90, 25, 0.2)
        self.step("Pinch", 110, 25, 0.3)
        self.step("Pinch", 135, 25, 0.4)
        image = self.ink.snapshot()
        self.assertEqual(image.getpixel((25, 25))[3], 255)
        self.assertEqual(image.getpixel((90, 25))[3], 0)
        self.assertEqual(image.getpixel((125, 25))[3], 255)
        self.ink.undo()
        self.assertEqual(self.ink.snapshot().getpixel((125, 25))[3], 0)

    def test_laser_renders_without_becoming_part_of_saved_ink(self):
        self.ink.set_tool("Laser")
        self.step("Pinch", 100, 70, 0.0)
        image, (left, top) = self.ink.surface()
        self.assertEqual(image.getpixel((100 - left, 70 - top))[:3], (255, 88, 108))
        self.assertIsNone(self.ink.snapshot())

    def test_open_palm_swipe_sends_one_targeted_slide_shortcut(self):
        with patch("src.air_ink.foreground_window", return_value=42):
            self.step("Open palm", 150, 75, 0.0)
            self.step("Open palm", 120, 74, 0.1)
            self.step("Open palm", 85, 73, 0.2)
            self.step("Open palm", 55, 73, 0.3)
        shortcut, target = self.dispatcher.run_shortcut.call_args.args
        self.assertEqual(shortcut.keys, ("pagedown",))
        self.assertEqual(target, 42)
        self.assertEqual(self.dispatcher.run_shortcut.call_count, 1)

    def test_annotated_screenshot_composites_ink(self):
        annotation = Image.new("RGBA", (4, 3))
        annotation.putpixel((2, 1), (90, 226, 255, 255))
        with TemporaryDirectory() as folder:
            with (patch("src.actions.sys.frozen", True, create=True),
                  patch("src.actions.settings_path", return_value=Path(folder) / "settings.json"),
                  patch("src.actions.ImageGrab.grab", return_value=Image.new("RGB", (4, 3), "black"))):
                path = save_screenshot(annotation)
            with Image.open(path) as png:
                self.assertEqual(png.getpixel((2, 1)), (90, 226, 255))
                self.assertEqual(png.getpixel((0, 0)), (0, 0, 0))
