"""Core GIF87a/GIF89a decoder, AS3 SWF v10 (CWS) encoder, and batch path planner."""

from __future__ import annotations

import os
import struct
import zlib
from pathlib import Path
from typing import Callable, Sequence

from swftools.core.bgremove import BgRemoveConfig, compute_target_size, process_frames, resize_rgba_hq


class BitWriter:
    """MSB-first bit packer for SWF RECT, MATRIX, and SHAPE records."""

    def __init__(self) -> None:
        self._bytes = bytearray()
        self._current = 0
        self._bit_pos = 0

    def write_bits(self, value: int, num_bits: int) -> None:
        for i in range(num_bits - 1, -1, -1):
            bit = (value >> i) & 1
            self._current = (self._current << 1) | bit
            self._bit_pos += 1
            if self._bit_pos == 8:
                self._bytes.append(self._current)
                self._current = 0
                self._bit_pos = 0

    def write_signed_bits(self, value: int, num_bits: int) -> None:
        if num_bits > 0:
            mask = (1 << num_bits) - 1
            self.write_bits(value & mask, num_bits)

    def align(self) -> None:
        if self._bit_pos > 0:
            self._current <<= 8 - self._bit_pos
            self._bytes.append(self._current)
            self._current = 0
            self._bit_pos = 0

    def to_bytes(self) -> bytes:
        self.align()
        return bytes(self._bytes)


def _min_signed_bits(*values: int) -> int:
    max_bits = 1
    for v in values:
        if v == 0:
            continue
        bits = v.bit_length() + 1 if v > 0 else (-v - 1).bit_length() + 1
        if bits > max_bits:
            max_bits = bits
    return max_bits


def _pack_rect(xmin: int, xmax: int, ymin: int, ymax: int) -> bytes:
    nbits = _min_signed_bits(xmin, xmax, ymin, ymax)
    bw = BitWriter()
    bw.write_bits(nbits, 5)
    bw.write_signed_bits(xmin, nbits)
    bw.write_signed_bits(xmax, nbits)
    bw.write_signed_bits(ymin, nbits)
    bw.write_signed_bits(ymax, nbits)
    return bw.to_bytes()


def _pack_matrix(scale_x: int, scale_y: int) -> bytes:
    bw = BitWriter()
    bw.write_bits(1, 1)  # HasScale
    sbits = _min_signed_bits(scale_x, scale_y)
    bw.write_bits(sbits, 5)
    bw.write_signed_bits(scale_x, sbits)
    bw.write_signed_bits(scale_y, sbits)
    bw.write_bits(0, 1)  # HasRotate
    bw.write_bits(1, 5)  # NTranslateBits = 1
    bw.write_signed_bits(0, 1)
    bw.write_signed_bits(0, 1)
    return bw.to_bytes()


def _swf_tag(tag_type: int, payload: bytes) -> bytes:
    length = len(payload)
    if length < 63 and tag_type not in (32, 36):
        return struct.pack("<H", (tag_type << 6) | length) + payload
    return struct.pack("<HI", (tag_type << 6) | 0x3F, length) + payload


def _lzw_decode(min_code_size: int, compressed: bytes, expected_pixels: int) -> bytes:
    if not 2 <= min_code_size <= 8:
        raise ValueError(f"LZW min_code_size không hợp lệ: {min_code_size}")

    clear_code = 1 << min_code_size
    eoi_code = clear_code + 1

    def reset_table() -> tuple[list[bytes], int]:
        tbl = [bytes([i]) for i in range(clear_code)]
        tbl.append(b"")  # clear_code
        tbl.append(b"")  # eoi_code
        return tbl, min_code_size + 1

    table, code_size = reset_table()
    bit_buf = 0
    bit_count = 0
    pos = 0
    n = len(compressed)

    out = bytearray()
    prev: bytes | None = None

    while len(out) < expected_pixels:
        while bit_count < code_size:
            if pos >= n:
                if len(out) < expected_pixels:
                    out.extend(b"\x00" * (expected_pixels - len(out)))
                return bytes(out[:expected_pixels])
            bit_buf |= compressed[pos] << bit_count
            bit_count += 8
            pos += 1

        code = bit_buf & ((1 << code_size) - 1)
        bit_buf >>= code_size
        bit_count -= code_size

        if code == clear_code:
            table, code_size = reset_table()
            prev = None
            continue
        if code == eoi_code:
            break

        if code < len(table):
            entry = table[code]
        elif code == len(table) and prev is not None:
            entry = prev + prev[:1]
        else:
            break

        out.extend(entry)
        if prev is not None and len(table) < 4096:
            table.append(prev + entry[:1])
            if len(table) == (1 << code_size) and code_size < 12:
                code_size += 1
        prev = entry

    if len(out) < expected_pixels:
        out.extend(b"\x00" * (expected_pixels - len(out)))
    return bytes(out[:expected_pixels])


