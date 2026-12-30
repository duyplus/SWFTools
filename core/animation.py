"""Deterministic, transparent title effects rendered locally with Pillow."""

from __future__ import annotations

import io
import math
import os
import random
import tempfile
from pathlib import Path
from typing import Callable

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps

from core.bgremove import BgRemoveConfig, process_frames
from core.gif2swf import build_swf

EXTRA_EFFECTS = (
    ("fire", "Lửa viền"),
    ("lightning", "Viền tia điện"),
    ("magic_ring", "Vòng phép"),
    ("stars", "Sao lấp lánh"),
    ("hearts", "Trái tim bay"),
    ("snow", "Tuyết rơi"),
    ("rays", "Tia sáng"),
    ("rainbow", "Viền cầu vồng"),
    ("ripple", "Sóng năng lượng"),
    ("orbit", "Hạt quỹ đạo"),
    ("comet", "Sao băng"),
    ("bubbles", "Bong bóng"),
    ("petals", "Cánh hoa bay"),
    ("leaves", "Lá rơi"),
    ("confetti", "Pháo giấy"),
    ("smoke", "Khói sương"),
    ("plasma", "Viền plasma"),
    ("ice_shards", "Mảnh băng"),
    ("butterflies", "Bướm bay"),
    ("fireworks", "Pháo hoa"),
    ("diamonds", "Tinh thể xoay"),
    ("gears", "Bánh răng phép"),
    ("vortex", "Lốc xoáy"),
    ("runes", "Cổ tự xoay"),
    ("feathers", "Lông vũ bay"),
    ("rain", "Mưa ánh sáng"),
    ("crown", "Vương miện sáng"),
    ("wings", "Cánh năng lượng"),
    ("lotus", "Sen ánh sáng"),
    ("chain", "Dây xích sáng"),
    ("portals", "Cổng không gian"),
    ("magic_grid", "Lưới ma thuật"),
    ("constellation", "Chòm sao"),
    ("saturn", "Vành đai hành tinh"),
    ("crescent", "Trăng lưỡi liềm"),
    ("lanterns", "Đèn lồng bay"),
    ("snowflakes", "Hoa tuyết xoay"),
    ("swords", "Kiếm giao nhau"),
    ("hexagons", "Lục giác nổi"),
    ("fan", "Quạt ánh sáng"),
    ("peacock", "Đuôi công"),
    ("hourglass", "Đồng hồ cát"),
    ("dreamcatcher", "Bùa bắt giấc mơ"),
    ("beads", "Chuỗi ngọc sáng"),
    ("paper_planes", "Máy bay giấy"),
    ("dragon_scales", "Vảy rồng"),
    ("neon_pulse", "Viền neon nhịp"),
    ("golden_dust", "Bụi vàng bay"),
    ("shock_burst", "Bùng nổ sáng"),
    ("spirit_flames", "Lửa linh hồn"),
    ("phoenix_plume", "Lông phượng hoàng"),
    ("diamond_frame", "Viền kim cương"),
    ("flame_trails", "Vệt lửa bay"),
    ("starlight_fall", "Thác sao rơi"),
    ("gem_sparkles", "Ngọc lấp lánh"),
    ("energy_blades", "Lưỡi kiếm khí"),
    ("sparkle_ring", "Vòng sao xoay"),
)

MOTION_EFFECTS = (
    ("float", "Lơ lửng"),
    ("pulse", "Nhịp thở"),
    ("sway", "Lắc lư"),
    ("shake", "Rung nhẹ"),
    ("squash", "Đàn hồi"),
    ("wave", "Gợn sóng"),
    ("bounce", "Nảy nhịp"),
    ("tilt", "Nghiêng trượt"),
)


