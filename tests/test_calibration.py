import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import MagicMock, patch

import numpy as np

from src.actions import GestureHold
from src.camera import DesktopCamera
from src.desktop_settings import DesktopSettings
from src.mouse_controller import MouseController


class DesktopSettingsTests(unittest.TestCase):
    def test_face_recognition_defaults_on_and_remembers_turn_off(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "settings.json"
            self.assertTrue(DesktopSettings.load(path).face_recognition)
            path.write_text('{"camera_index": 1}', encoding="utf-8")
            self.assertTrue(DesktopSettings.load(path).face_recognition)
            DesktopSettings(face_recognition=False).save(path)
            self.assertFalse(DesktopSettings.load(path).face_recognition)

    def test_save_load_preserves_calibration_and_selected_camera(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "desktop" / "settings.json"
            expected = DesktopSettings(
                camera_index=2, reach=0.58, sensitivity=0.62, click_hold=0.42,
                pinch_click=True, face_recognition=True,
            )
            expected.save(path)
            self.assertEqual(DesktopSettings.load(path), expected)
            self.assertEqual(list(path.parent.iterdir()), [path])

    def test_bad_values_fall_back_individually(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "settings.json"
            path.write_text(
                '{"camera_index": -2, "reach": 0, "sensitivity": 0.6, "click_hold": true, "pinch_click": "true"}',
                encoding="utf-8",
            )
            self.assertEqual(DesktopSettings.load(path), DesktopSettings(sensitivity=0.6))
            path.write_text("{incomplete", encoding="utf-8")
            with self.assertLogs("src.desktop_settings", "WARNING"):
                self.assertEqual(DesktopSettings.load(path), DesktopSettings())


class DesktopCameraTests(unittest.TestCase):
    @patch("src.camera.cv2.VideoCapture")
    def test_failed_switch_reopens_previous_camera(self, video_capture):
        original, missing, recovered, second = (MagicMock() for _ in range(4))
        first_frame = np.zeros((480, 640, 3), dtype=np.uint8)
        original.open.return_value = True
        original.read.return_value = True, first_frame
        missing.open.return_value = True
        missing.read.return_value = False, None
        recovered.open.return_value = True
        recovered.read.return_value = True, first_frame
        second.open.return_value = True
        second.read.return_value = True, first_frame
        video_capture.side_effect = [original, missing, recovered, second]

        camera = DesktopCamera()
        self.addCleanup(camera.close)
        self.assertTrue(camera.select(0))
        self.assertIs(camera.read(), first_frame)
        self.assertFalse(camera.select(1))
        original.release.assert_called_once()
        missing.release.assert_called_once()
        recovered.open.assert_called_once_with(0)
        self.assertEqual(camera.index, 0)
        self.assertTrue(camera.select(2))
        recovered.release.assert_called_once()
        self.assertEqual(camera.index, 2)
        camera.close()
        second.release.assert_called_once()
        self.assertIsNone(camera.read())

    @patch("src.camera.cv2.VideoCapture")
    def test_startup_without_a_camera_can_retry(self, video_capture):
        missing, replacement = MagicMock(), MagicMock()
        missing.open.return_value = False
        replacement.open.return_value = True
        replacement.read.return_value = (True, np.zeros((480, 640, 3), dtype=np.uint8))
        video_capture.side_effect = [missing, replacement]

        camera = DesktopCamera()
        self.addCleanup(camera.close)
        self.assertFalse(camera.select(0))
        self.assertIsNone(camera.read())
        self.assertTrue(camera.select(1))
        missing.release.assert_called_once()
        self.assertEqual(camera.index, 1)


class CalibrationTests(unittest.TestCase):
    @patch("src.mouse_controller.pyautogui.moveTo")
    @patch("src.mouse_controller.pyautogui.position", return_value=(500, 500))
    @patch("src.mouse_controller.pyautogui.size", return_value=(1005, 1005))
    def test_reach_and_sensitivity_change_cursor_mapping(self, _size, _position, move_to):
        mouse = MouseController(DesktopSettings(reach=0.5, sensitivity=0.5))
        mouse.move(0.75, 0.25)
        move_to.assert_called_once_with(751, 251)

    def test_click_hold_changes_only_the_click_delay(self):
        hold = GestureHold()
        self.assertIsNone(hold.update("Peace sign", 0.0, click_hold=0.50))
        self.assertIsNone(hold.update("Peace sign", 0.25, click_hold=0.50))
        self.assertEqual(hold.update("Peace sign", 0.51, click_hold=0.50), "Peace sign")
        hold.reset()
        self.assertIsNone(hold.update("Fist", 0.0, click_hold=0.50))
        self.assertEqual(hold.update("Fist", 0.23, click_hold=0.50), "Fist")