def _read_sub_blocks(data: bytes, offset: int, gif_path: Path) -> tuple[bytes, int]:
    chunks = []
    n = len(data)
    while offset < n:
        size = data[offset]
        offset += 1
        if size == 0:
            return b"".join(chunks), offset
        if offset + size > n:
            raise ValueError(f"File GIF bị hỏng hoặc thiếu dữ liệu: {gif_path}")
        chunks.append(data[offset : offset + size])
        offset += size
    return b"".join(chunks), offset


def decode_gif(gif_path: Path) -> tuple[int, int, list[tuple[bytes, float]]]:
    """Decode a GIF87a/GIF89a file into (width, height, [(rgba_bytes, delay_sec), ...])."""
    data = gif_path.read_bytes()
    n = len(data)
    if n < 13 or data[:6] not in (b"GIF87a", b"GIF89a"):
        raise ValueError(f"File không phải GIF hợp lệ: {gif_path}")

    canvas_w, canvas_h, packed, _bg_idx, _aspect = struct.unpack_from("<HHBBB", data, 6)
    if canvas_w <= 0 or canvas_h <= 0:
        raise ValueError(f"Kích thước GIF không hợp lệ ({canvas_w}x{canvas_h}): {gif_path}")
    offset = 13

    gct = None
    if packed & 0x80:
        gct_size = 1 << ((packed & 0x07) + 1)
        if offset + gct_size * 3 > n:
            raise ValueError(f"File GIF bị hỏng hoặc thiếu dữ liệu: {gif_path}")
        gct = data[offset : offset + gct_size * 3]
        offset += gct_size * 3

    canvas = bytearray(canvas_w * canvas_h * 4)
    frames: list[tuple[bytes, float]] = []

    disposal = 0
    has_trans = False
    trans_idx = 0
    delay_cs = 10

    while offset < n:
        block_id = data[offset]
        offset += 1

        if block_id == 0x3B:  # Trailer
            break
        if block_id == 0x21:  # Extension
            if offset >= n:
                raise ValueError(f"File GIF bị hỏng hoặc thiếu dữ liệu: {gif_path}")
            label = data[offset]
            offset += 1
            if label == 0xF9:  # Graphic Control Extension
                if offset >= n:
                    raise ValueError(f"File GIF bị hỏng hoặc thiếu dữ liệu: {gif_path}")
                blk_size = data[offset]
                offset += 1
                if offset + blk_size > n:
                    raise ValueError(f"File GIF bị hỏng hoặc thiếu dữ liệu: {gif_path}")
                gce = data[offset : offset + blk_size]
                offset += blk_size
                if offset < n and data[offset] == 0:
                    offset += 1
                if len(gce) >= 4:
                    gce_packed, delay_cs, trans_idx = struct.unpack_from("<BHB", gce, 0)
                    disposal = (gce_packed >> 2) & 0x07
                    has_trans = bool(gce_packed & 0x01)
            else:
                _, offset = _read_sub_blocks(data, offset, gif_path)
            continue

        if block_id != 0x2C:  # Image Descriptor
            raise ValueError(f"File GIF chứa block không hợp lệ (0x{block_id:02X}): {gif_path}")

        if offset + 9 > n:
            raise ValueError(f"File GIF bị hỏng hoặc thiếu dữ liệu: {gif_path}")
        left, top, fw, fh, img_packed = struct.unpack_from("<HHHHB", data, offset)
        offset += 9
        if fw <= 0 or fh <= 0:
            raise ValueError(f"Kích thước frame GIF không hợp lệ ({fw}x{fh}): {gif_path}")

        lct = None
        if img_packed & 0x80:
            lct_size = 1 << ((img_packed & 0x07) + 1)
            if offset + lct_size * 3 > n:
                raise ValueError(f"File GIF bị hỏng hoặc thiếu dữ liệu: {gif_path}")
            lct = data[offset : offset + lct_size * 3]
            offset += lct_size * 3

        palette = lct if lct is not None else gct
        if palette is None:
            raise ValueError(f"GIF thiếu bảng màu: {gif_path}")

        if offset >= n:
            raise ValueError(f"File GIF bị hỏng hoặc thiếu dữ liệu: {gif_path}")
        min_code_size = data[offset]
        offset += 1
        if not 2 <= min_code_size <= 8:
            raise ValueError(f"GIF có LZW min_code_size không hợp lệ ({min_code_size}): {gif_path}")

        compressed, offset = _read_sub_blocks(data, offset, gif_path)
        indices = _lzw_decode(min_code_size, compressed, fw * fh)

        interlaced = bool(img_packed & 0x40)
        if interlaced:
            uninterlaced = bytearray(fw * fh)
            src_row = 0
            for start, step in ((0, 8), (4, 8), (2, 4), (1, 2)):
                for y in range(start, fh, step):
                    row_off = src_row * fw
                    dst_off = y * fw
                    uninterlaced[dst_off : dst_off + fw] = indices[row_off : row_off + fw]
                    src_row += 1
            indices = bytes(uninterlaced)

        prev_canvas = bytearray(canvas) if disposal == 3 else None

        for fy in range(fh):
            cy = top + fy
            if cy >= canvas_h:
                break
            row_base = fy * fw
            canvas_row = cy * canvas_w
            for fx in range(fw):
                cx = left + fx
                if cx >= canvas_w:
                    break
                idx = indices[row_base + fx]
                if has_trans and idx == trans_idx:
                    continue
                p_off = idx * 3
                if p_off + 3 > len(palette):
                    continue
                dst = (canvas_row + cx) * 4
                canvas[dst] = palette[p_off]
                canvas[dst + 1] = palette[p_off + 1]
                canvas[dst + 2] = palette[p_off + 2]
                canvas[dst + 3] = 255

        delay_sec = (delay_cs if delay_cs > 0 else 10) / 100.0
        frames.append((bytes(canvas), delay_sec))

        if disposal == 2:
            for fy in range(fh):
                cy = top + fy
                if cy >= canvas_h:
                    break
                start_px = cy * canvas_w + left
                end_px = cy * canvas_w + min(canvas_w, left + fw)
                if end_px > start_px:
                    canvas[start_px * 4 : end_px * 4] = b"\x00" * ((end_px - start_px) * 4)
        elif disposal == 3 and prev_canvas is not None:
            canvas = prev_canvas

        disposal = 0
        has_trans = False
        trans_idx = 0
        delay_cs = 10

    if not frames:
        raise ValueError(f"Không tìm thấy frame nào trong GIF: {gif_path}")
    return canvas_w, canvas_h, frames


