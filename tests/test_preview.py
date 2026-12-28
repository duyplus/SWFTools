"""Tests for swftools.ui.preview."""

from __future__ import annotations

import tkinter as tk
import unittest

from swftools.ui.preview import (
    build_preview_frames,
    composite_checkerboard,
    compute_preview_size,
    encode_png_rgb,
)


class TestPreviewEncoder(unittest.TestCase):
    def test_compute_preview_size_extremes(self) -> None:
        self.assertEqual(compute_preview_size(16, 16, 240, 190), (64, 64))
        self.assertEqual(compute_preview_size(128, 128, 240, 190), (128, 128))
        w_wide, h_wide = compute_preview_size(1000, 40, 240, 190)
        self.assertEqual(w_wide, 240)
        self.assertGreaterEqual(h_wide, 1)
        self.assertLessEqual(h_wide, 190)
        w_tall, h_tall = compute_preview_size(40, 1000, 240, 190)
        self.assertEqual(h_tall, 190)
        self.assertGreaterEqual(w_tall, 1)
        self.assertLessEqual(w_tall, 240)

    def test_composite_checkerboard_transparent_and_opaque(self) -> None:
        # 2x1: left pixel transparent, right pixel opaque red
        rgba = bytes([0, 0, 0, 0, 255, 10, 20, 255])
        rgb = composite_checkerboard(rgba, 2, 1, tile=1, c1=(10, 20, 30), c2=(40, 50, 60))
        self.assertEqual(rgb[:3], bytes([10, 20, 30]))
        self.assertEqual(rgb[3:6], bytes([255, 10, 20]))

    def test_encode_png_loads_in_tk9_photoimage(self) -> None:
        rgb = bytes([255, 0, 0, 0, 255, 0, 0, 0, 255, 255, 255, 0])
        png = encode_png_rgb(rgb, 2, 2)
        self.assertTrue(png.startswith(b"\x89PNG\r\n\x1a\n"))

        root = tk.Tk()
        root.withdraw()
        try:
            img = tk.PhotoImage(master=root, data=png, format="png")
            self.assertEqual(img.width(), 2)
            self.assertEqual(img.height(), 2)
        finally:
            root.destroy()

    def test_build_preview_frames_clamps_delay_and_deduplicates(self) -> None:
        f1 = bytes([255, 0, 0, 255] * 4)
        out = build_preview_frames(2, 2, [(f1, 0.0), (f1, 0.05)], max_w=240, max_h=190)
        self.assertEqual(len(out), 2)
        self.assertEqual(out[0][1], 20)
        self.assertEqual(out[1][1], 50)
        self.assertIs(out[0][0], out[1][0])


if __name__ == "__main__":
    unittest.main()