def _apply_motion_effects(
    frame: Image.Image, phase: float, selected_motion: set[str], pad: int,
) -> Image.Image:
    """Apply periodic motion and deformation transforms around the frame center."""
    if not selected_motion:
        return frame
    width, height = frame.size
    angle = phase * math.tau
    scale_x = 1.0
    scale_y = 1.0
    rotate_deg = 0.0
    dx = 0.0
    dy = 0.0

    if "float" in selected_motion:
        dy += math.sin(angle) * max(2.0, min(pad * 0.42, height * 0.055))
    if "pulse" in selected_motion:
        scale = 1.0 + 0.048 * math.sin(angle)
        scale_x *= scale
        scale_y *= scale
    if "sway" in selected_motion:
        rotate_deg += math.sin(angle) * 3.2
    if "shake" in selected_motion:
        amp = max(1.5, min(pad * 0.22, width * 0.02))
        dx += math.sin(angle * 4.0) * amp
        dy += math.cos(angle * 3.0) * amp * 0.55
    if "squash" in selected_motion:
        stretch = 0.06 * math.sin(angle * 2.0)
        scale_x *= 1.0 + stretch
        scale_y *= 1.0 - stretch
    if "bounce" in selected_motion:
        hop = abs(math.sin(angle))
        dy -= hop * max(3.0, min(pad * 0.55, height * 0.075))
        impact = max(0.0, 1.0 - hop * 3.0)
        scale_x *= 1.0 + 0.045 * impact
        scale_y *= 1.0 - 0.045 * impact

    out = frame
    if "tilt" in selected_motion:
        skew = math.sin(angle) * 0.075
        out = out.transform(
            (width, height),
            Image.Transform.AFFINE,
            (1.0, skew, -skew * height / 2.0, 0.0, 1.0, 0.0),
            resample=Image.Resampling.BICUBIC,
        )
    if "wave" in selected_motion:
        amp_w = max(1.5, min(pad * 0.24, width * 0.025))
        waved = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        step = 2
        for y in range(0, height, step):
            shift = round(math.sin(angle + y * 0.085) * amp_w)
            band = out.crop((0, y, width, min(height, y + step)))
            waved.paste(band, (shift, y))
        out = waved

    if scale_x != 1.0 or scale_y != 1.0:
        nw = max(1, round(width * scale_x))
        nh = max(1, round(height * scale_y))
        scaled = out.resize((nw, nh), Image.Resampling.BICUBIC)
        canvas = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        canvas.paste(scaled, ((width - nw) // 2, (height - nh) // 2))
        out = canvas

    if rotate_deg != 0.0:
        out = out.rotate(rotate_deg, resample=Image.Resampling.BICUBIC, expand=False)

    if dx != 0.0 or dy != 0.0:
        shifted = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        shifted.paste(out, (round(dx), round(dy)))
        out = shifted

    return out


# Keep this render group separate to bound compiler optimization time.
def _draw_ornament_effects(
    layer: Image.Image, pad: int, color: tuple[int, int, int], phase: float, selected: set[str],
) -> None:
    width, height = layer.size
    cx, cy = width / 2, height / 2
    rx, ry = cx - pad * 0.55, cy - pad * 0.55
    angle = phase * math.tau
    draw = ImageDraw.Draw(layer)
    bright = tuple(round(channel * 0.3 + 255 * 0.7) for channel in color)
    if "runes" in selected:
        for index in range(11):
            theta = angle + index * math.tau / 11
            px, py = cx+rx*0.97*math.cos(theta), cy+ry*0.97*math.sin(theta)
            glyph = [(-2, -4), (-2, 4), (2, 1), (-2, -1), (2, -4)]
            if index % 2:
                glyph = [(-x, y) for x, y in glyph]
            points = [(px+x*math.cos(theta)-y*math.sin(theta),
                       py+x*math.sin(theta)+y*math.cos(theta)) for x, y in glyph]
            draw.line(points, fill=(*(bright if index % 3 == 0 else color), 220), width=1)
    if "feathers" in selected:
        for index in range(8):
            progress = (phase + index / 8) % 1
            px = pad*0.9 + (width-pad*1.8)*((index*0.618+0.3) % 1)
            if index % 2 == 0:
                px = pad*0.65 if index % 4 == 0 else width-pad*0.65
            px += pad*0.12*math.sin(progress*math.tau+index)
            py = pad*0.9 + progress*(height-pad*1.8)
            rotation = 0.5*math.sin(angle+index)
            opacity = round(220*math.sin(math.pi*progress)**2)
            draw.line([(px+6*math.sin(rotation), py-6*math.cos(rotation)),
                       (px-6*math.sin(rotation), py+6*math.cos(rotation))],
                      fill=(*bright, opacity), width=1)
            for side in (-1, 1):
                for barb in range(4):
                    y = -4 + barb*2.5
                    segment = ((0, y+2), (side*(3.5-abs(y)*0.3), y-1))
                    points = [(px+x*math.cos(rotation)-y*math.sin(rotation),
                               py+x*math.sin(rotation)+y*math.cos(rotation)) for x, y in segment]
                    draw.line(points, fill=(*bright, opacity), width=1)
    if "rain" in selected:
        for index in range(18):
            progress = (phase*2 + index/18) % 1
            px = pad*0.85 + (width-pad*1.7)*((index*0.618+0.1) % 1)
            py = pad*0.75 + progress*(height-pad*1.5)
            opacity = round(215*math.sin(math.pi*progress)**2)
            draw.line([(px, py), (px-3, py+8)], fill=(*color, opacity), width=1)
            draw.line([(px-2.3, py+6), (px-3, py+8)], fill=(*bright, opacity), width=2)
    if "crown" in selected:
        reach = min(rx*0.6, pad*1.5)
        base_y = pad + math.sin(angle)
        depth = pad*(0.58+0.07*math.sin(angle))
        points = [(cx-reach, base_y), (cx-reach, base_y-depth*0.7),
                  (cx-reach*0.45, base_y-depth*0.35), (cx, base_y-depth),
                  (cx+reach*0.45, base_y-depth*0.35), (cx+reach, base_y-depth*0.7),
                  (cx+reach, base_y)]
        draw.polygon(points, fill=(*color, round(100+25*math.sin(angle))))
        draw.line(points+[points[0]], fill=(*bright, round(210+35*math.sin(angle))), width=2)
        for index, (px, py) in enumerate((points[1], points[3], points[5])):
            radius = 1.5 + 0.5*math.sin(angle+index*2)
            draw.ellipse((px-radius, py-radius, px+radius, py+radius), fill=(*bright, 240))
    if "wings" in selected:
        flap = 0.85 + 0.15*math.sin(angle)
        for side in (-1, 1):
            root_x, root_y = cx+side*rx*0.25, cy+ry*0.4
            for index in range(6):
                px = cx + side*rx*(0.96-index*0.045)
                py = cy - ry*(0.9-index*0.19)*flap
                points = [(root_x, root_y), (px, py),
                          (px-side*pad*0.16, py+pad*0.12), (root_x, root_y+2)]
                draw.polygon(points, fill=(*color, 95+index*12))
                draw.line([points[0], points[1], points[2]], fill=(*bright, 210), width=1)
    if "lotus" in selected:
        base_y = height-pad*0.55
        for index in range(7):
            theta = -math.pi*0.85 + index*math.pi*0.7/6 + 0.08*math.sin(angle)
            reach = min(pad*0.75, rx*0.55)*(0.85+0.15*math.sin(angle+index*0.45))
            dx, dy = math.cos(theta)*reach*1.5, math.sin(theta)*reach
            half_width = reach*0.22
            points = [(cx, base_y), (cx+dx*0.5-dy/reach*half_width, base_y+dy*0.5+dx/reach*half_width),
                      (cx+dx, base_y+dy), (cx+dx*0.5+dy/reach*half_width, base_y+dy*0.5-dx/reach*half_width)]
            draw.polygon(points, fill=(*color, 125))
            draw.line(points+[points[0]], fill=(*bright, 210), width=1)
    if "chain" in selected:
        for index in range(17):
            theta = angle + index*math.tau/17
            px, py = cx+rx*0.97*math.cos(theta), cy+ry*0.97*math.sin(theta)
            tilt = 0.9 + 1.2*abs(math.sin(angle+index))
            points = []
            for step in range(17):
                t = step*math.tau/16
                x, y = 4.4*math.cos(t), tilt*math.sin(t)
                points.append((px-x*math.sin(theta)-y*math.cos(theta),
                               py+x*math.cos(theta)-y*math.sin(theta)))
            draw.line(points, fill=(*(bright if index % 3 == 0 else color), 220), width=1)
    if "portals" in selected:
        portal_rx = max(4.0, min(pad * 0.34, rx * 0.22)) * (0.9 + 0.1 * math.sin(angle))
        portal_ry = max(8.0, ry * 0.86)
        for side in (-1, 1):
            px = cx + side * rx * 0.86
            # Outer soft rift glow + inner vortex rings
            draw.ellipse((px - portal_rx * 1.18, cy - portal_ry * 1.06, px + portal_rx * 1.18, cy + portal_ry * 1.06),
                         fill=(*color, 38), outline=(*color, 95), width=2)
            draw.ellipse((px - portal_rx * 0.88, cy - portal_ry * 0.88, px + portal_rx * 0.88, cy + portal_ry * 0.88),
                         fill=(*color, 55), outline=(*bright, 140), width=1)
            for arm in range(3):
                pts = []
                for step in range(22):
                    t = step / 21
                    th = side * angle * 2 + arm * math.tau / 3 - t * 2.1
                    sc = 0.32 + 0.72 * t
                    pts.append((px + portal_rx * sc * math.cos(th), cy + portal_ry * sc * math.sin(th)))
                draw.line(pts, fill=(*color, 155), width=3)
                draw.line(pts, fill=(*bright, 240), width=1)
            # Orbiting energy sparks along rim
            for sp in range(5):
                th = side * angle + sp * math.tau / 5
                sx = px + portal_rx * 1.08 * math.cos(th)
                sy = cy + portal_ry * 1.02 * math.sin(th)
                draw.ellipse((sx - 1.6, sy - 1.6, sx + 1.6, sy + 1.6), fill=(*bright, 245))
    if "phoenix_plume" in selected:
        for side in (-1, 1):
            base_x = cx + side * rx * 0.25
            base_y = cy + ry * 0.55
            for i in range(5):
                sway = 0.08 * math.sin(angle + i * 0.55 + side)
                span_x = rx * (0.68 + i * 0.075)
                span_y = ry * (0.88 - i * 0.16 + sway)
                pts = []
                for step in range(13):
                    t = step / 12
                    px = base_x + side * span_x * (t ** 0.85)
                    py = base_y - span_y * math.sin(t * math.pi * 0.68)
                    pts.append((px, py))
                op = round(140 + 75 * (0.5 + 0.5 * math.sin(angle * 2 - i * 0.7)))
                draw.line(pts, fill=(*color, op // 2), width=5)
                draw.line(pts, fill=(*bright, op), width=2)
                tx, ty = pts[-1]
                draw.ellipse((tx - 2.2, ty - 2.2, tx + 2.2, ty + 2.2), fill=(*bright, op))
    if "magic_grid" in selected:
        for index in range(9):
            offset = -1 + index/4
            draw.line([(cx+rx*0.4*offset, cy+ry*0.45), (cx+rx*0.95*offset, cy+ry*0.98)],
                      fill=(*color, 90), width=1)
        for index in range(7):
            progress = (phase + index/7) % 1
            reach = rx*(0.4+0.55*progress)
            py = cy+ry*(0.45+0.53*progress)
            draw.line([(cx-reach, py), (cx+reach, py)],
                      fill=(*bright, round(220*math.sin(math.pi*progress)**2)), width=1)


def _draw_fantasy_effects(
    layer: Image.Image, pad: int, color: tuple[int, int, int], phase: float, selected: set[str],
) -> None:
    width, height = layer.size
    cx, cy = width / 2, height / 2
    rx, ry = cx - pad * 0.55, cy - pad * 0.55
    angle = phase * math.tau
    draw = ImageDraw.Draw(layer)
    bright = tuple(round(channel * 0.3 + 255 * 0.7) for channel in color)
    if "constellation" in selected:
        for side in (-1, 1):
            points = []
            for index in range(7):
                px = pad*0.85 + (width-pad*1.7)*index/6
                py = cy + side*ry*(0.76+0.15*math.sin(index*1.7+0.3*math.sin(angle)))
                points.append((px, py))
            draw.line(points, fill=(*color, 105), width=1)
            for index, (px, py) in enumerate(points):
                pulse = 0.5+0.5*math.sin(angle+index*1.4)
                radius = 1+1.3*pulse
                draw.ellipse((px-radius, py-radius, px+radius, py+radius),
                             fill=(*bright, round(125+130*pulse)))
    if "saturn" in selected:
        points = []
        for step in range(97):
            theta = step*math.tau/96
            points.append((cx+rx*0.94*math.cos(theta),
                           cy+ry*(0.68*math.sin(theta)+0.22*math.cos(theta)*math.sin(angle))))
        draw.line(points, fill=(*color, 95), width=4)
        draw.line(points, fill=(*bright, 200), width=1)
        px = cx+rx*0.94*math.cos(angle)
        py = cy+ry*(0.68*math.sin(angle)+0.22*math.cos(angle)*math.sin(angle))
        radius = min(pad*0.22, 5.5)
        draw.ellipse((px-radius, py-radius, px+radius, py+radius), fill=(*color, 220))
        draw.line([(px-radius*0.6, py-radius*0.3), (px+radius*0.5, py-radius*0.5)],
                  fill=(*bright, 245), width=2)
    if "crescent" in selected:
        px, py = cx+rx*0.35*math.sin(angle), pad*0.67+math.cos(angle)
        radius = min(pad*0.34, ry*0.32)
        points = []
        for step in range(25):
            theta = -math.pi/2+step*math.pi/24
            points.append((px-radius*math.cos(theta), py+radius*math.sin(theta)))
        for step in range(25):
            theta = math.pi/2-step*math.pi/24
            points.append((px-radius*0.25*math.cos(theta), py+radius*math.sin(theta)))
        draw.polygon(points, fill=(*bright, 225))
        draw.line(points+[points[0]], fill=(*color, 245), width=1)
    if "lanterns" in selected:
        for index in range(6):
            progress = (phase+index/6) % 1
            px = pad*0.65 if index % 2 == 0 else width-pad*0.65
            px += pad*0.08*math.sin(angle+index)
            py = height-pad*0.9-progress*(height-pad*1.8)
            opacity = round(225*math.sin(math.pi*progress)**2)
            draw.ellipse((px-4, py-5, px+4, py+5), fill=(*color, opacity))
            draw.line([(px, py-4), (px, py+4)], fill=(*bright, opacity), width=1)
            for side in (-1, 1):
                draw.line([(px-3, py+side*5), (px+3, py+side*5)], fill=(*bright, opacity), width=1)
            draw.line([(px, py+5), (px+math.sin(angle+index), py+9)], fill=(*color, opacity), width=1)
    if "snowflakes" in selected:
        for index in range(8):
            theta = index*math.tau/8+0.1*math.sin(angle)
            px, py = cx+rx*0.94*math.cos(theta), cy+ry*0.94*math.sin(theta)
            reach = min(pad*0.25, 4.5)
            for arm in range(6):
                direction = angle+index+arm*math.tau/6
                dx, dy = math.cos(direction), math.sin(direction)
                draw.line([(px, py), (px+reach*dx, py+reach*dy)], fill=(*bright, 220), width=1)
                for side in (-1, 1):
                    branch = direction+side*0.8
                    draw.line([(px+reach*0.5*dx, py+reach*0.5*dy),
                               (px+reach*0.5*dx+reach*0.4*math.cos(branch),
                                py+reach*0.5*dy+reach*0.4*math.sin(branch))], fill=(*color, 210), width=1)
    if "swords" in selected:
        for side in (-1, 1):
            bx, by = cx+side*rx*0.34, cy+ry*0.62
            tx, ty = cx-side*rx*0.84, cy-ry*(0.76+0.06*math.sin(angle))
            dx, dy = tx-bx, ty-by
            length = (dx*dx+dy*dy)**0.5
            nx, ny = -dy/length, dx/length
            half_width = min(4, pad*0.12)
            points = [(bx-nx*half_width, by-ny*half_width), (tx, ty),
                      (bx+nx*half_width, by+ny*half_width)]
            draw.polygon(points, fill=(*color, 110))
            draw.line(points+[points[0]], fill=(*bright, round(200+45*math.sin(angle+side))), width=1)
            draw.line([(bx-nx*pad*0.24, by-ny*pad*0.24),
                       (bx+nx*pad*0.24, by+ny*pad*0.24)], fill=(*color, 235), width=2)
            draw.line([(bx, by), (bx-dx/length*pad*0.28, by-dy/length*pad*0.28)],
                      fill=(*bright, 220), width=2)
    if "diamond_frame" in selected:
        # Crisp double beveled diamond frame with gleaming corner jewels
        cut = min(pad * 0.55, ry * 0.42)
        ox0, oy0, ox1, oy1 = cx - rx * 0.96, cy - ry * 0.94, cx + rx * 0.96, cy + ry * 0.94
        outer = [
            (ox0 + cut, oy0), (ox1 - cut, oy0), (ox1, oy0 + cut), (ox1, oy1 - cut),
            (ox1 - cut, oy1), (ox0 + cut, oy1), (ox0, oy1 - cut), (ox0, oy0 + cut),
        ]
        ic = cut * 0.7
        inner = [
            (ox0 + ic + 4, oy0 + 4), (ox1 - ic - 4, oy0 + 4), (ox1 - 4, oy0 + ic + 4), (ox1 - 4, oy1 - ic - 4),
            (ox1 - ic - 4, oy1 - 4), (ox0 + ic + 4, oy1 - 4), (ox0 + 4, oy1 - ic - 4), (ox0 + 4, oy0 + ic + 4),
        ]
        draw.line(outer + [outer[0]], fill=(*color, 130), width=3)
        draw.line(outer + [outer[0]], fill=(*bright, round(195 + 45 * math.sin(angle))), width=1)
        draw.line(inner + [inner[0]], fill=(*color, 90), width=1)
        for idx, (jx, jy) in enumerate(((ox0 + cut * 0.5, oy0 + cut * 0.5), (ox1 - cut * 0.5, oy0 + cut * 0.5),
                                        (ox1 - cut * 0.5, oy1 - cut * 0.5), (ox0 + cut * 0.5, oy1 - cut * 0.5))):
            pulse = 0.5 + 0.5 * math.sin(angle * 2 + idx * 1.6)
            r = 2.6 + 2.4 * pulse
            draw.polygon([(jx, jy - r), (jx + r, jy), (jx, jy + r), (jx - r, jy)], fill=(*bright, round(140 + 115 * pulse)))
            draw.line([(jx - r * 1.6, jy), (jx + r * 1.6, jy)], fill=(*bright, round(190 * pulse)), width=1)
            draw.line([(jx, jy - r * 1.6), (jx, jy + r * 1.6)], fill=(*bright, round(190 * pulse)), width=1)
    if "flame_trails" in selected:
        for side in (-1, 1):
            base_phase = (phase + (0.5 if side == -1 else 0.0)) % 1.0
            for step in range(30, -1, -1):
                u = (base_phase - step * 0.022) % 1.0
                t = 1 - step / 31
                px = pad * 0.65 + (width - pad * 1.3) * (u if side == 1 else 1 - u)
                py = cy + side * ry * (0.82 + 0.14 * math.sin(u * math.tau + angle))
                op = round(235 * (t ** 1.7) * math.sin(math.pi * u) ** 0.55)
                r = 0.8 + 3.6 * (t ** 1.3)
                draw.ellipse((px - r, py - r, px + r, py + r), fill=(*(bright if step < 5 else color), op))
            hx = pad * 0.65 + (width - pad * 1.3) * (base_phase if side == 1 else 1 - base_phase)
            hy = cy + side * ry * (0.82 + 0.14 * math.sin(base_phase * math.tau + angle))
            hop = round(250 * math.sin(math.pi * base_phase) ** 0.55)
            draw.ellipse((hx - 3.8, hy - 3.8, hx + 3.8, hy + 3.8), fill=(*bright, hop))
    if "hexagons" in selected:
        for index in range(10):
            progress = (phase+index/10) % 1
            px = pad*0.75+(width-pad*1.5)*((index*0.618+0.15) % 1)
            if index % 3 == 0:
                px = pad*0.65 if index % 2 else width-pad*0.65
            py = height-pad*0.85-progress*(height-pad*1.7)
            radius = 3+(index % 3)*0.8
            opacity = round(215*math.sin(math.pi*progress)**2)
            points = [(px+radius*math.cos(angle+index+step*math.tau/6),
                       py+radius*math.sin(angle+index+step*math.tau/6)) for step in range(6)]
            draw.line(points+[points[0]], fill=(*color, opacity), width=1)
            draw.line(points[:3], fill=(*bright, opacity), width=1)
    if "starlight_fall" in selected:
        for index in range(18):
            prog = (phase + (index * 0.37) % 1.0) % 1.0
            px = pad * 0.7 + (width - pad * 1.4) * ((index * 0.618 + 0.12) % 1.0)
            head_y = pad * 0.4 + prog * (height - pad * 0.8)
            tail_len = max(8.0, pad * (0.45 + 0.25 * (index % 3)))
            op = round(235 * math.sin(math.pi * prog) ** 1.4)
            draw.line([(px, max(2.0, head_y - tail_len)), (px, head_y)], fill=(*color, op // 2), width=2)
            draw.line([(px, max(2.0, head_y - tail_len * 0.45)), (px, head_y)], fill=(*bright, op), width=1)
            r = 2.6 + (index % 2) * 1.2
            draw.polygon([(px, head_y - r), (px + r * 0.28, head_y - r * 0.28),
                          (px + r, head_y), (px + r * 0.28, head_y + r * 0.28),
                          (px, head_y + r), (px - r * 0.28, head_y + r * 0.28),
                          (px - r, head_y), (px - r * 0.28, head_y - r * 0.28)],
                         fill=(*bright, op))


def _draw_enchanted_effects(
    layer: Image.Image, pad: int, color: tuple[int, int, int], phase: float, selected: set[str],
) -> None:
    width, height = layer.size
    cx, cy = width / 2, height / 2
    rx, ry = cx - pad * 0.55, cy - pad * 0.55
    phase %= 1
    angle = phase * math.tau
    draw = ImageDraw.Draw(layer)
    bright = tuple(round(channel * 0.3 + 255 * 0.7) for channel in color)
    if "fan" in selected:
        spread = 0.83+0.12*math.sin(angle)
        root = (cx, cy+ry*0.5)
        tips = [(cx+rx*0.95*math.sin((-1+index/6)*spread),
                 cy-ry*0.94*math.cos((-1+index/6)*spread)) for index in range(13)]
        draw.polygon([root]+tips, fill=(*color, 50))
        draw.line(tips, fill=(*bright, 210), width=2)
        for index, tip in enumerate(tips):
            draw.line([root, tip], fill=(*color, round(155+55*math.sin(angle+index*0.6))), width=1)
    if "peacock" in selected:
        root = (cx, cy+ry*0.6)
        for index in range(9):
            theta = -math.pi*0.92+index*math.pi*0.84/8
            sway = 0.05*math.sin(angle+index*0.45)
            px = cx+rx*(0.9+sway)*math.cos(theta)
            py = cy+ry*(0.9+sway)*math.sin(theta)
            draw.line([root, (cx+(px-cx)*0.55, cy+ry*0.12), (px, py)], fill=(*color, 155), width=1)
            radius = min(pad*0.17, 4.5)
            draw.ellipse((px-radius, py-radius*1.4, px+radius, py+radius*1.4),
                         fill=(*color, round(130+45*math.sin(angle+index))))
            draw.ellipse((px-radius*0.45, py-radius*0.6, px+radius*0.45, py+radius*0.6),
                         outline=(*bright, 240), width=1)
    if "hourglass" in selected:
        reach, depth = min(pad*0.23, 5.5), min(ry*0.55, pad*0.55)
        for side in (-1, 1):
            px = pad*0.68 if side == -1 else width-pad*0.68
            pulse = 0.5+0.5*math.sin(angle+side)
            points = [(px-reach, cy-depth), (px+reach, cy-depth), (px, cy),
                      (px+reach, cy+depth), (px-reach, cy+depth), (px, cy)]
            draw.line(points+[points[0]], fill=(*bright, round(185+55*pulse)), width=1)
            top = depth*(0.2+0.65*pulse)
            bottom = depth*(0.2+0.65*(1-pulse))
            draw.polygon([(px, cy), (px-reach*top/depth, cy-top), (px+reach*top/depth, cy-top)],
                         fill=(*color, 190))
            draw.polygon([(px, cy+depth-bottom), (px-reach*0.8, cy+depth), (px+reach*0.8, cy+depth)],
                         fill=(*color, 200))
            for index in range(3):
                progress = (phase+index/3) % 1
                py = cy+depth*progress
                draw.ellipse((px-0.6, py-0.6, px+0.6, py+0.6),
                             fill=(*bright, round(220*math.sin(math.pi*progress)**2)))
    if "dreamcatcher" in selected:
        radius = min(pad*0.31, rx*0.35)
        py = pad*0.73
        rotation = 0.18*math.sin(angle)
        draw.ellipse((cx-radius, py-radius, cx+radius, py+radius), outline=(*color, 215), width=1)
        points = [(cx+radius*math.cos(rotation+index*4*math.tau/9),
                   py+radius*math.sin(rotation+index*4*math.tau/9)) for index in range(10)]
        draw.line(points, fill=(*bright, round(160+65*math.sin(angle))), width=1)
        for index in (-1, 0, 1):
            px = cx+index*radius*0.65
            end_y = py+radius+pad*(0.18+(1-abs(index))*0.12)
            sway = math.sin(angle+index)*pad*0.05
            draw.line([(px, py+radius*0.7), (px+sway, end_y)], fill=(*color, 195), width=1)
            draw.polygon([(px+sway, end_y-2), (px+sway+2, end_y),
                          (px+sway, end_y+3), (px+sway-2, end_y)], fill=(*bright, 210))
    if "beads" in selected:
        for row in range(2):
            points = []
            for index in range(19):
                t = index*math.pi/18
                px = cx-rx*0.88*math.cos(t)
                py = cy+ry*(0.5+0.18*row+0.25*math.sin(t))
                points.append((px, py))
            draw.line(points, fill=(*color, 100), width=1)
            for index, (px, py) in enumerate(points):
                pulse = 0.5+0.5*math.sin(angle-index*0.65+row)
                radius = 1.1+0.7*pulse
                draw.ellipse((px-radius, py-radius, px+radius, py+radius),
                             fill=(*color, round(135+95*pulse)))
                draw.ellipse((px-radius*0.5, py-radius*0.5, px, py), fill=(*bright, 230))
    if "gem_sparkles" in selected:
        for index in range(12):
            theta = index * math.tau / 12 + 0.12 * math.sin(angle + index)
            px = cx + rx * (0.9 + 0.08 * math.sin(index * 2.1)) * math.cos(theta)
            py = cy + ry * (0.9 + 0.08 * math.cos(index * 1.7)) * math.sin(theta)
            pulse = 0.5 + 0.5 * math.sin(angle * 2 + index * 1.8)
            r = 2.2 + 3.8 * pulse
            op = round(100 + 155 * pulse)
            draw.ellipse((px - r * 1.3, py - r * 1.3, px + r * 1.3, py + r * 1.3), fill=(*color, op // 4))
            draw.polygon([(px, py - r), (px + r * 0.65, py), (px, py + r), (px - r * 0.65, py)],
                         fill=(*color, round(op * 0.75)), outline=(*bright, op))
            draw.line([(px - r * 1.5, py), (px + r * 1.5, py)], fill=(*bright, op), width=1)
            draw.line([(px, py - r * 1.5), (px, py + r * 1.5)], fill=(*bright, op), width=1)
    if "paper_planes" in selected:
        for index in range(5):
            theta = angle+index*math.tau/5
            px, py = cx+rx*0.91*math.cos(theta), cy+ry*0.91*math.sin(theta)
            rotation = theta+math.pi/2
            shape = [(0, -5), (3.5, 4), (0, 2), (-3.5, 4), (0, -5), (0, 2)]
            points = [(px+x*math.cos(rotation)-y*math.sin(rotation),
                       py+x*math.sin(rotation)+y*math.cos(rotation)) for x, y in shape]
            draw.polygon(points[:4], fill=(*color, 105))
            draw.line(points, fill=(*bright, 225), width=1)
            trail = [(cx+rx*0.91*math.cos(theta-step*0.04),
                      cy+ry*0.91*math.sin(theta-step*0.04)) for step in range(3, 10)]
            draw.line(trail, fill=(*color, 95), width=1)
    if "energy_blades" in selected:
        # Twin sweeping crescent sword-slash arcs flanking left & right
        for side in (-1, 1):
            prog = (phase + (0.5 if side == -1 else 0.0)) % 1.0
            fade = math.sin(math.pi * prog) ** 0.9
            sweep = -0.75 + prog * 1.5
            pts_o, pts_i = [], []
            for step in range(21):
                u = step / 20
                th = sweep + (u - 0.5) * 1.65
                w_arc = math.sin(math.pi * u) * pad * 0.28
                ax = cx + side * rx * (0.78 + 0.22 * math.cos(th))
                ay = cy + ry * 0.88 * math.sin(th)
                pts_o.append((ax + side * w_arc, ay))
                pts_i.append((ax - side * w_arc * 0.35, ay))
            draw.polygon(pts_o + list(reversed(pts_i)), fill=(*color, round(155 * fade)))
            draw.line(pts_o, fill=(*bright, round(250 * fade)), width=2)
    if "sparkle_ring" in selected:
        # Orbiting ring of alternating 4-point twinkling stars with soft trailing arcs
        for i in range(12):
            th = angle + i * math.tau / 12
            pulse = 0.5 + 0.5 * math.sin(angle * 2 + i * 1.4)
            px = cx + rx * 0.94 * math.cos(th)
            py = cy + ry * 0.92 * math.sin(th)
            r = (2.6 if i % 2 == 0 else 1.8) + 2.2 * pulse
            op = round(130 + 125 * pulse)
            trail = [(cx + rx * 0.94 * math.cos(th - s * 0.03),
                      cy + ry * 0.92 * math.sin(th - s * 0.03)) for s in range(6)]
            draw.line(trail, fill=(*color, op // 2), width=2)
            draw.ellipse((px - r * 1.15, py - r * 1.15, px + r * 1.15, py + r * 1.15), fill=(*color, op // 4))
            draw.polygon([(px, py - r), (px + r * 0.3, py - r * 0.3),
                          (px + r, py), (px + r * 0.3, py + r * 0.3),
                          (px, py + r), (px - r * 0.3, py + r * 0.3),
                          (px - r, py), (px - r * 0.3, py - r * 0.3)],
                         fill=(*bright, op))
    if "dragon_scales" in selected:
        span = max(8.0, (width - pad * 1.5) / 11)
        scale_h = max(5.0, pad * 0.24)
        for side in (-1, 1):
            for row in range(2):
                count = max(1, 11 - row)
                for index in range(count):
                    px = pad * 0.75 + span * (index + 0.5 + row * 0.5)
                    py = cy + side * (ry * 0.98 - row * scale_h * 0.65)
                    wave = 0.5 + 0.5 * math.sin(angle * 2 - index * 0.65 + row * 0.9 + side)
                    pts = [(px + span * 0.52 * math.cos(step * math.pi / 12),
                            py - side * scale_h * math.sin(step * math.pi / 12)) for step in range(13)]
                    draw.polygon(pts, fill=(*color, round(55 + 85 * wave)))
                    draw.line(pts, fill=(*(bright if wave > 0.55 else color), round(120 + 135 * wave)), width=2 if row == 0 else 1)


def _draw_extra_effects(
    alpha: Image.Image, pad: int, color: tuple[int, int, int], phase: float,
    selected: set[str], fire_anchors: list[tuple[float, int]],
) -> Image.Image:
    """Draw periodic effects behind the original silhouette."""
    width, height = alpha.size
    cx, cy = width / 2, height / 2
    rx, ry = cx - pad * 0.55, cy - pad * 0.55
    angle = phase * math.tau
    layer = Image.new("RGBA", alpha.size)
    draw = ImageDraw.Draw(layer)
    bright = tuple(round(channel * 0.3 + 255 * 0.7) for channel in color)
    if "rays" in selected:
        for index in range(18):
            direction = index * math.tau / 18
            reach = 0.7 + 0.25 * math.sin(angle + index * 1.7)
            points = [
                (cx + rx * 0.7 * math.cos(direction - 0.04), cy + ry * 0.7 * math.sin(direction - 0.04)),
                (cx + rx * reach * math.cos(direction), cy + ry * reach * math.sin(direction)),
                (cx + rx * 0.7 * math.cos(direction + 0.04), cy + ry * 0.7 * math.sin(direction + 0.04)),
            ]
            draw.polygon(points, fill=(*color, round(80 + 45 * math.sin(angle + index))))
    if "magic_ring" in selected:
        # Dual counter-rotating rune rings + tapered comet sweep
        draw.ellipse((cx - rx, cy - ry, cx + rx, cy + ry), outline=(*color, 130), width=2)
        draw.ellipse((cx - rx * 0.88, cy - ry * 0.88, cx + rx * 0.88, cy + ry * 0.88), outline=(*bright, 95), width=1)
        for index in range(24):
            theta = angle * 0.5 + index * math.tau / 24
            inner_r = 0.88 if index % 3 == 0 else 0.93
            draw.line([(cx + rx * inner_r * math.cos(theta), cy + ry * inner_r * math.sin(theta)),
                       (cx + rx * math.cos(theta), cy + ry * math.sin(theta))],
                      fill=(*(bright if index % 3 == 0 else color), 205 if index % 3 == 0 else 130),
                      width=2 if index % 3 == 0 else 1)
        for index in range(6):
            th = -angle + index * math.tau / 6
            px, py = cx + rx * 0.94 * math.cos(th), cy + ry * 0.94 * math.sin(th)
            draw.polygon([(px, py - 3), (px + 2.5, py), (px, py + 3), (px - 2.5, py)], fill=(*bright, 225))
        for step in range(26, 0, -1):
            th = angle - step * 0.045
            nx, ny = cx + rx * math.cos(th), cy + ry * math.sin(th)
            t = 1 - step / 27
            r_pt = 1.0 + 2.5 * t
            draw.ellipse((nx - r_pt, ny - r_pt, nx + r_pt, ny + r_pt),
                         fill=(*(bright if step < 5 else color), round(245 * t ** 1.7)))
    if "fire" in selected:
        # 3-layer licking flame aura clipped neatly to the image width + rising sparks
        flame_width = max(2.8, (width - pad * 2) / 18)
        x_min, x_max = float(pad + 1), float(width - pad - 1)
        deep = tuple(max(0, round(c * 0.72)) for c in color)
        fire_outer = Image.new("L", alpha.size)
        fire_mid = Image.new("L", alpha.size)
        fire_core = Image.new("L", alpha.size)
        for index, (px, py) in enumerate(fire_anchors):
            length = pad * (0.36 + 0.34 * (0.5 + 0.5 * math.sin(angle * 2 + index * 1.9)))
            sway = pad * 0.18 * math.sin(angle * 2 + index * 1.3)
            for target_mask, scale, opacity in (
                (fire_outer, 1.05, 175),
                (fire_mid, 0.76, 220),
                (fire_core, 0.44, 245),
            ):
                fw, fh = flame_width * scale, length * scale
                tip = (max(x_min, min(x_max, px + sway * scale)), max(2.0, py - fh))
                curves = [
                    [(px - fw, py + 2), (px - fw * 1.02, py - fh * 0.28), (px + fw * 0.24, py - fh * 0.62), tip],
                    [tip, (tip[0] + fw * 0.18, py - fh * 0.58), (px + fw * 1.0, py - fh * 0.34), (px + fw, py + 2)],
                ]
                pts = []
                for curve in curves:
                    for step in range(9):
                        t = step / 8
                        wts = ((1 - t) ** 3, 3 * (1 - t) ** 2 * t, 3 * (1 - t) * t * t, t ** 3)
                        qx = sum(wt * pt[0] for wt, pt in zip(wts, curve))
                        qy = sum(wt * pt[1] for wt, pt in zip(wts, curve))
                        pts.append((max(x_min, min(x_max, qx)), qy))
                ImageDraw.Draw(target_mask).polygon(pts, fill=opacity)
            # Small rising flame ember
            prog = (phase + (index * 0.37) % 1.0) % 1.0
            ex = max(x_min, min(x_max, px + pad * 0.12 * math.sin(angle * 2 + index)))
            ey = max(2.0, py - length * (0.62 + prog * 0.58))
            eo = round(230 * math.sin(math.pi * prog) ** 2)
            r_e = 1.0 + 1.2 * (1 - prog)
            draw.ellipse((ex - r_e, ey - r_e, ex + r_e, ey + r_e), fill=(*bright, eo))
        for tint, mask, blur in ((deep, fire_outer, 1.8), (color, fire_mid, 1.0), (bright, fire_core, 0.5)):
            flames = Image.new("RGBA", alpha.size, (*tint, 0))
            flames.putalpha(mask.filter(ImageFilter.GaussianBlur(blur)))
            layer = Image.alpha_composite(layer, flames)
        draw = ImageDraw.Draw(layer)
    if "lightning" in selected:
        # Silhouette-hugging jagged electric arcs with micro-forks & 3-layer glow
        bolt_rng = random.Random(int(phase * 24) * 97 + 13)
        outer_rim = ImageChops.subtract(alpha.filter(ImageFilter.GaussianBlur(max(2, pad * 0.12))), alpha)
        rim_tint = Image.new("RGBA", alpha.size, (*color, 0))
        rim_tint.putalpha(outer_rim.point([min(255, round(i * 1.4)) for i in range(256)]))
        layer = Image.alpha_composite(layer, rim_tint)
        draw = ImageDraw.Draw(layer)
        # Sample real top & bottom contour anchors so bolts hug the title shape
        sample_count = 16
        for edge_idx in (0, 1):
            anchors = []
            for s in range(sample_count):
                sx = pad + round((width - pad * 2 - 1) * s / max(1, sample_count - 1))
                sx = max(0, min(width - 1, sx))
                bbox = alpha.crop((sx, 0, sx + 1, height)).getbbox()
                if bbox is not None:
                    ay = bbox[1] if edge_idx == 0 else bbox[3]
                    anchors.append((float(sx), float(ay)))
            if len(anchors) < 2:
                continue
            pts = [anchors[0]]
            for a0, a1 in zip(anchors[:-1], anchors[1:]):
                mid_x = (a0[0] + a1[0]) / 2
                jitter = bolt_rng.uniform(-pad * 0.34, pad * 0.34)
                mid_y = max(2.0, min(height - 3.0, (a0[1] + a1[1]) / 2 + jitter))
                pts.append((mid_x, mid_y))
                # Occasional electric fork branching outward
                if bolt_rng.random() < 0.48:
                    dir_y = -1.0 if edge_idx == 0 else 1.0
                    fork_len = bolt_rng.uniform(pad * 0.22, pad * 0.5)
                    fx1 = mid_x + bolt_rng.uniform(-pad * 0.22, pad * 0.22)
                    fy1 = max(2.0, min(height - 3.0, mid_y + dir_y * fork_len * 0.55))
                    fx2 = fx1 + bolt_rng.uniform(-pad * 0.24, pad * 0.24)
                    fy2 = max(2.0, min(height - 3.0, fy1 + dir_y * fork_len * 0.5))
                    draw.line([(mid_x, mid_y), (fx1, fy1), (fx2, fy2)], fill=(*color, 175), width=2)
                    draw.line([(mid_x, mid_y), (fx1, fy1), (fx2, fy2)], fill=(*bright, 245), width=1)
                pts.append(a1)
            draw.line(pts, fill=(*color, 110), width=5)
            draw.line(pts, fill=(*color, 210), width=3)
            draw.line(pts, fill=(*bright, 255), width=1)
    if "stars" in selected:
        for index in range(9):
            theta = index * math.tau / 9 + 0.15 * math.sin(angle)
            px, py = cx + rx * math.cos(theta), cy + ry * math.sin(theta)
            pulse = 0.5 + 0.5 * math.sin(angle + index * 2.4)
            radius = 1.5 + pulse * 3
            draw.polygon([(px, py-radius), (px+radius*0.22, py-radius*0.22),
                          (px+radius, py), (px+radius*0.22, py+radius*0.22),
                          (px, py+radius), (px-radius*0.22, py+radius*0.22),
                          (px-radius, py), (px-radius*0.22, py-radius*0.22)],
                         fill=(*bright, round(80+pulse*175)))
    if "hearts" in selected:
        for index in range(7):
            progress = (phase + index / 7) % 1
            px = pad * 0.8 + (width-pad*1.6) * ((index * 0.618) % 1)
            px += pad * 0.12 * math.sin(progress * math.tau)
            py = height - pad * 0.7 - progress * (height-pad*1.4)
            opacity = round(210 * math.sin(math.pi * progress) ** 2)
            radius = 5 + (index % 3) * 1.5
            points = []
            for step in range(30):
                theta = step * math.tau / 30
                x = 16 * math.sin(theta) ** 3
                y = -(13*math.cos(theta)-5*math.cos(2*theta)-2*math.cos(3*theta)-math.cos(4*theta))
                points.append((px+x*radius/18, py+y*radius/18))
            draw.polygon(points, fill=(*color, opacity))
    if "snow" in selected:
        for index in range(18):
            progress = (phase + index / 18) % 1
            px = pad * 0.7 + (width-pad*1.4) * ((index * 0.618) % 1)
            px += pad * 0.1 * math.sin(progress * math.tau)
            py = pad * 0.7 + progress * (height-pad*1.4)
            opacity = round(190 * math.sin(math.pi * progress) ** 2)
            radius = 1 + (index % 3) * 0.5
            draw.ellipse((px-radius, py-radius, px+radius, py+radius), fill=(*bright, opacity))
    if "rainbow" in selected:
        for index in range(32):
            hue = angle + index * math.tau / 32
            tint = tuple(round(150 + 105 * math.sin(hue + offset * math.tau / 3)) for offset in range(3))
            draw.polygon([(index*width/32, 0), ((index+1)*width/32, 0),
                          ((index+1)*width/32, height), (index*width/32, height)], fill=(*tint, 255))
        rim = ImageChops.subtract(alpha.filter(ImageFilter.GaussianBlur(max(2, pad/5))), alpha)
        layer.putalpha(rim.point([min(255, i*4) for i in range(256)]))
    if "ripple" in selected:
        for index in range(3):
            progress = (phase + index / 3) % 1
            scale = 0.36 + progress * 0.64
            opacity = round(235 * math.sin(math.pi * progress) ** 1.5)
            # Soft wide trailing energy ring + crisp bright leading edge
            draw.ellipse((cx - rx * scale, cy - ry * scale, cx + rx * scale, cy + ry * scale),
                         outline=(*color, opacity // 2), width=5)
            draw.ellipse((cx - rx * scale, cy - ry * scale, cx + rx * scale, cy + ry * scale),
                         outline=(*bright, opacity), width=2)
    if "orbit" in selected:
        for index in range(12):
            theta = angle + index * math.tau / 12
            px, py = cx + rx * math.cos(theta), cy + ry * math.sin(theta)
            radius = 1.5 + (index % 3) * 0.8
            draw.ellipse((px-radius, py-radius, px+radius, py+radius),
                         fill=(*(bright if index % 3 == 0 else color), 210))
    if "comet" in selected:
        # 3 staggered shooting stars streaking around the title with long tapered tails
        for index in range(3):
            base_th = angle + index * math.tau / 3
            for step in range(28, -1, -1):
                th = base_th - step * 0.042
                px, py = cx + rx * 0.96 * math.cos(th), cy + ry * 0.96 * math.sin(th)
                t = 1 - step / 29
                radius = 0.6 + 3.2 * (t ** 1.4)
                draw.ellipse((px - radius, py - radius, px + radius, py + radius),
                             fill=(*(bright if step < 4 else color), round(250 * (t ** 1.8))))
            # Crisp star cross-glint on comet head
            hx, hy = cx + rx * 0.96 * math.cos(base_th), cy + ry * 0.96 * math.sin(base_th)
            draw.line([(hx - 5.5, hy), (hx + 5.5, hy)], fill=(*bright, 240), width=1)
            draw.line([(hx, hy - 5.5), (hx, hy + 5.5)], fill=(*bright, 240), width=1)
    if selected & {"bubbles", "petals", "leaves", "confetti"}:
        for index in range(12):
            progress = (phase + index / 12) % 1
            sway = math.sin(progress * math.tau + index)
            px = pad * 0.85 + (width-pad*1.7) * ((index * 0.618 + 0.2) % 1) + pad * 0.1 * sway
            py = pad * 0.8 + progress * (height-pad*1.6)
            opacity = round(220 * math.sin(math.pi * progress) ** 2)
            if "bubbles" in selected:
                py = height-py
                radius = 3 + (index % 3) * 1.5
                draw.ellipse((px-radius, py-radius, px+radius, py+radius), outline=(*color, opacity), width=1)
                draw.ellipse((px-radius/2-1, py-radius/2-1, px-radius/2+1, py-radius/2+1),
                             fill=(*bright, opacity))
            rotation = angle + index * 1.7
            if "petals" in selected:
                points = [(4*math.cos(step*math.tau/16), 2*math.sin(step*math.tau/16)) for step in range(16)]
            elif "leaves" in selected:
                points = [(0, -5), (3, -1), (0, 5), (-3, 1)]
            elif "confetti" in selected:
                half_width = 0.7 + abs(sway) * 1.5
                points = [(-half_width, -4), (half_width, -4), (half_width, 4), (-half_width, 4)]
            else:
                continue
            rotated = [(px+x*math.cos(rotation)-y*math.sin(rotation),
                        py+x*math.sin(rotation)+y*math.cos(rotation)) for x, y in points]
            draw.polygon(rotated, fill=(*(bright if index % 3 == 0 else color), opacity))
            if "leaves" in selected:
                draw.line([rotated[0], rotated[2]], fill=(*bright, opacity), width=1)
    if "smoke" in selected:
        for index in range(10):
            theta = angle + index * 1.9
            px = pad + (width-pad*2) * index / 9 + pad * 0.1 * math.sin(theta)
            py = cy + ry * (0.82 + 0.08 * math.cos(theta))
            radius = pad * (0.35 + 0.12 * math.sin(theta))
            draw.ellipse((px-radius, py-radius*0.8, px+radius, py+radius*0.8),
                         fill=(*color, round(65 + 25 * math.cos(theta))))
        layer = layer.filter(ImageFilter.GaussianBlur(max(1, pad/7)))
        draw = ImageDraw.Draw(layer)
    if "neon_pulse" in selected:
        # Breathing double neon silhouette rim pulsing smoothly around the real title shape
        breath = 0.5 + 0.5 * math.sin(angle * 2)
        outer_r = max(2.0, pad * (0.14 + 0.14 * breath))
        inner_r = max(1.0, pad * (0.06 + 0.04 * breath))
        outer_rim = ImageChops.subtract(alpha.filter(ImageFilter.GaussianBlur(outer_r)), alpha)
        inner_rim = ImageChops.subtract(alpha.filter(ImageFilter.GaussianBlur(inner_r)), alpha)
        o_layer = Image.new("RGBA", alpha.size, (*color, 0))
        o_layer.putalpha(outer_rim.point([min(255, round(i * (1.1 + 0.9 * breath))) for i in range(256)]))
        i_layer = Image.new("RGBA", alpha.size, (*bright, 0))
        i_layer.putalpha(inner_rim.point([min(255, round(i * (1.6 + 1.2 * breath))) for i in range(256)]))
        layer = Image.alpha_composite(layer, o_layer)
        layer = Image.alpha_composite(layer, i_layer)
        draw = ImageDraw.Draw(layer)
    if "plasma" in selected:
        for band in (-1, 1):
            points = []
            for step in range(97):
                theta = step * math.tau / 96
                pulse = pad * 0.08 * math.sin(theta*5 + angle*2 + band)
                points.append((cx+(rx*0.95+pulse)*math.cos(theta),
                               cy+(ry*0.95+pulse)*math.sin(theta)))
            draw.line(points, fill=(*color, 155), width=3)
            draw.line(points, fill=(*bright, 185), width=1)
    if "ice_shards" in selected:
        for index in range(12):
            theta = index * math.tau / 12
            pulse = 0.5 + 0.5 * math.sin(angle + index*1.9)
            px, py = cx+rx*0.92*math.cos(theta), cy+ry*0.92*math.sin(theta)
            length = pad * (0.15 + 0.18*pulse)
            points = [(px+length*math.cos(theta), py+length*math.sin(theta)),
                      (px+3*math.sin(theta), py-3*math.cos(theta)),
                      (px-length*0.3*math.cos(theta), py-length*0.3*math.sin(theta)),
                      (px-3*math.sin(theta), py+3*math.cos(theta))]
            draw.polygon(points, fill=(*color, round(110+100*pulse)))
            draw.line([points[0], points[2]], fill=(*bright, 225), width=1)
    if "butterflies" in selected:
        for index in range(6):
            theta = angle + index * math.tau / 6
            px, py = cx+rx*0.94*math.cos(theta), cy+ry*0.94*math.sin(theta)
            wing = 1 + 5*abs(math.sin(angle*3 + index*1.3))
            for side in (-1, 1):
                draw.polygon([(px, py), (px+side*wing, py-5),
                              (px+side*wing*0.85, py+1), (px+side*wing*0.5, py+4)],
                             fill=(*(bright if index % 2 else color), 200))
            draw.line([(px, py-3), (px, py+4)], fill=(*bright, 245), width=1)
    if "fireworks" in selected:
        for index in range(4):
            progress = (phase + index / 4) % 1
            theta = index * math.tau / 4 + 0.4
            px, py = cx+rx*0.85*math.cos(theta), cy+ry*0.85*math.sin(theta)
            reach = pad * 0.5 * progress
            opacity = round(235 * math.sin(math.pi*progress)**2)
            for spark in range(12):
                direction = spark * math.tau / 12 + index
                points = [(px+reach*scale*math.cos(direction),
                           py+reach*scale*math.sin(direction)+progress**2*3) for scale in (0.6, 1)]
                draw.line(points, fill=(*(bright if spark % 3 == 0 else color), opacity), width=1)
    if "golden_dust" in selected:
        # Layered bokeh stardust drifting diagonally across the title backdrop
        for index in range(28):
            prog = (phase + (index * 0.29) % 1.0) % 1.0
            px = pad * 0.6 + (width - pad * 1.2) * ((index * 0.618 + prog * 0.28) % 1.0)
            py = height - pad * 0.5 - prog * (height - pad * 1.0)
            op = round(235 * math.sin(math.pi * prog) ** 1.4)
            r = 1.0 + (index % 4) * 0.85
            if index % 3 == 0:
                draw.ellipse((px - r * 2.1, py - r * 2.1, px + r * 2.1, py + r * 2.1), fill=(*color, op // 5))
            draw.ellipse((px - r, py - r, px + r, py + r), fill=(*(bright if index % 2 == 0 else color), op))
    if "diamonds" in selected:
        for index in range(8):
            theta = index * math.tau / 8
            px = cx+rx*0.96*math.cos(theta)
            py = cy+ry*0.96*math.sin(theta)+2*math.sin(angle+index)
            spread = 1.5 + 3*abs(math.cos(angle+index))
            points = [(px, py-5), (px+spread, py), (px, py+5), (px-spread, py)]
            draw.polygon(points, fill=(*color, 165))
            draw.line([points[3], points[0], points[1], points[2], points[3]], fill=(*bright, 220), width=1)
            draw.line([points[0], points[2]], fill=(*bright, 135), width=1)
    if "shock_burst" in selected:
        # Twin corner radial flare bursts pulsing cleanly in alternating rhythm
        for idx, (fx, fy) in enumerate(((cx - rx * 0.68, cy - ry * 0.52), (cx + rx * 0.68, cy + ry * 0.52),
                                        (cx + rx * 0.68, cy - ry * 0.52), (cx - rx * 0.68, cy + ry * 0.52))):
            prog = (phase + idx * 0.25) % 1.0
            fade = math.sin(math.pi * prog) ** 1.6
            r = max(3.0, min(pad * 0.42, min(rx, ry) * (0.25 + 0.32 * prog)))
            op = round(235 * fade)
            draw.ellipse((fx - r * 0.8, fy - r * 0.8, fx + r * 0.8, fy + r * 0.8), fill=(*color, op // 5))
            for k in range(8):
                th = k * math.tau / 8 + idx * 0.3
                draw.line([(fx, fy), (fx + r * math.cos(th), fy + r * math.sin(th))],
                          fill=(*(bright if k % 2 == 0 else color), op), width=2 if k % 2 == 0 else 1)
    if "spirit_flames" in selected:
        # Twin orbiting glowing wisps with soft flame tails
        for side in (-1, 1):
            base_th = angle + (0.0 if side == 1 else math.pi)
            for step in range(18, -1, -1):
                th = base_th - step * 0.055
                t = 1 - step / 19
                px = cx + rx * 0.92 * math.cos(th)
                py = cy + ry * 0.86 * math.sin(th) + math.sin(th * 3) * pad * 0.08
                r = 1.5 + 4.8 * (t ** 1.35)
                op = round(230 * (t ** 1.6))
                draw.ellipse((px - r, py - r, px + r, py + r), fill=(*(bright if step < 3 else color), op))
    if "gears" in selected:
        radius = min(pad*0.6, rx*0.35, ry*0.5)
        for side in (-1, 1):
            px, py = cx+side*rx*0.82, cy-side*ry*0.25
            points = []
            for step in range(64):
                theta = side*angle + step*math.tau/64
                reach = radius * (1 if step % 4 in (1, 2) else 0.78)
                points.append((px+reach*math.cos(theta), py+reach*math.sin(theta)))
            draw.line(points+[points[0]], fill=(*bright, 225), width=1)
            draw.ellipse((px-radius*0.5, py-radius*0.5, px+radius*0.5, py+radius*0.5),
                         outline=(*color, 185), width=2)
            for spoke in range(3):
                theta = side*angle + spoke*math.tau/3
                draw.line([(px, py), (px+radius*0.7*math.cos(theta), py+radius*0.7*math.sin(theta))],
                          fill=(*color, 185), width=1)
    if "vortex" in selected:
        for arm in range(3):
            points = []
            for step in range(49):
                progress = step/48
                theta = angle + arm*math.tau/3 + progress*math.tau*1.5
                reach = 0.2 + progress*0.8
                points.append((cx+rx*reach*math.cos(theta), cy+ry*reach*math.sin(theta)))
            draw.line(points, fill=(*color, 160), width=2)
            draw.line(points[-5:], fill=(*bright, 235), width=2)
    if selected & {"runes", "feathers", "rain", "crown", "wings", "lotus",
                   "chain", "portals", "phoenix_plume", "magic_grid"}:
        _draw_ornament_effects(layer, pad, color, phase, selected)
    if selected & {"constellation", "saturn", "crescent", "lanterns", "snowflakes",
                   "swords", "diamond_frame", "flame_trails", "hexagons", "starlight_fall"}:
        _draw_fantasy_effects(layer, pad, color, phase, selected)
    if selected & {"fan", "peacock", "hourglass", "dreamcatcher", "beads",
                   "gem_sparkles", "paper_planes", "energy_blades", "sparkle_ring", "dragon_scales"}:
        _draw_enchanted_effects(layer, pad, color, phase, selected)
    halo = Image.new("RGBA", alpha.size, (*color, 0))
    bloom_radius = 2.5 if selected & {"fire", "lightning"} else 1.5
    bloom_strength = 0.65 if selected & {"fire", "lightning"} else 0.45
    halo.putalpha(layer.getchannel("A").filter(ImageFilter.GaussianBlur(bloom_radius)).point([round(i*bloom_strength) for i in range(256)]))
    return Image.alpha_composite(halo, layer)


def load_still_image(path: Path, *, remove_bg: bool = False) -> Image.Image:
    """Load the first frame and require a real transparent background."""
    with Image.open(path) as source:
        if source.format not in {"PNG", "WEBP", "GIF", "JPEG", "BMP"}:
            raise ValueError("Chỉ hỗ trợ ảnh PNG, WebP, GIF, JPEG hoặc BMP.")
        if source.width * source.height > 4_000_000:
            raise ValueError("Ảnh quá lớn. Vui lòng dùng ảnh tối đa 4 triệu điểm ảnh.")
        image = ImageOps.exif_transpose(source).convert("RGBA")
    alpha = image.getchannel("A")
    if alpha.getextrema()[0] == 255 and remove_bg:
        width, height = image.size
        _, _, frames = process_frames(
            width, height, [(image.tobytes(), 1.0)],
            BgRemoveConfig(enabled=True, mode="edge"),
        )
        image = Image.frombytes("RGBA", image.size, frames[0][0])
        alpha = image.getchannel("A")
    if alpha.getbbox() is None:
        raise ValueError("Ảnh hoàn toàn trong suốt, không có nội dung để tạo hiệu ứng.")
    if alpha.getextrema()[0] != 0:
        raise ValueError(
            "Ảnh chưa có nền trong suốt. Hãy dùng PNG/WebP trong suốt"
            " hoặc bật xóa nền đồng nhất từ viền."
        )
    return image


def generate_animation(
    image: Image.Image,
    *,
    color: tuple[int, int, int] = (255, 170, 45),
    glow: bool = True,
    shimmer: bool = True,
    particles: bool = True,
    extra_effects: tuple[str, ...] = (),
    motion_effects: tuple[str, ...] = (),
    center_content: bool = False,
    frame_count: int = 24,
    fps: int = 24,
    cancel_check: Callable[[], bool] | None = None,
) -> tuple[int, int, list[tuple[bytes, float]]]:
    """Crop empty space, pad effects, and render a seamless periodic RGBA loop."""
    if not 2 <= frame_count <= 120 or not 1 <= fps <= 60:
        raise ValueError("Số khung hình phải từ 2..120 và FPS từ 1..60.")
    if len(color) != 3 or any(not isinstance(c, int) or not 0 <= c <= 255 for c in color):
        raise ValueError("Màu hiệu ứng phải gồm ba giá trị RGB từ 0..255.")
    selected = set(extra_effects)
    if selected.difference(name for name, _ in EXTRA_EFFECTS):
        raise ValueError("Tên hiệu ứng không hợp lệ.")
    selected_motion = set(motion_effects)
    if selected_motion.difference(name for name, _ in MOTION_EFFECTS):
        raise ValueError("Tên hiệu ứng chuyển động không hợp lệ.")
    if not (glow or shimmer or particles or selected or selected_motion):
        raise ValueError("Vui lòng bật ít nhất một hiệu ứng.")
    image = image.convert("RGBA")
    alpha = image.getchannel("A")
    box = alpha.getbbox()
    if box is None or alpha.getextrema()[0] != 0:
        raise ValueError("Ảnh phải có nội dung và nền trong suốt.")
    image = image.crop(box)
    pad = max(12, min(48, round(max(image.size) * 0.12)))
    if selected or selected_motion:
        pad = max(20, pad)
    width, height = image.width + pad * 2, image.height + pad * 2
    offset_x, offset_y = pad, pad
    if center_content:
        solid = image.getchannel("A").point(lambda a: 255 if a > 128 else 0)
        solid_box = solid.getbbox()
        if solid_box is not None:
            sx = (solid_box[0] + solid_box[2]) / 2
            sy = (solid_box[1] + solid_box[3]) / 2
            need_w = max(sx, image.width - sx) * 2
            need_h = max(sy, image.height - sy) * 2
            width = max(width, round(need_w) + pad * 2)
            height = max(height, round(need_h) + pad * 2)
            offset_x = round(width / 2 - sx)
            offset_y = round(height / 2 - sy)
    if width * height * frame_count > 24_000_000:
        raise ValueError("Ảnh quá lớn để tạo hiệu ứng. Hãy giảm kích thước ảnh gốc.")
    base = Image.new("RGBA", (width, height))
    base.paste(image, (offset_x, offset_y))
    alpha = base.getchannel("A")
    fire_anchors = []
    if "fire" in selected:
        # Keep flame anchors inset from the left/right edges so flames stay within the image width.
        inset = min(max(4, round(image.width * 0.05)), max(0, image.width // 6))
        x_start = pad + inset
        x_end = pad + image.width - 1 - inset
        for index in range(14):
            px = x_start + round((x_end - x_start) * index / 13) if x_end > x_start else pad + image.width // 2
            bounds = alpha.crop((px, 0, px+1, height)).getbbox()
            if bounds is not None:
                fire_anchors.append((px, bounds[1]))
    outer_mask = ImageChops.subtract(
        alpha.filter(ImageFilter.GaussianBlur(max(2, pad / 4))), alpha,
    )
    rng = random.Random(0)
    sparks = [(rng.random(), rng.random(), rng.uniform(1, 2.2)) for _ in range(20)]
    frames: list[tuple[bytes, float]] = []
    for index in range(frame_count):
        if cancel_check is not None and cancel_check():
            raise InterruptedError("Đã hủy tạo ảnh động.")
        phase = index / frame_count
        effects = Image.new("RGBA", base.size)
        if glow:
            strength = 0.65 + 0.3 * math.cos(phase * math.tau)
            halo = Image.new("RGBA", base.size, (*color, 0))
            halo.putalpha(outer_mask.point([round(i * strength) for i in range(256)]))
            effects = Image.alpha_composite(effects, halo)
        if particles:
            draw = ImageDraw.Draw(effects)
            for x, offset, radius in sparks:
                progress = (phase + offset) % 1.0
                px = pad / 2 + x * (width - pad) + math.sin(progress * math.tau) * pad / 5
                py = height - pad / 2 - progress * (height - pad)
                opacity = round(200 * math.sin(math.pi * progress) ** 2)
                draw.ellipse((px-radius*2, py-radius*2, px+radius*2, py+radius*2), fill=(*color, opacity // 5))
                draw.ellipse((px-radius, py-radius, px+radius, py+radius), fill=(*color, opacity))
        for name, _ in EXTRA_EFFECTS:
            if name in selected:
                effects = Image.alpha_composite(effects, _draw_extra_effects(alpha, pad, color, phase, {name}, fire_anchors))
        frame = Image.alpha_composite(effects, base)
        if shimmer:
            frame_alpha = frame.getchannel("A")
            band = Image.new("L", base.size)
            draw = ImageDraw.Draw(band)
            band_width = max(4, image.width // 7)
            center = -height - band_width + phase * (width + height + band_width * 2)
            draw.polygon(
                [(center, 0), (center+band_width, 0),
                 (center+height+band_width, height), (center+height, height)],
                fill=100,
            )
            mask = ImageChops.multiply(band.filter(ImageFilter.GaussianBlur(max(1, band_width / 4))), alpha)
            shine = Image.new("RGBA", base.size, (255, 250, 220, 0))
            shine.putalpha(mask)
            frame = Image.alpha_composite(frame, shine)
            frame.putalpha(frame_alpha)
        if selected_motion:
            frame = _apply_motion_effects(frame, phase, selected_motion, pad)
        frames.append((frame.tobytes(), 1 / fps))
    return width, height, frames


def save_animation(
    path: Path, width: int, height: int, frames: list[tuple[bytes, float]],
    *, cancel_check: Callable[[], bool] | None = None,
) -> None:
    """Write SWF or animated GIF atomically, keeping transparent background."""
    if not frames or width <= 0 or height <= 0:
        raise ValueError("Chưa có khung hình hợp lệ để xuất.")
    if any(len(rgba) != width * height * 4 or not math.isfinite(delay) or delay <= 0 for rgba, delay in frames):
        raise ValueError("Dữ liệu khung hình hoặc thời lượng không hợp lệ.")
    if cancel_check is not None and cancel_check():
        raise InterruptedError("Đã hủy xuất ảnh động.")
    suffix = path.suffix.lower()
    if suffix == ".swf":
        data = build_swf(width, height, frames, fps=24)
    elif suffix == ".gif":
        gif_frames: list[Image.Image] = []
        for rgba, _ in frames:
            if cancel_check is not None and cancel_check():
                raise InterruptedError("Đã hủy xuất ảnh động.")
            img = Image.frombytes("RGBA", (width, height), rgba)
            alpha = img.getchannel("A")
            pal = img.convert("RGB").quantize(colors=255, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.NONE)
            palette = pal.getpalette() or []
            if len(palette) < 768:
                palette.extend([0] * (768 - len(palette)))
            pal.putpalette(palette[:768])
            transparent_mask = alpha.point(lambda a: 255 if a < 128 else 0)
            pal.paste(255, mask=transparent_mask)
            gif_frames.append(pal)
        output = io.BytesIO()
        gif_frames[0].save(
            output, format="GIF", save_all=True, append_images=gif_frames[1:],
            duration=[max(20, int(round(delay * 100)) * 10) for _, delay in frames],
            loop=0, disposal=2, transparency=255, optimize=False,
        )
        data = output.getvalue()
    else:
        raise ValueError("Chỉ xuất SWF hoặc GIF (.gif).")
    if cancel_check is not None and cancel_check():
        raise InterruptedError("Đã hủy xuất ảnh động.")
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".swftools-", suffix=".tmp", delete=False) as output_file:
            temp_path = Path(output_file.name)
            output_file.write(data)
        if cancel_check is not None and cancel_check():
            raise InterruptedError("Đã hủy xuất ảnh động.")
        os.replace(temp_path, path)
    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)
