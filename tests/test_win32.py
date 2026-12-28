"""Tests for swftools.ui.win32."""

from __future__ import annotations

import os
import tkinter as tk
import unittest

from swftools.ui.win32 import (
    WindowsFileDropTarget,
    apply_dark_titlebar,
    enable_dpi_awareness,
    get_toplevel_hwnd,
)


@unittest.skipUnless(os.name == "nt", "Win32 tests require Windows")
class TestWin32Helpers(unittest.TestCase):
    def test_hwnd_dark_titlebar_and_drop_target_lifecycle(self) -> None:
        enable_dpi_awareness()
        root = tk.Tk()
        root.withdraw()
        try:
            hwnd = get_toplevel_hwnd(root)
            self.assertNotEqual(hwnd, 0)
            self.assertTrue(apply_dark_titlebar(root, True))

            dropped: list = []
            target = WindowsFileDropTarget(root, dropped.extend)
            self.assertTrue(target.attach())
            target.detach()
            target.detach()  # idempotent
        finally:
            root.destroy()


if __name__ == "__main__":
    unittest.main()
