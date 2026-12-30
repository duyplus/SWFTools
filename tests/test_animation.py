"""Checks for procedural motion, transparent output, and safe exports."""

from __future__ import annotations

import tempfile
import unittest
import zlib
from pathlib import Path

from PIL import Image, ImageDraw

from core.animation import EXTRA_EFFECTS, MOTION_EFFECTS, generate_animation, load_still_image, save_animation
from tests.helpers import parse_swf_tags


def make_title() -> Image.Image:
    image = Image.new("RGBA", (60, 30))
    ImageDraw.Draw(image).rectangle((12, 10, 47, 19), fill=(210, 70, 30, 255))
    image.putpixel((11, 10), (210, 70, 30, 120))
    return image


class TestAnimation(unittest.TestCase):
    def test_load_preserves_alpha_and_requires_explicit_background_removal(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "nguồn.png"
            source = make_title()
            source.save(path)
            self.assertEqual(load_still_image(path).tobytes(), source.tobytes())
            opaque = Image.new("RGB", (60, 30), (0, 0, 0))
            ImageDraw.Draw(opaque).rectangle((12, 10, 47, 19), fill=(210, 70, 30))
            opaque.save(path)
            original = path.read_bytes()
            with self.assertRaisesRegex(ValueError, "trong suốt"):
                load_still_image(path)
            cleaned = load_still_image(path, remove_bg=True)
            self.assertEqual(cleaned.getpixel((0, 0))[3], 0)
            self.assertEqual(cleaned.getpixel((25, 15)), (210, 70, 30, 255))
            self.assertEqual(path.read_bytes(), original)

    def test_rejects_empty_opaque_oversized_and_invalid_options(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "empty.png"
            Image.new("RGBA", (10, 10)).save(path)
            with self.assertRaises(ValueError):
                load_still_image(path)
            Image.new("RGB", (2001, 2000)).save(path)
            with self.assertRaisesRegex(ValueError, "quá lớn"):
                load_still_image(path)
        for image in (Image.new("RGBA", (10, 10)), Image.new("RGB", (10, 10))):
            with self.assertRaises(ValueError):
                generate_animation(image)
        for options in ({"fps": 0}, {"frame_count": 1}, {"color": (256, 0, 0)},
                        {"glow": False, "shimmer": False, "particles": False}):
            with self.assertRaises(ValueError):
                generate_animation(make_title(), **options)

    def test_motion_is_deterministic_and_preserves_source_shape(self) -> None:
        source = make_title()
        original = source.tobytes()
        result = generate_animation(source, shimmer=False)
        self.assertEqual(result, generate_animation(source, shimmer=False))
        width, height, frames = result
        self.assertEqual(len(frames), 24)
        self.assertAlmostEqual(sum(delay for _, delay in frames), 1.0)
        self.assertGreater(len({rgba for rgba, _ in frames}), 12)
        self.assertEqual(source.tobytes(), original)
        for rgba, _ in frames:
            frame = Image.frombytes("RGBA", (width, height), rgba)
            self.assertEqual(frame.getpixel((width // 2, height // 2)), (210, 70, 30, 255))
            self.assertEqual(frame.getpixel((0, 0))[3], 0)
            self.assertTrue(any(0 < alpha < 255 for alpha in frame.getchannel("A").tobytes()))
        deltas = [sum(abs(a - b) for a, b in zip(frames[i][0], frames[(i + 1) % len(frames)][0]))
                  for i in range(len(frames))]
        self.assertLessEqual(deltas[-1], max(deltas[:-1]) * 1.5)

    def test_shimmer_does_not_make_empty_pixels_opaque(self) -> None:
        width, height, frames = generate_animation(make_title(), glow=False, particles=False)
        alphas = {rgba[3::4] for rgba, _ in frames}
        self.assertEqual(len(alphas), 1)
        self.assertIn(0, frames[0][0][3::4])
        self.assertEqual(len(frames[0][0]), width * height * 4)

    def test_extra_effects_animate_independently_without_changing_title(self) -> None:
        source = make_title()
        original = source.tobytes()
        original_alpha = sum(source.getchannel("A").tobytes())
        content = source.crop(source.getchannel("A").getbbox())
        pixels = content.tobytes()
        opaque_pixels = [(i % content.width, i // content.width, pixels[i * 4:i * 4 + 4])
                         for i in range(content.width * content.height) if pixels[i * 4 + 3] == 255]
        signatures = set()
        for effect, _label in EXTRA_EFFECTS:
            with self.subTest(effect=effect):
                options = dict(glow=False, shimmer=False, particles=False, extra_effects=(effect,))
                result = generate_animation(source, **options)
                self.assertEqual(result, generate_animation(source, **options))
                width, height, frames = result
                self.assertEqual(len(frames), 24)
                self.assertAlmostEqual(sum(delay for _, delay in frames), 1.0)
                self.assertGreater(len({rgba for rgba, _ in frames}), 5)
                signatures.add((width, height, tuple(zlib.crc32(rgba) for rgba, _ in frames)))
                self.assertGreater(max(sum(rgba[3::4]) for rgba, _ in frames), original_alpha)
                offset_x, offset_y = (width - content.width) // 2, (height - content.height) // 2
                corners = (0, width - 1, width * (height - 1), width * height - 1)
                for rgba, _ in frames:
                    for x, y, pixel in opaque_pixels:
                        position = ((y + offset_y) * width + x + offset_x) * 4
                        self.assertEqual(rgba[position:position + 4], pixel)
                    self.assertTrue(all(rgba[pixel * 4 + 3] == 0 for pixel in corners))
                    self.assertEqual(len(rgba), width * height * 4)
                deltas = [sum(abs(a - b) for a, b in zip(frames[i][0], frames[(i + 1) % len(frames)][0]))
                          for i in range(len(frames))]
                self.assertLessEqual(deltas[-1], max(deltas[:-1]) * 1.75)
        self.assertEqual(len(signatures), len(EXTRA_EFFECTS))
        self.assertEqual(source.tobytes(), original)

    def test_extra_effect_names_are_validated(self) -> None:
        for extra_effects in (("unknown",), ("fire", "unknown")):
            with self.subTest(extra_effects=extra_effects), self.assertRaises(ValueError):
                generate_animation(make_title(), extra_effects=extra_effects)

    def test_effect_catalog_has_distinct_ids_and_labels(self) -> None:
        self.assertEqual(len(EXTRA_EFFECTS), 57)
        self.assertEqual(tuple(name for name, _label in EXTRA_EFFECTS[-11:]),
                         ("neon_pulse", "golden_dust", "shock_burst", "spirit_flames",
                          "phoenix_plume", "diamond_frame", "flame_trails", "starlight_fall",
                          "gem_sparkles", "energy_blades", "sparkle_ring"))
        self.assertEqual(len({name for name, _label in EXTRA_EFFECTS}), len(EXTRA_EFFECTS))
        self.assertEqual(len({label for _name, label in EXTRA_EFFECTS}), len(EXTRA_EFFECTS))
        self.assertTrue(all(name and label.strip() for name, label in EXTRA_EFFECTS))

    def test_extra_effects_handle_tiny_and_narrow_titles(self) -> None:
        extras = tuple(name for name, _label in EXTRA_EFFECTS)
        for size in ((3, 3), (3, 20), (20, 3)):
            source = Image.new("RGBA", size)
            ImageDraw.Draw(source).rectangle((1, 1, size[0] - 2, size[1] - 2), fill=(210, 70, 30, 255))
            original = source.tobytes()
            content_width, content_height = size[0] - 2, size[1] - 2
            for effect in extras:
                with self.subTest(size=size, effect=effect):
                    width, height, frames = generate_animation(
                        source, glow=False, shimmer=False, particles=False, extra_effects=(effect,),
                    )
                    self.assertEqual(len(frames), 24)
                    x, y = (width - content_width) // 2, (height - content_height) // 2
                    for rgba, _delay in frames:
                        self.assertEqual(len(rgba), width * height * 4)
                        pixel = (y * width + x) * 4
                        self.assertEqual(rgba[pixel:pixel + 4], bytes((210, 70, 30, 255)))
                        corners = (0, width - 1, width * (height - 1), width * height - 1)
                        self.assertTrue(all(rgba[index * 4 + 3] == 0 for index in corners))
            self.assertEqual(source.tobytes(), original)

    def test_cancel_during_combined_effect_generation(self) -> None:
        source = make_title()
        original = source.tobytes()
        calls = 0

        def cancel_after_two_frames() -> bool:
            nonlocal calls
            calls += 1
            return calls == 3

        with self.assertRaises(InterruptedError):
            generate_animation(
                source, extra_effects=tuple(name for name, _label in EXTRA_EFFECTS),
                cancel_check=cancel_after_two_frames,
            )
        self.assertEqual(calls, 3)
        self.assertEqual(source.tobytes(), original)

    def test_combining_effects_never_erases_another_effect(self) -> None:
        source = make_title()
        extras = tuple(name for name, _ in EXTRA_EFFECTS)
        options = dict(glow=False, shimmer=False, particles=False)
        width, height, combined = generate_animation(source, extra_effects=extras, **options)
        for effect in extras:
            with self.subTest(effect=effect):
                single_width, single_height, single = generate_animation(source, extra_effects=(effect,), **options)
                self.assertEqual((single_width, single_height), (width, height))
                for (single_rgba, _), (combined_rgba, _) in zip(single, combined):
                    self.assertTrue(all(b >= a for a, b in zip(single_rgba[3::4], combined_rgba[3::4])))

    def test_combined_extra_effects_export_real_alpha(self) -> None:
        extras = tuple(effect for effect, _label in EXTRA_EFFECTS)
        width, height, frames = generate_animation(make_title(), shimmer=False, extra_effects=extras)
        self.assertEqual(len(frames), 24)
        for rgba, _ in frames:
            self.assertEqual(rgba[3], 0)
            self.assertTrue(any(0 < alpha < 255 for alpha in rgba[3::4]))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "effects.gif"
            save_animation(path, width, height, frames)
            with Image.open(path) as animation:
                self.assertEqual(animation.n_frames, 24)
                for index in (0, 12, 23):
                    animation.seek(index)
                    self.assertEqual(animation.convert("RGBA").getpixel((0, 0))[3], 0)
            path = Path(tmp) / "effects.swf"
            save_animation(path, width, height, frames)
            parsed = parse_swf_tags(path.read_bytes())
            self.assertEqual(parsed["frame_count"], 24)
            bitmap = next(payload for tag, payload in parsed["tags"] if tag == 36)
            self.assertEqual(zlib.decompress(bitmap[7:])[0::4], frames[0][0][3::4])

    def test_gif_round_trip_and_swf_keep_animation_and_alpha(self) -> None:
        width, height, frames = generate_animation(make_title())
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "animation.gif"
            save_animation(path, width, height, frames)
            with Image.open(path) as animation:
                self.assertGreater(animation.n_frames, 1)
                self.assertLessEqual(animation.n_frames, 24)
                self.assertEqual(animation.info["loop"], 0)
                total_ms = 0
                for index in range(animation.n_frames):
                    animation.seek(index)
                    total_ms += animation.info.get("duration", 0)
                    if index in (0, animation.n_frames // 2, animation.n_frames - 1):
                        self.assertEqual(animation.convert("RGBA").getpixel((0, 0))[3], 0)
                self.assertGreaterEqual(total_ms, 900)
                self.assertLessEqual(total_ms, 1050)
            path = Path(tmp) / "animation.swf"
            save_animation(path, width, height, frames)
            parsed = parse_swf_tags(path.read_bytes())
            self.assertEqual(parsed["frame_count"], 24)
            bitmap = next(payload for tag, payload in parsed["tags"] if tag == 36)
            self.assertEqual(zlib.decompress(bitmap[7:])[0::4], frames[0][0][3::4])

    def test_cancel_and_failed_export_preserve_existing_files(self) -> None:
        with self.assertRaises(InterruptedError):
            generate_animation(make_title(), cancel_check=lambda: True)
        width, height, frames = generate_animation(make_title())
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "existing.gif"
            path.write_bytes(b"original")
            calls = 0

            def cancel_after_encoding() -> bool:
                nonlocal calls
                calls += 1
                return calls >= 3

            with self.assertRaises(InterruptedError):
                save_animation(path, width, height, frames, cancel_check=cancel_after_encoding)
            self.assertEqual(path.read_bytes(), b"original")
            self.assertEqual(list(Path(tmp).glob(".swftools-*")), [])
            with self.assertRaises(ValueError):
                save_animation(Path(tmp) / "bad.png", width, height, frames)

    def test_motion_effects_animate_independently_and_keep_alpha(self) -> None:
        source = make_title()
        for name, _ in MOTION_EFFECTS:
            with self.subTest(motion=name):
                w, h, frames = generate_animation(
                    source,
                    glow=False,
                    shimmer=False,
                    particles=False,
                    motion_effects=(name,),
                    frame_count=12,
                    fps=12,
                )
                self.assertEqual(len(frames), 12)
                self.assertGreater(len({rgba for rgba, _ in frames}), 1)
                self.assertEqual(frames[0][0][3], 0)
                self.assertTrue(any(rgba[3::4] != frames[0][0][3::4] for rgba, _ in frames[1:]))
        with self.assertRaises(ValueError):
            generate_animation(source, glow=False, shimmer=False, particles=False, motion_effects=("unknown",))
            with self.assertRaises(ValueError):
                save_animation(path, width, height, [(b"bad", 1)])
            self.assertEqual(path.read_bytes(), b"original")
