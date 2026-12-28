"""Pure-Python multi-color background removal, edge cleanup, HQ resize, and auto-crop."""

from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass
from typing import Callable, Sequence


@dataclass(frozen=True)
class BgRemoveConfig:
    enabled: bool = False
    mode: str = "edge"  # "edge" or "global"
    colors: tuple[tuple[int, int, int], ...] = ()
    tolerance: int = 28
    softness: int = 12
    despeckle: bool = False
    auto_crop: bool = False


def parse_hex_color(value: str) -> tuple[int, int, int]:
    """Parse '#RRGGBB' or 'RRGGBB' into an (r, g, b) tuple."""
    s = value.strip().lstrip("#")
    if len(s) != 6:
        raise ValueError(f"Màu hex không hợp lệ: {value!r} (cần RRGGBB)")
    try:
        return int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16)
    except ValueError as exc:
        raise ValueError(f"Màu hex không hợp lệ: {value!r}") from exc


def format_hex_color(rgb: tuple[int, int, int]) -> str:
    """Format an (r, g, b) tuple as '#RRGGBB'."""
    return f"#{rgb[0]:02X}{rgb[1]:02X}{rgb[2]:02X}"


def detect_background_colors(
    width: int,
    height: int,
    rgba: bytes,
    max_colors: int = 4,
) -> tuple[tuple[int, int, int], ...]:
    """Detect up to max_colors dominant opaque RGB clusters along the 1px outer border."""
    if width <= 0 or height <= 0 or len(rgba) < width * height * 4:
        return ((0, 0, 0),)

    counts: Counter[tuple[int, int, int]] = Counter()
    stride = width * 4

    for x in range(width):
        o_top = x * 4
        if rgba[o_top + 3] > 0:
            counts[(rgba[o_top], rgba[o_top + 1], rgba[o_top + 2])] += 1
        if height > 1:
            o_bot = (height - 1) * stride + x * 4
            if rgba[o_bot + 3] > 0:
                counts[(rgba[o_bot], rgba[o_bot + 1], rgba[o_bot + 2])] += 1
    for y in range(1, height - 1):
        row = y * stride
        if rgba[row + 3] > 0:
            counts[(rgba[row], rgba[row + 1], rgba[row + 2])] += 1
        if width > 1:
            o_r = row + (width - 1) * 4
            if rgba[o_r + 3] > 0:
                counts[(rgba[o_r], rgba[o_r + 1], rgba[o_r + 2])] += 1

    if not counts:
        return ((0, 0, 0),)

    total_border = sum(counts.values())
    min_cluster_count = max(1, math.ceil(total_border * 0.08))
    clusters: list[tuple[tuple[int, int, int], int]] = []

    for rgb, cnt in counts.most_common(64):
        r, g, b = rgb
        matched = False
        for idx, (crgb, ccnt) in enumerate(clusters):
            dr = r - crgb[0]
            dg = g - crgb[1]
            db = b - crgb[2]
            if dr * dr + dg * dg + db * db <= 484:  # distance <= 22
                clusters[idx] = (crgb, ccnt + cnt)
                matched = True
                break
        if not matched:
            clusters.append((rgb, cnt))

    clusters.sort(key=lambda item: item[1], reverse=True)
    result = [rgb for rgb, cnt in clusters if cnt >= min_cluster_count][:max_colors]
    if not result:
        result = [clusters[0][0]]
    return tuple(result)


def detect_background_color(width: int, height: int, rgba: bytes) -> tuple[int, int, int]:
    """Return the single primary border background color."""
    return detect_background_colors(width, height, rgba, max_colors=1)[0]


def sample_region_color(
    width: int,
    height: int,
    rgba: bytes,
    cx: int,
    cy: int,
    radius: int = 1,
) -> tuple[int, int, int] | None:
    """Return channel-wise median RGB of opaque pixels in a (2r+1)x(2r+1) region."""
    if width <= 0 or height <= 0 or len(rgba) < width * height * 4:
        return None
    rs: list[int] = []
    gs: list[int] = []
    bs: list[int] = []
    x0 = max(0, cx - radius)
    x1 = min(width - 1, cx + radius)
    y0 = max(0, cy - radius)
    y1 = min(height - 1, cy + radius)
    stride = width * 4

    for y in range(y0, y1 + 1):
        row = y * stride
        for x in range(x0, x1 + 1):
            o = row + x * 4
            if rgba[o + 3] > 0:
                rs.append(rgba[o])
                gs.append(rgba[o + 1])
                bs.append(rgba[o + 2])

    if not rs:
        return None
    rs.sort()
    gs.sort()
    bs.sort()
    mid = len(rs) // 2
    return (rs[mid], gs[mid], bs[mid])


