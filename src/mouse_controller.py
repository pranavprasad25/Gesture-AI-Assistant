"""Translate a tracked hand into native mouse movement and scrolling."""

from math import hypot

import pyautogui


class MouseController:
    def __init__(self) -> None:
        pyautogui.PAUSE = 0
        self._width, self._height = pyautogui.size()
        self._cursor = None
        self._sent = None
        self._scroll_anchor = None

    def reset_pointer(self) -> None:
        self._cursor = None
        self._sent = None

    def reset_scroll(self) -> None:
        self._scroll_anchor = None

    def move(self, x: float, y: float) -> None:
        def screen_position(value: float, size: int) -> float:
            # Leave the screen corners available for PyAutoGUI's manual fail-safe.
            return 2 + max(0, min(1, (value - 0.14) / 0.72)) * (size - 5)

        target_x = screen_position(x, self._width)
        target_y = screen_position(y, self._height)
        if self._cursor is None:
            self._cursor = pyautogui.position()
        previous_x, previous_y = self._cursor
        x = previous_x + 0.45 * (target_x - previous_x)
        y = previous_y + 0.45 * (target_y - previous_y)
        self._cursor = x, y

        if self._sent is None or hypot(x - self._sent[0], y - self._sent[1]) >= 2:
            position = round(x), round(y)
            pyautogui.moveTo(*position)
            self._sent = position

    def click(self) -> None:
        pyautogui.click()

    def scroll(self, y: float) -> str | None:
        if self._scroll_anchor is None:
            self._scroll_anchor = y
            return None
        delta = self._scroll_anchor - y
        steps = max(-4, min(4, int(delta / 0.045)))
        if not steps:
            return None
        pyautogui.scroll(steps)
        self._scroll_anchor = y
        return "Scrolled up" if steps > 0 else "Scrolled down"