def _rgba_to_premul_argb(rgba: bytes) -> bytes:
    out = bytearray(len(rgba))
    for i in range(0, len(rgba), 4):
        r = rgba[i]
        g = rgba[i + 1]
        b = rgba[i + 2]
        a = rgba[i + 3]
        if a == 255:
            out[i] = 255
            out[i + 1] = r
            out[i + 2] = g
            out[i + 3] = b
        elif a == 0:
            pass
        else:
            out[i] = a
            out[i + 1] = (r * a + 127) // 255
            out[i + 2] = (g * a + 127) // 255
            out[i + 3] = (b * a + 127) // 255
    return bytes(out)


def _define_bits_lossless2(char_id: int, width: int, height: int, rgba: bytes) -> bytes:
    argb = _rgba_to_premul_argb(rgba)
    zdata = zlib.compress(argb, 9)
    payload = struct.pack("<HBHH", char_id, 5, width, height) + zdata
    return _swf_tag(36, payload)


def _define_shape3(
    shape_id: int,
    bitmap_id: int,
    width: int,
    height: int,
    *,
    smooth: bool = True,
) -> bytes:
    w_twips = width * 20
    h_twips = height * 20
    bounds = _pack_rect(0, w_twips, 0, h_twips)

    fill_type = 0x41 if smooth else 0x43  # Clipped bitmap fill (smoothed / non-smoothed)
    fill_styles = bytearray([1, fill_type])
    fill_styles.extend(struct.pack("<H", bitmap_id))
    fill_styles.extend(_pack_matrix(20 << 16, 20 << 16))
    line_styles = b"\x00"  # 0 line styles

    bw = BitWriter()
    bw.write_bits(1, 4)  # NumFillBits
    bw.write_bits(0, 4)  # NumLineBits

    # StyleChangeRecord: FillStyle1 = 1, MoveTo = (0, 0)
    bw.write_bits(0, 1)  # TypeFlag = non-edge
    bw.write_bits(0, 1)  # StateNewStyles
    bw.write_bits(0, 1)  # StateLineStyle
    bw.write_bits(1, 1)  # StateFillStyle1
    bw.write_bits(0, 1)  # StateFillStyle0
    bw.write_bits(1, 1)  # StateMoveTo
    bw.write_bits(1, 5)  # MoveBits = 1
    bw.write_signed_bits(0, 1)
    bw.write_signed_bits(0, 1)
    bw.write_bits(1, 1)  # FillStyle1 = 1

    def write_edge(dx: int, dy: int) -> None:
        nbits = max(2, _min_signed_bits(dx, dy))
        bw.write_bits(1, 1)  # TypeFlag = edge
        bw.write_bits(1, 1)  # StraightFlag = 1
        bw.write_bits(nbits - 2, 4)
        bw.write_bits(0, 1)  # GeneralLineFlag = 0 (H or V)
        if dx != 0:
            bw.write_bits(0, 1)  # VertLineFlag = 0 (Horizontal)
            bw.write_signed_bits(dx, nbits)
        else:
            bw.write_bits(1, 1)  # VertLineFlag = 1 (Vertical)
            bw.write_signed_bits(dy, nbits)

    write_edge(w_twips, 0)
    write_edge(0, h_twips)
    write_edge(-w_twips, 0)
    write_edge(0, -h_twips)

    bw.write_bits(0, 6)  # EndShapeRecord
    shape_data = struct.pack("<H", shape_id) + bounds + bytes(fill_styles) + line_styles + bw.to_bytes()
    return _swf_tag(32, shape_data)