def _defringe_pixel(
    r: int,
    g: int,
    b: int,
    bg_r: int,
    bg_g: int,
    bg_b: int,
    t: float,
) -> tuple[int, int, int]:
    """Remove background color spill on partially transparent edge pixels."""
    denom = t if t > 0.25 else 0.25
    inv = 1.0 - t
    nr = int(round((r - bg_r * inv) / denom))
    ng = int(round((g - bg_g * inv) / denom))
    nb = int(round((b - bg_b * inv) / denom))
    return (
        0 if nr < 0 else (255 if nr > 255 else nr),
        0 if ng < 0 else (255 if ng > 255 else ng),
        0 if nb < 0 else (255 if nb > 255 else nb),
    )


def remove_background_frame(
    width: int,
    height: int,
    rgba: bytes,
    config: BgRemoveConfig,
    *,
    resolved_colors: tuple[tuple[int, int, int], ...] | None = None,
) -> bytes:
    """Remove background colors with optional despeckle and interior RGB bleed."""
    if not config.enabled or width <= 0 or height <= 0:
        return rgba

    mode = config.mode if config.mode in ("edge", "global") else "edge"
    key_colors = (
        resolved_colors
        or config.colors
        or detect_background_colors(width, height, rgba)
    )

    tol = max(0, min(120, config.tolerance))
    soft = max(0, min(60, config.softness))
    outer = tol + soft
    tol2 = tol * tol
    outer2 = outer * outer

    rgb_cache: dict[int, tuple[int, float, int, int, int]] = {}
    cache_get = rgb_cache.get
    sqrt = math.sqrt
    key_list = key_colors

    def classify_rgb(r: int, g: int, b: int) -> tuple[int, float, int, int, int]:
        key = (r << 16) | (g << 8) | b
        cached = cache_get(key)
        if cached is not None:
            return cached

        best_d2 = 1_000_000
        best_bg = key_list[0]
        for bg_r, bg_g, bg_b in key_list:
            dr = r - bg_r
            dg = g - bg_g
            db = b - bg_b
            d2 = dr * dr + dg * dg + db * db
            if d2 < best_d2:
                best_d2 = d2
                best_bg = (bg_r, bg_g, bg_b)

        if best_d2 <= tol2:
            res = (1, 0.0, 0, 0, 0)
        elif soft > 0 and best_d2 < outer2:
            dist = sqrt(best_d2)
            t = (dist - tol) / soft
            nr, ng, nb = _defringe_pixel(r, g, b, best_bg[0], best_bg[1], best_bg[2], t)
            res = (2, t, nr, ng, nb)
        else:
            res = (0, 1.0, r, g, b)
        rgb_cache[key] = res
        return res

    total = width * height
    alpha = bytearray(total)
    out = bytearray(rgba)
    has_semi = False

    if mode == "global":
        for i in range(total):
            o = i * 4
            a = rgba[o + 3]
            if a == 0:
                continue
            r = rgba[o]
            g = rgba[o + 1]
            b = rgba[o + 2]
            key = (r << 16) | (g << 8) | b
            cached = cache_get(key)
            if cached is None:
                cached = classify_rgb(r, g, b)
            cls_id, t, nr, ng, nb = cached
            if cls_id == 1:
                alpha[i] = 0
            elif cls_id == 2:
                na = int(round(a * t))
                if na < 24:
                    alpha[i] = 0
                else:
                    if na > 255:
                        na = 255
                    alpha[i] = na
                    out[o] = nr
                    out[o + 1] = ng
                    out[o + 2] = nb
                    if na < 255:
                        has_semi = True
            else:
                if a < 24:
                    alpha[i] = 0
                else:
                    alpha[i] = a
                    if a < 255:
                        has_semi = True
    else:
        cls = bytearray(total)
        for i in range(total):
            o = i * 4
            if rgba[o + 3] == 0:
                cls[i] = 1
            else:
                r = rgba[o]
                g = rgba[o + 1]
                b = rgba[o + 2]
                key = (r << 16) | (g << 8) | b
                cached = cache_get(key)
                if cached is None:
                    cached = classify_rgb(r, g, b)
                cls[i] = cached[0]

        bg_mask = bytearray(total)
        stack: list[int] = []

        for x in range(width):
            if cls[x] == 1 and not bg_mask[x]:
                stack.append(x)
            if height > 1:
                idx_b = (height - 1) * width + x
                if cls[idx_b] == 1 and not bg_mask[idx_b]:
                    stack.append(idx_b)
        for y in range(1, height - 1):
            idx_l = y * width
            if cls[idx_l] == 1 and not bg_mask[idx_l]:
                stack.append(idx_l)
            if width > 1:
                idx_r = idx_l + width - 1
                if cls[idx_r] == 1 and not bg_mask[idx_r]:
                    stack.append(idx_r)

        while stack:
            seed = stack.pop()
            if bg_mask[seed] or cls[seed] != 1:
                continue
            y = seed // width
            x = seed - y * width
            row = y * width

            lx = x
            while lx > 0 and cls[row + lx - 1] == 1 and not bg_mask[row + lx - 1]:
                lx -= 1
            rx = x
            while rx < width - 1 and cls[row + rx + 1] == 1 and not bg_mask[row + rx + 1]:
                rx += 1

            bg_mask[row + lx : row + rx + 1] = b"\x01" * (rx - lx + 1)

            for ny in (y - 1, y + 1):
                if 0 <= ny < height:
                    nrow = ny * width
                    in_run = False
                    for nx in range(lx, rx + 1):
                        nidx = nrow + nx
                        if cls[nidx] == 1 and not bg_mask[nidx]:
                            if not in_run:
                                stack.append(nidx)
                                in_run = True
                        else:
                            in_run = False

        soft_mask = bytearray(total)
        if soft > 0:
            pass1: list[int] = []
            for i in range(total):
                if cls[i] != 2:
                    continue
                y = i // width
                x = i - y * width
                if (
                    x == 0
                    or x == width - 1
                    or y == 0
                    or y == height - 1
                    or (x > 0 and bg_mask[i - 1])
                    or (x < width - 1 and bg_mask[i + 1])
                    or (y > 0 and bg_mask[i - width])
                    or (y < height - 1 and bg_mask[i + width])
                ):
                    soft_mask[i] = 1
                    pass1.append(i)
            for i in pass1:
                y = i // width
                x = i - y * width
                for nidx in (
                    i - 1 if x > 0 else -1,
                    i + 1 if x < width - 1 else -1,
                    i - width if y > 0 else -1,
                    i + width if y < height - 1 else -1,
                ):
                    if nidx >= 0 and cls[nidx] == 2 and not soft_mask[nidx]:
                        soft_mask[nidx] = 1

        for i in range(total):
            o = i * 4
            a = rgba[o + 3]
            if bg_mask[i] or a < 24:
                alpha[i] = 0
            elif soft_mask[i]:
                _, t, nr, ng, nb = classify_rgb(rgba[o], rgba[o + 1], rgba[o + 2])
                na = int(round(a * t))
                if na < 24:
                    alpha[i] = 0
                else:
                    if na > 255:
                        na = 255
                    alpha[i] = na
                    out[o] = nr
                    out[o + 1] = ng
                    out[o + 2] = nb
                    if na < 255:
                        has_semi = True
            else:
                alpha[i] = a
                if a < 255:
                    has_semi = True

    # 1. Despeckle isolated 1px foreground dust specks
    if config.despeckle and width > 2 and height > 2:
        nxt = bytearray(alpha)
        for y in range(1, height - 1):
            row = y * width
            for x in range(1, width - 1):
                idx = row + x
                if alpha[idx] == 0:
                    continue
                neighbors = (
                    (alpha[idx - width - 1] > 0)
                    + (alpha[idx - width] > 0)
                    + (alpha[idx - width + 1] > 0)
                    + (alpha[idx - 1] > 0)
                    + (alpha[idx + 1] > 0)
                    + (alpha[idx + width - 1] > 0)
                    + (alpha[idx + width] > 0)
                    + (alpha[idx + width + 1] > 0)
                )
                if neighbors <= 1:
                    nxt[idx] = 0
        alpha = nxt

    # 2. Zero transparent pixels + optional interior RGB bleed on semi-transparent boundary pixels
    if has_semi:
        for y in range(height):
            row = y * width
            for x in range(width):
                idx = row + x
                o = idx * 4
                a = alpha[idx]
                if a == 0:
                    out[o] = 0
                    out[o + 1] = 0
                    out[o + 2] = 0
                    out[o + 3] = 0
                elif a < 255:
                    sr = sg = sb = cnt = 0
                    for ny in range(max(0, y - 1), min(height, y + 2)):
                        nrow = ny * width
                        for nx in range(max(0, x - 1), min(width, x + 2)):
                            nidx = nrow + nx
                            if alpha[nidx] == 255:
                                no = nidx * 4
                                sr += out[no]
                                sg += out[no + 1]
                                sb += out[no + 2]
                                cnt += 1
                    if cnt > 0:
                        out[o] = sr // cnt
                        out[o + 1] = sg // cnt
                        out[o + 2] = sb // cnt
                    out[o + 3] = a
                else:
                    out[o + 3] = 255
    else:
        for i in range(total):
            o = i * 4
            if alpha[i] == 0:
                out[o] = 0
                out[o + 1] = 0
                out[o + 2] = 0
                out[o + 3] = 0
            else:
                out[o + 3] = 255

    return bytes(out)


