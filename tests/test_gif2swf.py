"""Tests for swftools.core.gif2swf."""

from __future__ import annotations

import struct
import tempfile
import unittest
from pathlib import Path

from swftools.core.gif2swf import (
    build_swf,
    collect_gif_paths,
    convert_file,
    decode_gif,
    find_duplicate_outputs,
    plan_batch_outputs,
)
from tests.helpers import make_gif, parse_swf_tags, write_gif


class TestGif2SwfCore(unittest.TestCase):
    def test_static_gif_to_cws_swf_tags(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            gif_path = write_gif(
                Path(tmp) / "static.gif",
                2,
                2,
                [(255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 255)],
                [{"indices": bytes([0, 1, 2, 3])}],
            )
            swf_path = Path(tmp) / "static.swf"
            w, h, n = convert_file(gif_path, swf_path, fps=24)
            self.assertEqual((w, h, n), (2, 2, 1))

            parsed = parse_swf_tags(swf_path.read_bytes())
            self.assertEqual(parsed["version"], 10)
            self.assertEqual(parsed["fps"], 24)
            self.assertEqual(parsed["frame_count"], 2)  # default delay 0.1s * 24fps = round(2.4) = 2
            tag_types = [t for t, _ in parsed["tags"]]
            self.assertEqual(tag_types[0], 69)  # FileAttributes
            self.assertEqual(struct.unpack("<I", parsed["tags"][0][1])[0], 0x00000008)
            self.assertNotIn(9, tag_types)   # No SetBackgroundColor (keep transparent stage)
            self.assertIn(36, tag_types)  # DefineBitsLossless2
            self.assertIn(32, tag_types)  # DefineShape3
            self.assertIn(26, tag_types)  # PlaceObject2
            self.assertEqual(tag_types.count(1), 2)  # ShowFrame
            self.assertEqual(tag_types[-1], 0)  # End

            # Verify uniform frame timing (11 * 0.08s @ 24fps = 22 frames, no stutter)
            # and PlaceObject2 0x02/0x03 without RemoveObject2 (tag 28), plus non-negative stage_rect
            frames_11 = [(bytes([i * 20, 0, 0, 255]) * 4, 0.08) for i in range(11)]
            anim_swf = build_swf(2, 2, frames_11, fps=24, smooth=False)
            anim_parsed = parse_swf_tags(anim_swf)
            self.assertEqual(anim_parsed["frame_count"], 22)
            anim_tags = [t for t, _ in anim_parsed["tags"]]
            self.assertNotIn(9, anim_tags)
            self.assertNotIn(28, anim_tags)
            place_payloads = [p for t, p in anim_parsed["tags"] if t == 26]
            self.assertEqual(place_payloads[0][0], 0x02)  # HasCharacter
            self.assertEqual(place_payloads[1][0], 0x03)  # HasCharacter | Move
            # Verify SWF header FrameSize starts at (0, 0)
            import zlib
            body = zlib.decompress(anim_swf[8:])
            nbits = body[0] >> 3
            bits = "".join(f"{b:08b}" for b in body[: (5 + 4 * nbits + 7) // 8])
            def _sb(s: str) -> int:
                v = int(s, 2)
                return v - (1 << len(s)) if s[0] == "1" else v
            rect = [_sb(bits[5 + i * nbits : 5 + (i + 1) * nbits]) for i in range(4)]
            self.assertEqual(rect[0], 0)
            self.assertEqual(rect[2], 0)
            self.assertEqual(rect[1], 40)
            self.assertEqual(rect[3], 40)

    def test_animated_transparency_disposal_and_dedup(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            palette = [(255, 0, 0), (0, 255, 0), (0, 0, 255), (0, 0, 0)]
            gif_path = write_gif(
                Path(tmp) / "anim.gif",
                2,
                2,
                palette,
                [
                    {"indices": bytes([0, 0, 0, 0]), "disposal": 2, "delay_cs": 5},
                    {"indices": bytes([1, 3, 1, 3]), "disposal": 3, "trans_idx": 3, "delay_cs": 5},
                    {"indices": bytes([0, 0, 0, 0]), "disposal": 2, "delay_cs": 5},
                ],
            )
            w, h, frames = decode_gif(gif_path)
            self.assertEqual((w, h), (2, 2))
            self.assertEqual(len(frames), 3)
            # Frame 1: solid red
            self.assertEqual(frames[0][0][:4], bytes([255, 0, 0, 255]))
            # Frame 2: disposal 2 cleared canvas before frame 2; trans_idx=3 stays transparent
            self.assertEqual(frames[1][0][:8], bytes([0, 255, 0, 255, 0, 0, 0, 0]))
            # Frame 3: identical to Frame 1 -> SWF should deduplicate DefineBitsLossless2 to 2
            swf_bytes = build_swf(w, h, frames, fps=20, fixed_fps=True)
            parsed = parse_swf_tags(swf_bytes)
            self.assertEqual(parsed["frame_count"], 3)
            lossless_count = sum(1 for t, _ in parsed["tags"] if t == 36)
            self.assertEqual(lossless_count, 2)

    def test_interlaced_gif_decodes_rows_in_order(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            # 1x9 interlaced GIF: pass0=y0,8; pass1=y4; pass2=y2,6; pass3=y1,3,5,7
            palette = [(i * 15, 0, 0) for i in range(16)]
            interlaced_stream = bytes([0, 8, 4, 2, 6, 1, 3, 5, 7])
            gif_path = write_gif(
                Path(tmp) / "interlaced.gif",
                1,
                9,
                palette,
                [{"indices": interlaced_stream, "interlaced": True}],
            )
            w, h, frames = decode_gif(gif_path)
            self.assertEqual((w, h), (1, 9))
            rgba = frames[0][0]
            reds = [rgba[y * 4] for y in range(9)]
            self.assertEqual(reds, [y * 15 for y in range(9)])

    def test_corrupt_and_truncated_gif_raise_value_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bad1 = Path(tmp) / "bad_sig.gif"
            bad1.write_bytes(b"NOTAGIF123456")
            with self.assertRaises(ValueError):
                decode_gif(bad1)

            valid = make_gif(2, 2, [(255, 0, 0), (0, 0, 0)], [{"indices": bytes([0, 0, 0, 0])}])
            bad2 = Path(tmp) / "truncated.gif"
            bad2.write_bytes(valid[:20])
            with self.assertRaises(ValueError):
                decode_gif(bad2)

    def test_build_swf_validation(self) -> None:
        with self.assertRaises(ValueError):
            build_swf(2, 2, [(b"\x00" * 16, 0.1)], fps=0)
        with self.assertRaises(ValueError):
            build_swf(2, 2, [(b"\x00" * 16, 0.1)], fps=61)
        with self.assertRaises(ValueError):
            build_swf(2, 2, [], fps=24)

    def test_collect_gif_paths_unicode_case_recursive_dedup(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            g1 = write_gif(root / "ảnh_đẹp.GIF", 1, 1, [(1, 2, 3), (0, 0, 0)], [{"indices": b"\x00"}])
            sub = root / "thư_mục_con"
            g2 = write_gif(sub / "nested.gif", 1, 1, [(1, 2, 3), (0, 0, 0)], [{"indices": b"\x00"}])
            txt = root / "readme.txt"
            txt.write_text("hello", encoding="utf-8")

            non_rec, skipped = collect_gif_paths([root, g1, txt], recursive=False)
            self.assertEqual([p.resolve() for p in non_rec], [g1.resolve()])
            self.assertEqual(skipped, 1)

            rec, skipped2 = collect_gif_paths([root], recursive=True)
            self.assertEqual({p.resolve() for p in rec}, {g1.resolve(), g2.resolve()})
            self.assertEqual(skipped2, 0)

    def test_plan_batch_outputs_and_duplicate_detection(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "src"
            a = root / "a.gif"
            b = root / "b.gif"
            c = root / "sub" / "a.gif"
            out = Path(tmp) / "out"

            # Colliding explicit destination pairs detected
            dups = find_duplicate_outputs([(a, out / "dup.swf"), (b, out / "dup.swf")])
            self.assertEqual(len(dups), 1)

            # With output_dir -> preserves subfolder and disambiguates duplicate stems
            out_norm = plan_batch_outputs([a, c], output_dir=out, root_dirs=[root])
            self.assertEqual(out_norm[0][1], out / "a.swf")
            self.assertEqual(out_norm[1][1], out / "sub" / "a.swf")

            # Without root_dirs, duplicate stems get numeric suffix _2
            out_dup = plan_batch_outputs([a, c], output_dir=out)
            self.assertEqual(find_duplicate_outputs(out_dup), {})
            self.assertEqual(out_dup[0][1], out / "a.swf")
            self.assertEqual(out_dup[1][1], out / "a_2.swf")


if __name__ == "__main__":
    unittest.main()
