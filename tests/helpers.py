"""Pure-Python GIF89a fixture builder and SWF CWS inspector for tests."""

from __future__ import annotations

import struct
import zlib
from pathlib import Path


def _lzw_encode(min_code_size: int, indices: bytes) -> bytes:
    """Simple uncompressed-style LZW encoder (emits clear codes to stay valid and compact)."""
    clear_code = 1 << min_code_size
    eoi_code = clear_code + 1
    code_size = min_code_size + 1
    max_table = 1 << code_size

    bit_buf = 0
    bit_count = 0
    out = bytearray()

    def write_code(code: int) -> None:
        nonlocal bit_buf, bit_count
        bit_buf |= code << bit_count
        bit_count += code_size
        while bit_count >= 8:
            out.append(bit_buf & 0xFF)
            bit_buf >>= 8
            bit_count -= 8

    write_code(clear_code)
    count = 0
    for idx in indices:
        write_code(idx)
        count += 1
        if clear_code + 2 + count >= max_table - 1:
            write_code(clear_code)
            count = 0
    write_code(eoi_code)
    if bit_count > 0:
        out.append(bit_buf & 0xFF)
    return bytes(out)


def _sub_blocks(data: bytes) -> bytes:
    out = bytearray()
    for i in range(0, len(data), 255):
        chunk = data[i : i + 255]
        out.append(len(chunk))
        out.extend(chunk)
    out.append(0)
    return bytes(out)


def make_gif(
    width: int,
    height: int,
    palette_rgb: list[tuple[int, int, int]],
    frames: list[dict],
) -> bytes:
    """Build a valid GIF89a byte stream from frame dicts.

    Each frame dict supports:
      indices: bytes (length fw * fh)
      left: int (0), top: int (0), fw: int (width), fh: int (height)
      delay_cs: int (10), disposal: int (0), trans_idx: int | None (None)
      interlaced: bool (False)
    """
    if len(palette_rgb) <= 4:
        color_bits = 2
    elif len(palette_rgb) <= 16:
        color_bits = 4
    else:
        color_bits = 8
    gct_count = 1 << color_bits
    padded_palette = list(palette_rgb) + [(0, 0, 0)] * (gct_count - len(palette_rgb))

    buf = bytearray(b"GIF89a")
    packed = 0x80 | ((color_bits - 1) << 4) | (color_bits - 1)
    buf.extend(struct.pack("<HHBBB", width, height, packed, 0, 0))
    for r, g, b in padded_palette:
        buf.extend((r, g, b))

    for fr in frames:
        left = fr.get("left", 0)
        top = fr.get("top", 0)
        fw = fr.get("fw", width)
        fh = fr.get("fh", height)
        delay_cs = fr.get("delay_cs", 10)
        disposal = fr.get("disposal", 0)
        trans_idx = fr.get("trans_idx", None)
        interlaced = fr.get("interlaced", False)
        indices = fr["indices"]

        gce_packed = (disposal & 0x07) << 2
        if trans_idx is not None:
            gce_packed |= 0x01
        buf.extend(b"\x21\xF9\x04")
        buf.extend(struct.pack("<BHB", gce_packed, delay_cs, trans_idx or 0))
        buf.append(0)

        img_packed = 0x40 if interlaced else 0x00
        buf.extend(b"\x2C")
        buf.extend(struct.pack("<HHHHB", left, top, fw, fh, img_packed))
        min_code_size = max(2, color_bits)
        buf.append(min_code_size)
        buf.extend(_sub_blocks(_lzw_encode(min_code_size, indices)))

    buf.append(0x3B)
    return bytes(buf)


def write_gif(path: Path, width: int, height: int, palette_rgb: list[tuple[int, int, int]], frames: list[dict]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(make_gif(width, height, palette_rgb, frames))
    return path


def parse_swf_tags(swf_bytes: bytes) -> dict:
    """Decompress a CWS SWF and parse header + tag list [(tag_type, payload), ...]."""
    assert swf_bytes[:3] == b"CWS", f"Expected CWS header, got {swf_bytes[:3]!r}"
    version = swf_bytes[3]
    uncompressed_len = struct.unpack_from("<I", swf_bytes, 4)[0]
    body = zlib.decompress(swf_bytes[8:])
    assert len(body) + 8 == uncompressed_len

    nbits = (body[0] >> 3) & 0x1F
    rect_bytes = (5 + nbits * 4 + 7) // 8
    fps_fixed, frame_count = struct.unpack_from("<HH", body, rect_bytes)

    pos = rect_bytes + 4
    tags: list[tuple[int, bytes]] = []
    while pos < len(body):
        raw_hdr = struct.unpack_from("<H", body, pos)[0]
        pos += 2
        tag_type = raw_hdr >> 6
        length = raw_hdr & 0x3F
        if length == 0x3F:
            length = struct.unpack_from("<I", body, pos)[0]
            pos += 4
        payload = body[pos : pos + length]
        pos += length
        tags.append((tag_type, payload))
        if tag_type == 0:
            break

    return {
        "version": version,
        "fps": fps_fixed >> 8,
        "frame_count": frame_count,
        "tags": tags,
    }