def _place_object2(depth: int, char_id: int, replace: bool) -> bytes:
    flags = 0x03 if replace else 0x02  # HasCharacter | (Move if replace)
    return _swf_tag(26, struct.pack("<BHH", flags, depth, char_id))


def build_swf(
    width: int,
    height: int,
    frames: list[tuple[bytes, float]],
    fps: int = 24,
    fixed_fps: bool = False,
    *,
    smooth: bool = True,
) -> bytes:
    """Build a compressed SWF v10 (CWS) byte stream from RGBA frames."""
    if not 1 <= fps <= 60:
        raise ValueError(f"FPS phải nằm trong khoảng 1..60 (nhận {fps})")
    if width <= 0 or height <= 0:
        raise ValueError(f"Kích thước SWF không hợp lệ: {width}x{height}")
    if not frames:
        raise ValueError("Danh sách frame trống, không thể tạo SWF")

    tags = bytearray()
    tags.extend(_swf_tag(69, struct.pack("<I", 0x00000008)))  # FileAttributes: ActionScript3

    unique_shapes: dict[bytes, int] = {}
    next_id = 1
    timeline_shapes: list[tuple[int, int]] = []

    for rgba, delay_sec in frames:
        shape_id = unique_shapes.get(rgba)
        if shape_id is None:
            if next_id + 1 > 65535:
                raise ValueError("Số lượng frame duy nhất vượt quá giới hạn CharacterID của SWF (65535)")
            bmp_id = next_id
            shape_id = next_id + 1
            next_id += 2
            tags.extend(_define_bits_lossless2(bmp_id, width, height, rgba))
            tags.extend(_define_shape3(shape_id, bmp_id, width, height, smooth=smooth))
            unique_shapes[rgba] = shape_id

        repeat_count = 1 if fixed_fps else max(1, round(delay_sec * fps))
        timeline_shapes.append((shape_id, repeat_count))

    total_swf_frames = 0
    current_shape = None
    for shape_id, repeat_count in timeline_shapes:
        if total_swf_frames + repeat_count > 65535:
            raise ValueError("Tổng số frame SWF vượt quá giới hạn 65535")
        if shape_id != current_shape:
            tags.extend(_place_object2(1, shape_id, replace=(current_shape is not None)))
            current_shape = shape_id
        for _ in range(repeat_count):
            tags.extend(_swf_tag(1, b""))  # ShowFrame
            total_swf_frames += 1

    tags.extend(struct.pack("<H", 0))  # End

    stage_rect = _pack_rect(0, width * 20, 0, height * 20)
    body = stage_rect + struct.pack("<HH", fps << 8, total_swf_frames) + bytes(tags)
    uncompressed_len = 8 + len(body)
    return b"CWS" + bytes([10]) + struct.pack("<I", uncompressed_len) + zlib.compress(body, 9)


