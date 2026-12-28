"""End-to-end tests for CLI mode in main.py and GUI app workflow."""

from __future__ import annotations

import tempfile
import time
import tkinter as tk
import unittest
from pathlib import Path

import main as cli_main
from swftools.ui.app import Gif2SwfApp, _resolve_icon_path
from swftools.ui.icons import ICON_NAMES, load_svg_icon
from swftools.ui.widgets import (
    FpsStepper,
    RoundedButton,
    RoundedEntry,
    SmoothProgressBar,
    SmoothScrollbar,
    ToggleSwitch,
)
from tests.helpers import write_gif


class TestCliAndGuiApp(unittest.TestCase):
    def test_resolve_icon_path_finds_favicon(self) -> None:
        icon = _resolve_icon_path()
        self.assertIsNotNone(icon)
        assert icon is not None
        self.assertTrue(icon.is_file())
        self.assertEqual(icon.name, "favicon.ico")
    def test_cli_single_file_and_recursive_icon(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            g1 = write_gif(root / "one.gif", 2, 2, [(255, 0, 0), (0, 0, 0)], [{"indices": b"\x00\x00\x00\x00"}])
            g2 = write_gif(root / "sub" / "two.gif", 2, 2, [(0, 255, 0), (0, 0, 0)], [{"indices": b"\x00\x00\x00\x00"}])

            out1 = root / "custom.swf"
            rc1 = cli_main.main([str(g1), str(out1)])
            self.assertEqual(rc1, 0)
            self.assertTrue(out1.read_bytes().startswith(b"CWS\x0a"))

            rc2 = cli_main.main([str(root), "--icon", "-r", "--fps", "30", "--fixed-fps"])
            self.assertEqual(rc2, 0)
            self.assertTrue((root / "icon.swf").read_bytes().startswith(b"CWS\x0a"))
            self.assertTrue((root / "sub" / "icon.swf").read_bytes().startswith(b"CWS\x0a"))

    def test_gui_headless_queue_and_conversion(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root_dir = Path(tmp)
            g1 = write_gif(
                root_dir / "hero_title.gif",
                4,
                4,
                [(255, 255, 0), (0, 0, 0)],
                [{"indices": b"\x00" * 16}, {"indices": b"\x01" * 16}],
            )
            bad = root_dir / "notes.txt"
            bad.write_text("ignore", encoding="utf-8")

            tk_root = tk.Tk()
            tk_root.withdraw()
            app = Gif2SwfApp(tk_root)
            try:
                added, skipped = app.add_paths([g1, bad])
                self.assertEqual((added, skipped), (1, 1))
                self.assertEqual(len(app.tree.get_children()), 1)

                started = app.start_conversion()
                self.assertTrue(started)

                deadline = time.monotonic() + 5.0
                while app._converting and time.monotonic() < deadline:
                    tk_root.update()
                    time.sleep(0.02)

                self.assertFalse(app._converting)
                expected_swf = root_dir / "hero_title.swf"
                self.assertTrue(expected_swf.exists())
                self.assertTrue(expected_swf.read_bytes().startswith(b"CWS\x0a"))
                self.assertEqual(app.tree.set("0", "status"), "OK")
            finally:
                app.shutdown()

    def test_svg_icons_load_in_tk9(self) -> None:
        root = tk.Tk()
        root.withdraw()
        try:
            for name in ICON_NAMES:
                img = load_svg_icon(root, name, 16, "#38BDF8")
                self.assertEqual((img.width(), img.height()), (16, 16))
        finally:
            root.destroy()

    def test_custom_widgets_lifecycle_and_controls(self) -> None:
        root = tk.Tk()
        root.withdraw()
        try:
            clicked = []
            btn = RoundedButton(root, "Run", lambda: clicked.append(True), variant="primary", icon="bolt")
            btn.pack()
            btn.set_enabled(False)
            self.assertEqual(btn["state"], "disabled")
            btn.configure(state="normal", text="Go")
            self.assertEqual(btn["text"], "Go")

            bvar = tk.BooleanVar(value=False)
            sw = ToggleSwitch(root, "Toggle", bvar)
            sw.pack()
            sw._on_click()
            self.assertTrue(bvar.get())

            pb = SmoothProgressBar(root)
            pb.pack()
            pb.set_progress(2, 4)
            self.assertEqual(pb["value"], 2.0)
            self.assertEqual(pb["maximum"], 4.0)

            svar = tk.StringVar(value="")
            entry = RoundedEntry(root, svar, placeholder="Placeholder")
            entry.pack()
            self.assertEqual(svar.get(), "")

            fps_var = tk.StringVar(value="24")
            stepper = FpsStepper(root, fps_var)
            stepper.pack()
            stepper._step(1)
            self.assertEqual(fps_var.get(), "25")
            stepper._step(-2)
            self.assertEqual(fps_var.get(), "23")

            sb = SmoothScrollbar(root, command=lambda *_: None)
            sb.configure(height=200)
            sb.pack(fill="y", expand=True)
            root.update()
            sb.set(0.0, 1.0)
            self.assertEqual(len(sb.find_all()), 0)
            sb.set(0.0, 0.4)
            self.assertGreater(len(sb.find_all()), 0)
            root.update()
        finally:
            root.destroy()


if __name__ == "__main__":
    unittest.main()