def compute_target_size(
    src_w: int,
    src_h: int,
    req_w: int | None,
    req_h: int | None,
) -> tuple[int, int]:
    """Resolve target (width, height), preserving aspect ratio if only one side is specified."""
    if src_w <= 0 or src_h <= 0:
        raise ValueError(f"Kích thước nguồn không hợp lệ: {src_w}x{src_h}")
    if req_w is None and req_h is None:
        return src_w, src_h
    if req_w is not None and req_w <= 0:
        raise ValueError(f"Chiều rộng mục tiêu không hợp lệ: {req_w}")
    if req_h is not None and req_h <= 0:
        raise ValueError(f"Chiều cao mục tiêu không hợp lệ: {req_h}")
    if req_w is not None and req_h is not None:
        return req_w, req_h
    if req_w is not None:
        return req_w, max(1, int(round(src_h * (req_w / src_w))))
    assert req_h is not None
    return max(1, int(round(src_w * (req_h / src_h)))), req_h


def resize_rgba_hq(
    rgba: bytes,
    src_w: int,
    src_h: int,
    dst_w: int,
    dst_h: int,
) -> bytes:
    """Bilinear resize in premultiplied-alpha space to prevent dark fringes on transparent edges."""
    if src_w == dst_w and src_h == dst_h:
        return rgba
    if src_w <= 0 or src_h <= 0 or dst_w <= 0 or dst_h <= 0:
        raise ValueError(f"Kích thước resize không hợp lệ: {src_w}x{src_h} -> {dst_w}x{dst_h}")

    x_samples: list[tuple[int, int, float]] = []
    scale_x = src_w / dst_w
    for dx in range(dst_w):
        fx = (dx + 0.5) * scale_x - 0.5
        if fx < 0.0:
            fx = 0.0
        elif fx > src_w - 1:
            fx = float(src_w - 1)
        x0 = int(fx)
        x1 = x0 + 1 if x0 + 1 < src_w else x0
        x_samples.append((x0 * 4, x1 * 4, fx - x0))

    y_samples: list[tuple[int, int, float]] = []
    scale_y = src_h / dst_h
    src_stride = src_w * 4
    for dy in range(dst_h):
        fy = (dy + 0.5) * scale_y - 0.5
        if fy < 0.0:
            fy = 0.0
        elif fy > src_h - 1:
            fy = float(src_h - 1)
        y0 = int(fy)
        y1 = y0 + 1 if y0 + 1 < src_h else y0
        y_samples.append((y0 * src_stride, y1 * src_stride, fy - y0))

    out = bytearray(dst_w * dst_h * 4)
    dst_pos = 0
    for r0, r1, wy in y_samples:
        wy0 = 1.0 - wy
        for c0, c1, wx in x_samples:
            wx0 = 1.0 - wx
            w00 = wy0 * wx0
            w01 = wy0 * wx
            w10 = wy * wx0
            w11 = wy * wx

            o00 = r0 + c0
            o01 = r0 + c1
            o10 = r1 + c0
            o11 = r1 + c1

            a00 = rgba[o00 + 3]
            a01 = rgba[o01 + 3]
            a10 = rgba[o10 + 3]
            a11 = rgba[o11 + 3]

            a_f = a00 * w00 + a01 * w01 + a10 * w10 + a11 * w11
            a_i = int(round(a_f))
            if a_i <= 0:
                dst_pos += 4
                continue

            pr = (rgba[o00] * a00) * w00 + (rgba[o01] * a01) * w01 + (rgba[o10] * a10) * w10 + (rgba[o11] * a11) * w11
            pg = (rgba[o00 + 1] * a00) * w00 + (rgba[o01 + 1] * a01) * w01 + (rgba[o10 + 1] * a10) * w10 + (rgba[o11 + 1] * a11) * w11
            pb = (rgba[o00 + 2] * a00) * w00 + (rgba[o01 + 2] * a01) * w01 + (rgba[o10 + 2] * a10) * w10 + (rgba[o11 + 2] * a11) * w11

            r_i = int(round(pr / a_f))
            g_i = int(round(pg / a_f))
            b_i = int(round(pb / a_f))
            out[dst_pos] = 255 if r_i > 255 else (0 if r_i < 0 else r_i)
            out[dst_pos + 1] = 255 if g_i > 255 else (0 if g_i < 0 else g_i)
            out[dst_pos + 2] = 255 if b_i > 255 else (0 if b_i < 0 else b_i)
            out[dst_pos + 3] = 255 if a_i > 255 else a_i
            dst_pos += 4

    return bytes(out)


