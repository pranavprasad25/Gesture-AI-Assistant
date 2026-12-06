import ctypes
import unittest
from queue import Queue
from unittest.mock import Mock, patch

from src import pause_hotkey


class GlobalPauseHotkeyTests(unittest.TestCase):
    @patch("src.pause_hotkey.sys.platform", "win32")
    @patch("src.pause_hotkey._load_user32")
    def test_listens_for_pause_and_releases_shortcut_on_exit(self, load_user32):
        messages = Queue()
        user32 = load_user32.return_value
        user32.RegisterHotKey.return_value = True

        def get_message(pointer, *_args):
            message, identifier = messages.get(timeout=2)
            if message == pause_hotkey._WM_QUIT:
                return 0
            pointer._obj.message = message
            pointer._obj.wParam = identifier
            return 1

        def post_message(_thread, message, identifier, _lparam):
            messages.put((message, identifier))
            return True

        user32.GetMessageW.side_effect = get_message
        user32.PostThreadMessageW.side_effect = post_message

        with pause_hotkey.GlobalPauseHotkey() as hotkey:
            self.assertTrue(hotkey.available)
            self.assertFalse(hotkey.take_pause_request())
            messages.put((pause_hotkey._WM_HOTKEY, pause_hotkey._HOTKEY_ID))
            self.assertTrue(hotkey._pause_requested.wait(timeout=1))
            self.assertTrue(hotkey.take_pause_request())
            self.assertFalse(hotkey.take_pause_request())

        self.assertFalse(hotkey.available)
        user32.UnregisterHotKey.assert_called_once_with(None, pause_hotkey._HOTKEY_ID)
        user32.PostThreadMessageW.assert_called_once()

    @patch("src.pause_hotkey.sys.platform", "win32")
    @patch("src.pause_hotkey._load_user32")
    def test_unavailable_shortcut_still_allows_the_app_to_run(self, load_user32):
        user32 = load_user32.return_value
        user32.RegisterHotKey.return_value = False
        with patch.object(ctypes, "get_last_error", Mock(return_value=1409), create=True):
            with self.assertLogs("src.pause_hotkey", "WARNING"):
                with pause_hotkey.GlobalPauseHotkey() as hotkey:
                    self.assertFalse(hotkey.available)
                    self.assertFalse(hotkey.take_pause_request())

        user32.GetMessageW.assert_not_called()
        user32.UnregisterHotKey.assert_not_called()
