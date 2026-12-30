"""Pure-Python RGBA preview scaler, checkerboard compositor, and PNG encoder for Tk 9.0."""

from __future__ import annotations

import struct
import zlib
from typing import Sequence


def compute_preview_size(
    width: int,
    height: int,
    max_w: int,
    max_h: int,
    max_upscale: int = 4,
) -> tuple[int, int]:
    """Compute aspect-preserving preview dimensions, upscaling small icons cleanly."""
    if width <= 0 or height <= 0 or max_w <= 0 or max_h <= 0:
        raise ValueError(f"Kích thước không hợp lệ: {width}x{height} -> {max_w}x{max_h}")

    if width <= max_w and height <= max_h:
        k = max(1, min(max_upscale, max_w // width, max_h // height))
        return width * k, height * k

    scale = min(max_w / width, max_h / height)
    return max(1, int(round(width * scale))), max(1, int(round(height * scale)))


def scale_rgba(rgba: bytes, src_w: int, src_h: int, dst_w: int, dst_h: int) -> bytes:
    """Nearest-neighbor scale an RGBA buffer from (src_w, src_h) to (dst_w, dst_h)."""
    if src_w == dst_w and src_h == dst_h:
        return rgba
    x_map = [((x * src_w) // dst_w) * 4 for x in range(dst_w)]
    y_map = [(y * src_h) // dst_h for y in range(dst_h)]

    out = bytearray(dst_w * dst_h * 4)
    src_stride = src_w * 4
    dst_pos = 0
    for sy in y_map:
        row_off = sy * src_stride
        for sx_off in x_map:
            idx = row_off + sx_off
            out[dst_pos : dst_pos + 4] = rgba[idx : idx + 4]
            dst_pos += 4
    return bytes(out)


def composite_checkerboard(
    rgba: bytes,
    width: int,
    height: int,
    tile: int = 8,
    c1: tuple[int, int, int] = (45, 55, 72),
    c2: tuple[int, int, int] = (30, 41, 59),
) -> bytes:
    """Alpha-blend an RGBA image over a checkerboard background, returning RGB bytes."""
    out = bytearray(width * height * 3)
    src_pos = 0
    dst_pos = 0
    c1_r, c1_g, c1_b = c1
    c2_r, c2_g, c2_b = c2

    for y in range(height):
        ty = y // tile
        for x in range(width):
            r = rgba[src_pos]
            g = rgba[src_pos + 1]
            b = rgba[src_pos + 2]
            a = rgba[src_pos + 3]
            src_pos += 4

            if a == 255:
                out[dst_pos] = r
                out[dst_pos + 1] = g
                out[dst_pos + 2] = b
            else:
                use_c1 = ((x // tile) + ty) & 1 == 0
                bg_r, bg_g, bg_b = (c1_r, c1_g, c1_b) if use_c1 else (c2_r, c2_g, c2_b)
                if a == 0:
                    out[dst_pos] = bg_r
                    out[dst_pos + 1] = bg_g
                    out[dst_pos + 2] = bg_b
                else:
                    inv = 255 - a
                    out[dst_pos] = (r * a + bg_r * inv + 127) // 255
                    out[dst_pos + 1] = (g * a + bg_g * inv + 127) // 255
                    out[dst_pos + 2] = (b * a + bg_b * inv + 127) // 255
            dst_pos += 3
    return bytes(out)


def _png_chunk(chunk_type: bytes, data: bytes) -> bytes:
    return (
        struct.pack(">I", len(data))
        + chunk_type
        + data
        + struct.pack(">I", zlib.crc32(chunk_type + data) & 0xFFFFFFFF)
    )


def encode_png_rgb(rgb: bytes, width: int, height: int) -> bytes:
    """Encode 8-bit RGB bytes into a valid PNG byte stream."""
    stride = width * 3
    if len(rgb) != stride * height:
        raise ValueError(f"Độ dài RGB không khớp {width}x{height}")

    raw = bytearray((stride + 1) * height)
    dst_stride = stride + 1
    for y in range(height):
        raw[y * dst_stride] = 0  # Filter type None
        raw[y * dst_stride + 1 : (y + 1) * dst_stride] = rgb[y * stride : (y + 1) * stride]

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", ihdr)
        + _png_chunk(b"IDAT", zlib.compress(bytes(raw), 1))
        + _png_chunk(b"IEND", b"")
    )


def build_preview_frames(
    width: int,
    height: int,
    frames: Sequence[tuple[bytes, float]],
    max_w: int = 240,
    max_h: int = 190,
) -> list[tuple[bytes, int]]:
    """Build [(png_bytes, delay_ms), ...] for animated Tk PhotoImage playback."""
    if not frames:
        return []
    dst_w, dst_h = compute_preview_size(width, height, max_w, max_h)
    cache: dict[bytes, bytes] = {}
    result: list[tuple[bytes, int]] = []

    for rgba, delay_sec in frames:
        png_bytes = cache.get(rgba)
        if png_bytes is None:
            scaled = scale_rgba(rgba, width, height, dst_w, dst_h)
            rgb = composite_checkerboard(scaled, dst_w, dst_h)
            png_bytes = encode_png_rgb(rgb, dst_w, dst_h)
            cache[rgba] = png_bytes
        delay_ms = max(20, int(round(delay_sec * 1000)))
        result.append((png_bytes, delay_ms))

    return result