def compute_content_bbox(
    width: int,
    height: int,
    frames: Sequence[tuple[bytes, float]],
) -> tuple[int, int, int, int]:
    """Compute shared union bounding box (x0, y0, x1, y1) inclusive of non-transparent pixels."""
    min_x = width
    min_y = height
    max_x = -1
    max_y = -1
    stride = width * 4

    for rgba, _ in frames:
        for y in range(height):
            row = y * stride
            for x in range(width):
                if rgba[row + x * 4 + 3] > 0:
                    if x < min_x:
                        min_x = x
                    if x > max_x:
                        max_x = x
                    if y < min_y:
                        min_y = y
                    if y > max_y:
                        max_y = y

    if max_x < min_x or max_y < min_y:
        return (0, 0, width - 1, height - 1)
    return (min_x, min_y, max_x, max_y)


def crop_transparent_frames(
    width: int,
    height: int,
    frames: Sequence[tuple[bytes, float]],
) -> tuple[int, int, list[tuple[bytes, float]]]:
    """Crop all frames to the shared union bounding box of non-transparent pixels."""
    if not frames or width <= 0 or height <= 0:
        return width, height, list(frames)

    min_x, min_y, max_x, max_y = compute_content_bbox(width, height, frames)
    if min_x == 0 and min_y == 0 and max_x == width - 1 and max_y == height - 1:
        return width, height, list(frames)

    stride = width * 4
    new_w = max_x - min_x + 1
    new_h = max_y - min_y + 1
    row_bytes = new_w * 4
    x_off = min_x * 4
    cropped: list[tuple[bytes, float]] = []

    for rgba, delay in frames:
        buf = bytearray(new_w * new_h * 4)
        for dy in range(new_h):
            src_start = (min_y + dy) * stride + x_off
            dst_start = dy * row_bytes
            buf[dst_start : dst_start + row_bytes] = rgba[src_start : src_start + row_bytes]
        cropped.append((bytes(buf), delay))

    return new_w, new_h, cropped