def convert_file(
    src: Path,
    dst: Path,
    fps: int = 24,
    fixed_fps: bool = False,
    *,
    bg_remove: BgRemoveConfig | None = None,
    resize: tuple[int | None, int | None] | None = None,
    smooth: bool = True,
    frame_cb: Callable[[int, int], None] | None = None,
    cancel_check: Callable[[], bool] | None = None,
) -> tuple[int, int, int]:
    """Convert a GIF file to an SWF file, returning (width, height, gif_frame_count)."""
    w, h, frames = decode_gif(src)
    if bg_remove is not None and (bg_remove.enabled or bg_remove.auto_crop):
        w, h, frames = process_frames(
            w,
            h,
            frames,
            bg_remove,
            frame_cb=frame_cb,
            cancel_check=cancel_check,
        )
    if resize is not None and (resize[0] is not None or resize[1] is not None):
        tw, th = compute_target_size(w, h, resize[0], resize[1])
        if (tw, th) != (w, h):
            rcache: dict[bytes, bytes] = {}
            resized: list[tuple[bytes, float]] = []
            for rgba, delay in frames:
                r_rgba = rcache.get(rgba)
                if r_rgba is None:
                    r_rgba = resize_rgba_hq(rgba, w, h, tw, th)
                    rcache[rgba] = r_rgba
                resized.append((r_rgba, delay))
            w, h, frames = tw, th, resized

    swf_bytes = build_swf(
        w,
        h,
        frames,
        fps=fps,
        fixed_fps=fixed_fps,
        smooth=smooth,
    )
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_bytes(swf_bytes)
    return w, h, len(frames)


def _norm_key(path: Path) -> str:
    resolved = str(path.resolve())
    return resolved.lower() if os.name == "nt" else resolved


def collect_gif_paths(inputs: Sequence[Path], recursive: bool = False) -> tuple[list[Path], int]:
    """Collect unique .gif paths from files and directories, returning (gif_paths, skipped_non_gif_count)."""
    seen: set[str] = set()
    collected: list[Path] = []
    skipped = 0

    for item in inputs:
        p = Path(item)
        if p.is_file():
            if p.suffix.lower() == ".gif":
                key = _norm_key(p)
                if key not in seen:
                    seen.add(key)
                    collected.append(p)
            else:
                skipped += 1
        elif p.is_dir():
            iterator = p.rglob("*") if recursive else p.iterdir()
            dir_gifs = sorted(
                (f for f in iterator if f.is_file() and f.suffix.lower() == ".gif"),
                key=lambda x: str(x).lower(),
            )
            for gif in dir_gifs:
                key = _norm_key(gif)
                if key not in seen:
                    seen.add(key)
                    collected.append(gif)
        else:
            skipped += 1

    return collected, skipped


def plan_batch_outputs(
    sources: Sequence[Path],
    *,
    output_dir: Path | None = None,
    root_dirs: Sequence[Path] = (),
) -> list[tuple[Path, Path]]:
    """Plan (src, dst) pairs for batch conversion, disambiguating collisions when output_dir is given."""
    if output_dir is None:
        return [(src, src.with_suffix(".swf")) for src in sources]

    resolved_roots = [r.resolve() for r in root_dirs]
    claimed: set[str] = set()
    planned: list[tuple[Path, Path]] = []

    for src in sources:
        src_res = src.resolve()
        rel: Path | None = None
        for root in resolved_roots:
            if src_res.is_relative_to(root):
                rel = src_res.relative_to(root)
                break

        if rel is not None:
            candidate = (output_dir / rel).with_suffix(".swf")
        else:
            candidate = output_dir / f"{src.stem}.swf"
        base_stem = candidate.stem
        n = 2
        while _norm_key(candidate) in claimed:
            candidate = candidate.with_name(f"{base_stem}_{n}.swf")
            n += 1

        claimed.add(_norm_key(candidate))
        planned.append((src, candidate))

    return planned


def find_duplicate_outputs(pairs: Sequence[tuple[Path, Path]]) -> dict[Path, list[Path]]:
    """Return mapping of colliding destination paths to their source GIFs."""
    groups: dict[str, tuple[Path, list[Path]]] = {}
    for src, dst in pairs:
        key = _norm_key(dst)
        if key not in groups:
            groups[key] = (dst, [src])
        else:
            groups[key][1].append(src)
    return {dst: srcs for dst, srcs in groups.values() if len(srcs) > 1}
