"""End-to-end tests for CLI mode in main.py and GUI app workflow."""

from __future__ import annotations

import tempfile
import time
import tkinter as tk
import unittest
from pathlib import Path

import main as cli_main
from interface.app import Gif2SwfApp, _resolve_icon_path
from interface.icons import ICON_NAMES, load_svg_icon
from interface.widgets import (
    FpsStepper,
    RoundedButton,
    RoundedEntry,
    SegmentedControl,
    SmoothProgressBar,
    SmoothScrollbar,
    SmoothSlider,
    ToggleSwitch,
)
from tests.helpers import write_gif


class TestCliAndGuiApp(unittest.TestCase):
    def test_resolve_icon_path_finds_icon(self) -> None:
        icon = _resolve_icon_path()
        self.assertIsNotNone(icon)
        assert icon is not None
        self.assertTrue(icon.is_file())
        self.assertEqual(icon.name, "icon.ico")
        self.assertEqual(icon.resolve(), Path(__file__).resolve().parents[1] / "icon.ico")
    def test_cli_single_file_and_recursive_dir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            g1 = write_gif(root / "one.gif", 2, 2, [(255, 0, 0), (0, 0, 0)], [{"indices": b"\x00\x00\x00\x00"}])
            g2 = write_gif(root / "sub" / "two.gif", 2, 2, [(0, 255, 0), (0, 0, 0)], [{"indices": b"\x00\x00\x00\x00"}])

            out1 = root / "custom.swf"
            rc1 = cli_main.main([str(g1), str(out1)])
            self.assertEqual(rc1, 0)
            self.assertTrue(out1.read_bytes().startswith(b"CWS\x0a"))

            rc2 = cli_main.main([str(root), "-r", "--fps", "30", "--fixed-fps", "--remove-bg", "--bg-mode", "global", "--bg-color", "444444", "--despeckle", "--auto-crop", "--resize", "8x8"])
            self.assertEqual(rc2, 0)
            self.assertTrue((root / "one.swf").read_bytes().startswith(b"CWS\x0a"))
            self.assertTrue((root / "sub" / "two.swf").read_bytes().startswith(b"CWS\x0a"))
            rc3 = cli_main.main([str(g1), str(root / "nodespeckle.swf"), "--remove-bg", "--no-despeckle"])
            self.assertEqual(rc3, 0)
            self.assertTrue((root / "nodespeckle.swf").read_bytes().startswith(b"CWS\x0a"))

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

                # Wait briefly for preview to load and verify instant compare toggle with cached PhotoImage
                deadline_p = time.monotonic() + 3.0
                while not app._preview_orig_photos and time.monotonic() < deadline_p:
                    tk_root.update()
                    time.sleep(0.02)
                self.assertTrue(app._preview_orig_photos)
                self.assertTrue(app._preview_proc_photos)
                app._toggle_compare_orig()
                self.assertTrue(app._compare_orig)
                self.assertIs(app._preview_photos, app._preview_orig_photos)
                app._toggle_compare_orig()
                self.assertFalse(app._compare_orig)
                self.assertIs(app._preview_photos, app._preview_proc_photos)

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

            s_var = tk.IntVar(value=35)
            sl = SmoothSlider(root, s_var, from_=0, to=120)
            sl.pack()
            sl.configure(state="disabled")
            sl.configure(state="normal")

            seg_var = tk.StringVar(value="edge")
            seg = SegmentedControl(root, seg_var, [("edge", "Từ viền"), ("global", "Toàn ảnh")])
            seg.pack()
            seg._select("global")
            self.assertEqual(seg_var.get(), "global")
            root.update()
        finally:
            root.destroy()


if __name__ == "__main__":
    unittest.main()
