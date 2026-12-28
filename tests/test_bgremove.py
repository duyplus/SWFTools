"""Tests for swftools.core.bgremove (pure-Python multi-color bg removal + auto-crop)."""

from __future__ import annotations

import unittest

from swftools.core.bgremove import (
    BgRemoveConfig,
    compute_content_bbox,
    compute_target_size,
    crop_transparent_frames,
    detect_background_color,
    detect_background_colors,
    format_hex_color,
    parse_hex_color,
    process_frames,
    remove_background_frame,
    resize_rgba_hq,
    sample_region_color,
)


def _rgba_grid(w: int, h: int, pixels: list[tuple[int, int, int, int]]) -> bytes:
    buf = bytearray(w * h * 4)
    for i, (r, g, b, a) in enumerate(pixels):
        o = i * 4
        buf[o : o + 4] = bytes((r, g, b, a))
    return bytes(buf)


class TestBgRemove(unittest.TestCase):
    def test_defaults_and_parse_format_hex_color(self) -> None:
        cfg = BgRemoveConfig()
        self.assertFalse(cfg.despeckle)
        self.assertEqual(parse_hex_color("#444444"), (68, 68, 68))
        self.assertEqual(parse_hex_color("666666"), (102, 102, 102))
        self.assertEqual(format_hex_color((68, 68, 68)), "#444444")
        with self.assertRaises(ValueError):
            parse_hex_color("xyz")

    def test_detect_background_color(self) -> None:
        bg = (68, 68, 68, 255)
        fg = (255, 0, 0, 255)
        rgba = _rgba_grid(3, 3, [bg, bg, bg, bg, fg, bg, bg, bg, bg])
        self.assertEqual(detect_background_color(3, 3, rgba), (68, 68, 68))

    def test_multi_color_edge_and_global_modes(self) -> None:
        # 5x5: border is #444444, center (2,2) is enclosed #666666, ring is red
        bg1 = (68, 68, 68, 255)
        bg2 = (102, 102, 102, 255)
        fg = (240, 20, 20, 255)
        pixels = []
        for y in range(5):
            for x in range(5):
                if x in (0, 4) or y in (0, 4):
                    pixels.append(bg1)
                elif x == 2 and y == 2:
                    pixels.append(bg2)
                else:
                    pixels.append(fg)
        rgba = _rgba_grid(5, 5, pixels)

        edge_out = remove_background_frame(
            5,
            5,
            rgba,
            BgRemoveConfig(enabled=True, mode="edge", colors=((68, 68, 68), (102, 102, 102)), tolerance=10, softness=0, despeckle=False),
        )
        self.assertEqual(edge_out[3], 0)
        self.assertEqual(edge_out[(2 * 5 + 2) * 4 + 3], 255)  # enclosed #666666 preserved in edge mode

        global_out = remove_background_frame(
            5,
            5,
            rgba,
            BgRemoveConfig(enabled=True, mode="global", colors=((68, 68, 68), (102, 102, 102)), tolerance=10, softness=0, despeckle=False),
        )
        self.assertEqual(global_out[3], 0)
        self.assertEqual(global_out[(2 * 5 + 2) * 4 + 3], 0)  # enclosed #666666 cleared in global mode

    def test_softness_creates_partial_alpha(self) -> None:
        rgba = _rgba_grid(3, 1, [(68, 68, 68, 255), (88, 68, 68, 255), (255, 0, 0, 255)])
        out = remove_background_frame(
            3,
            1,
            rgba,
            BgRemoveConfig(enabled=True, mode="edge", colors=((68, 68, 68),), tolerance=10, softness=20),
        )
        self.assertEqual(out[3], 0)
        self.assertTrue(0 < out[4 + 3] < 255)
        self.assertEqual(out[8 + 3], 255)

    def test_process_frames_dedup_crop_and_cancel(self) -> None:
        bg = (68, 68, 68, 255)
        fg = (255, 100, 0, 255)
        rgba = _rgba_grid(4, 4, [
            bg, bg, bg, bg,
            bg, fg, fg, bg,
            bg, fg, fg, bg,
            bg, bg, bg, bg,
        ])
        seen: list[tuple[int, int]] = []
        nw, nh, out = process_frames(
            4,
            4,
            [(rgba, 0.08), (rgba, 0.08)],
            BgRemoveConfig(enabled=True, mode="edge", tolerance=10, softness=0, despeckle=False, auto_crop=True),
            frame_cb=lambda d, t: seen.append((d, t)),
        )
        self.assertEqual((nw, nh), (2, 2))
        self.assertEqual(seen, [(1, 1)])
        self.assertEqual(out[0][0], bytes(fg) * 4)

        with self.assertRaises(InterruptedError):
            process_frames(
                4,
                4,
                [(rgba, 0.08)],
                BgRemoveConfig(enabled=True),
                cancel_check=lambda: True,
            )

    def test_compute_content_bbox_and_crop(self) -> None:
        t = (0, 0, 0, 0)
        o = (255, 0, 0, 255)
        f1 = _rgba_grid(4, 4, [t] * 5 + [o] + [t] * 10)  # (1,1)
        f2 = _rgba_grid(4, 4, [t] * 10 + [o] + [t] * 5)  # (2,2)
        self.assertEqual(compute_content_bbox(4, 4, [(f1, 0.1), (f2, 0.1)]), (1, 1, 2, 2))
        nw, nh, cropped = crop_transparent_frames(4, 4, [(f1, 0.1), (f2, 0.1)])
        self.assertEqual((nw, nh), (2, 2))
        self.assertEqual(cropped[0][0][3], 255)

    def test_detect_multi_colors_and_sample_median(self) -> None:
        c1 = (20, 120, 220, 255)
        c2 = (40, 190, 80, 255)
        # 6x6 checkerboard border of c1 and c2, center 2x2 red
        pixels = []
        for y in range(6):
            for x in range(6):
                if 2 <= x <= 3 and 2 <= y <= 3:
                    pixels.append((255, 0, 0, 255))
                else:
                    pixels.append(c1 if (x + y) % 2 == 0 else c2)
        rgba = _rgba_grid(6, 6, pixels)
        detected = detect_background_colors(6, 6, rgba)
        self.assertEqual(len(detected), 2)
        self.assertEqual(set(detected), {(20, 120, 220), (40, 190, 80)})

        # Border with 19 pixels of #444444 and 1 pixel (5% < 8%) of #443333 noise -> only #444444
        n_pixels = [(68, 68, 68, 255)] * 36
        n_pixels[0] = (68, 51, 51, 255)
        self.assertEqual(detect_background_colors(6, 6, _rgba_grid(6, 6, n_pixels)), ((68, 68, 68),))

        # 3x3 region with 8 pixels of (10,20,30) and 1 outlier (250,250,250) -> median is (10,20,30)
        p3 = [(10, 20, 30, 255)] * 8 + [(250, 250, 250, 255)]
        self.assertEqual(sample_region_color(3, 3, _rgba_grid(3, 3, p3), 1, 1, radius=1), (10, 20, 30))

    def test_despeckle_and_hq_resize(self) -> None:
        bg = (0, 180, 0, 255)
        fg = (255, 50, 50, 255)
        # 7x7: 3x3 fg block at (2..4, 2..4) plus 1 isolated interior fg dust speck at (0,0)? -> use (1,1)
        # Wait: (1,1) touches (2,2) diagonally so place 3x3 block at (3..5, 3..5) and dust speck at (1,1)
        pixels = []
        for y in range(7):
            for x in range(7):
                if (3 <= x <= 5 and 3 <= y <= 5) or (x == 1 and y == 1):
                    pixels.append(fg)
                else:
                    pixels.append(bg)
        rgba = _rgba_grid(7, 7, pixels)
        out = remove_background_frame(
            7,
            7,
            rgba,
            BgRemoveConfig(enabled=True, mode="edge", colors=((0, 180, 0),), tolerance=10, softness=0, despeckle=True),
        )
        # Isolated speck at (1,1) removed, full 3x3 block preserved
        self.assertEqual(out[(1 * 7 + 1) * 4 + 3], 0)
        self.assertEqual(out[(3 * 7 + 3) * 4 + 3], 255)
        self.assertEqual(out[(4 * 7 + 4) * 4 + 3], 255)

        # Resize preserves aspect ratio & clean premultiplied alpha
        self.assertEqual(compute_target_size(200, 100, 50, None), (50, 25))
        resized = resize_rgba_hq(out, 7, 7, 14, 14)
        self.assertEqual(len(resized), 14 * 14 * 4)


if __name__ == "__main__":
    unittest.main()