def process_frames(
    width: int,
    height: int,
    frames: Sequence[tuple[bytes, float]],
    config: BgRemoveConfig,
    *,
    frame_cb: Callable[[int, int], None] | None = None,
    cancel_check: Callable[[], bool] | None = None,
) -> tuple[int, int, list[tuple[bytes, float]]]:
    """Apply multi-color background removal and optional auto-crop across GIF frames."""
    if not frames or (not config.enabled and not config.auto_crop):
        return width, height, list(frames)

    out_frames: list[tuple[bytes, float]]
    if config.enabled:
        resolved = config.colors or detect_background_colors(width, height, frames[0][0])
        unique_total = len({rgba for rgba, _ in frames})
        cache: dict[bytes, bytes] = {}
        out_frames = []
        done_unique = 0
        for rgba, delay in frames:
            if cancel_check is not None and cancel_check():
                raise InterruptedError("Cancelled")
            cleaned = cache.get(rgba)
            if cleaned is None:
                cleaned = remove_background_frame(width, height, rgba, config, resolved_colors=resolved)
                cache[rgba] = cleaned
                done_unique += 1
                if frame_cb is not None:
                    frame_cb(done_unique, unique_total)
            out_frames.append((cleaned, delay))
    else:
        out_frames = list(frames)

    if config.auto_crop:
        return crop_transparent_frames(width, height, out_frames)
    return width, height, out_frames
