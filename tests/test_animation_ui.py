"""Integration checks for tabs, worker handoff, export, and shutdown."""

from __future__ import annotations

import tempfile
import time
import tkinter as tk
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from interface.app import Gif2SwfApp
from tests.test_animation import make_title


class TestAnimationTab(unittest.TestCase):
    def setUp(self) -> None:
        self.root = tk.Tk()
        self.root.withdraw()
        self.app = Gif2SwfApp(self.root)
        self.tab = self.app.animation_tab

    def tearDown(self) -> None:
        self.app.shutdown()

    def wait_worker(self) -> None:
        deadline = time.monotonic() + 8
        while self.tab._busy and time.monotonic() < deadline:
            self.root.update()
            time.sleep(0.01)
        self.assertFalse(self.tab._busy, "Animation worker did not finish")

    def test_drop_generate_preview_and_export_on_second_tab(self) -> None:
        self.assertEqual(len(self.app.notebook.tabs()), 2)
        self.assertEqual(self.app.notebook.select(), str(self.tab))
        self.root.update()
        self.assertTrue(self.tab._active)
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "danh hiệu.png"
            make_title().save(source)
            original = source.read_bytes()
            self.app._on_files_dropped([source])
            self.wait_worker()
            self.assertEqual(len(self.tab.frames), 24)
            self.assertEqual(len(self.tab._photos), 24)
            self.assertEqual(self.tab.btn_export_swf["state"], "normal")
            self.assertEqual(self.app._items, [])
            self.tab.toggle_pause()
            self.assertTrue(self.tab._paused)
            self.assertIsNone(self.tab._play_id)
            for suffix in (".gif", ".swf"):
                destination = Path(tmp) / f"output{suffix}"
                self.assertTrue(self.tab.start_export(destination))
                self.wait_worker()
                self.assertTrue(destination.is_file())
            with Image.open(Path(tmp) / "output.gif") as animation:
                self.assertGreater(animation.n_frames, 1)
                self.assertLessEqual(animation.n_frames, 24)
                self.assertEqual(animation.convert("RGBA").getpixel((0, 0))[3], 0)
            with patch("interface.animation.messagebox.showerror") as error:
                self.assertFalse(self.tab.start_export(source))
                error.assert_called_once()
            self.assertEqual(source.read_bytes(), original)
            self.tab.glow_var.set(False)
            self.assertFalse(self.tab.frames)
            self.assertEqual(self.tab.btn_export_swf["state"], "disabled")

    def test_invalid_image_reenables_controls_and_can_retry(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "opaque.png"
            Image.new("RGB", (20, 20), (30, 50, 70)).save(path)
            with patch("interface.animation.messagebox.showerror") as error:
                self.tab.set_source(path)
                self.wait_worker()
                error.assert_called_once()
            self.assertFalse(self.tab.frames)
            self.assertEqual(self.tab.btn_pick["state"], "normal")
            make_title().save(path)
            self.assertTrue(self.tab.start_generation())
            self.wait_worker()
            self.assertEqual(len(self.tab.frames), 24)
            self.app.notebook.select(self.app.gif_tab)
            self.root.update()
            self.assertFalse(self.tab._active)
            self.assertIsNone(self.tab._play_id)

    def test_shutdown_cancels_worker_poll_and_playback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "source.png"
            make_title().save(path)
            self.tab.set_source(path)
            self.tab.shutdown()
            self.assertTrue(self.tab._cancel.is_set())
            self.assertIsNone(self.tab._poll_id)
            self.assertIsNone(self.tab._play_id)

    def test_new_effects_work_alone_and_in_combination(self) -> None:
        self.tab.glow_var.set(False)
        self.tab.shimmer_var.set(False)
        self.tab.particles_var.set(False)
        self.tab.effect_notebook.select(5)
        self.tab.extra_effect_vars["fan"].set(True)
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "source.png"
            make_title().save(source)
            self.assertTrue(self.tab.set_source(source))
            self.assertTrue(all(not toggle._enabled for toggle in self.tab._options))
            self.wait_worker()
            single_effect = (self.tab.width, self.tab.height, self.tab.frames)
            self.assertEqual(len(self.tab.frames), 24)
            for page in (0, 1, 2, 3, 4, 5):
                self.tab.effect_notebook.select(page)
                self.root.update()
                self.assertEqual(single_effect, (self.tab.width, self.tab.height, self.tab.frames))
            self.tab.glow_var.set(True)
            for variable in self.tab.extra_effect_vars.values():
                variable.set(True)
            self.assertFalse(self.tab.frames)
            self.assertEqual(self.tab.btn_export_gif["state"], "disabled")
            self.assertTrue(self.tab.start_generation())
            self.wait_worker()
            self.assertNotEqual(single_effect, (self.tab.width, self.tab.height, self.tab.frames))
            self.assertTrue(all(toggle._enabled for toggle in self.tab._options))
            self.assertTrue(all(rgba[3] == 0 for rgba, _ in self.tab.frames))
            destination = Path(tmp) / "all-effects.gif"
            self.assertTrue(self.tab.start_export(destination))
            self.wait_worker()
            with Image.open(destination) as animation:
                self.assertEqual(animation.n_frames, 24)

    def test_all_effect_controls_fit_minimum_window_size(self) -> None:
        self.root.geometry("1000x700+0+0")
        self.app.notebook.select(self.tab)
        self.tab.source_var.set("danh_hieu_" * 15 + ".png")
        self.root.deiconify()
        self.root.update()
        self.assertEqual(len(self.tab._options) - 1, 60)
        self.assertEqual([self.tab.effect_notebook.tab(page, "text")
                          for page in self.tab.effect_notebook.tabs()],
                         ["Tab 1", "Tab 2", "Tab 3", "Tab 4", "Tab 5", "Tab 6"])
        self.assertGreaterEqual(self.tab.effect_notebook.winfo_width(),
                                self.tab.effect_notebook.winfo_reqwidth())
        self.tab.extra_effect_vars["rainbow"].set(True)
        self.tab.extra_effect_vars["plasma"].set(True)
        self.tab.extra_effect_vars["runes"].set(True)
        self.tab.extra_effect_vars["constellation"].set(True)
        self.tab.extra_effect_vars["fan"].set(True)
        for index, page in enumerate(self.tab.effect_notebook.tabs()):
            self.tab.effect_notebook.select(page)
            self.root.update()
            visible_effects = self.tab._options[index * 10:(index + 1) * 10]
            for widget in (*visible_effects, *self.tab._motion_options, self.tab._options[-1],
                           self.tab.btn_generate, self.tab.btn_cancel,
                           self.tab.btn_export_gif, self.tab.btn_export_swf):
                with self.subTest(page=index, widget=str(widget)):
                    self.assertTrue(widget.winfo_ismapped())
                    self.assertGreaterEqual(widget.winfo_height(), widget.winfo_reqheight())
                    x = widget.winfo_rootx() - self.root.winfo_rootx()
                    y = widget.winfo_rooty() - self.root.winfo_rooty()
                    self.assertGreaterEqual(x, 0)
                    self.assertGreaterEqual(y, 0)
                    self.assertLessEqual(x + widget.winfo_reqwidth(), self.root.winfo_width())
                    self.assertLessEqual(y + widget.winfo_reqheight(), self.root.winfo_height())
        self.assertTrue(self.tab.extra_effect_vars["rainbow"].get())
        self.assertTrue(self.tab.extra_effect_vars["plasma"].get())
        self.assertTrue(self.tab.extra_effect_vars["runes"].get())
        self.assertTrue(self.tab.extra_effect_vars["constellation"].get())
        self.assertTrue(self.tab.extra_effect_vars["fan"].get())
        self.assertTrue(self.tab.glow_var.get())

    def test_cancel_discards_result_waiting_in_worker_queue(self) -> None:
        self.tab._busy = True
        self.tab._queue.put(("generated", 1, 1, [(b"bad", 1)], []))
        self.tab.cancel()
        self.tab._poll_worker()
        self.assertFalse(self.tab._busy)
        self.assertFalse(self.tab.frames)
        self.assertEqual(self.tab.status_var.get(), "Đã hủy.")

    def test_effect_hover_preview_renders_caches_and_hides(self) -> None:
        self.root.deiconify()
        self.root.update()
        toggle = self.tab._options[0]
        self.tab._on_effect_enter(toggle, "__glow__", "Hào quang")
        self.tab._show_hover_preview(toggle, "__glow__", "Hào quang")
        deadline = time.monotonic() + 5
        while not self.tab._hover_photos and time.monotonic() < deadline:
            self.root.update()
            time.sleep(0.01)
        self.assertEqual(len(self.tab._hover_photos), 12)
        self.assertIsNotNone(self.tab._hover_win)
        self.assertTrue(self.tab._hover_win.winfo_ismapped())
        self.assertEqual(self.tab._hover_title_var.get(), "Hào quang")
        self.assertTrue(self.tab._hover_cache)

        # Hide & reopen from cache immediately
        self.tab._hide_hover_preview()
        self.assertFalse(self.tab._hover_win.winfo_ismapped())
        self.assertEqual(self.tab._hover_photos, [])
        self.tab._hover_target = (toggle, "__glow__", "Hào quang")
        self.tab._show_hover_preview(toggle, "__glow__", "Hào quang")
        self.assertEqual(len(self.tab._hover_photos), 12)
        self.assertTrue(self.tab._hover_win.winfo_ismapped())
        # Switching directly to another uncached effect must still resolve automatically
        toggle2 = self.tab._options[1]
        self.tab._hover_target = (toggle2, "__shimmer__", "Ánh sáng quét")
        self.tab._show_hover_preview(toggle2, "__shimmer__", "Ánh sáng quét")
        self.assertTrue(self.tab._hover_loading)
        deadline = time.monotonic() + 5
        while self.tab._hover_loading and time.monotonic() < deadline:
            self.root.update()
            time.sleep(0.01)
        self.assertFalse(self.tab._hover_loading)
        self.assertEqual(len(self.tab._hover_photos), 12)
        self.assertEqual(self.tab._hover_title_var.get(), "Ánh sáng quét")
        self.tab._hide_hover_preview()
        self.assertIsNone(self.tab._hover_play_id)
