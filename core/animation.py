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
    ("lightning", "Tia điện"),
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
    ("aurora", "Dải cực quang"),
    ("plasma", "Viền plasma"),
    ("ice_shards", "Mảnh băng"),
    ("butterflies", "Bướm bay"),
    ("fireworks", "Pháo hoa"),
    ("helix", "Chuỗi xoắn kép"),
    ("diamonds", "Tinh thể xoay"),
    ("radar", "Quét radar"),
    ("waves", "Sóng âm"),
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
    ("starburst", "Mặt trời xoay"),
    ("magic_grid", "Lưới ma thuật"),
    ("constellation", "Chòm sao"),
    ("saturn", "Vành đai hành tinh"),
    ("crescent", "Trăng lưỡi liềm"),
    ("lanterns", "Đèn lồng bay"),
    ("snowflakes", "Hoa tuyết xoay"),
    ("swords", "Kiếm giao nhau"),
    ("shield", "Khiên năng lượng"),
    ("ribbons", "Dải lụa bay"),
    ("hexagons", "Lục giác nổi"),
    ("light_curtain", "Rèm ánh sáng"),
    ("fan", "Quạt ánh sáng"),
    ("peacock", "Đuôi công"),
    ("hourglass", "Đồng hồ cát"),
    ("dreamcatcher", "Bùa bắt giấc mơ"),
    ("beads", "Chuỗi ngọc sáng"),
    ("music_notes", "Nốt nhạc bay"),
    ("paper_planes", "Máy bay giấy"),
    ("scroll", "Cuộn thư phép"),
    ("compass", "La bàn xoay"),
    ("dragon_scales", "Vảy rồng"),
)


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
        portal_rx = min(pad*0.25, rx*0.18)*(0.85+0.15*math.sin(angle))
        portal_ry = ry*0.82
        for side in (-1, 1):
            px = cx+side*rx*0.86
            draw.ellipse((px-portal_rx, cy-portal_ry, px+portal_rx, cy+portal_ry),
                         outline=(*color, 100), width=1)
            points = [(px+portal_rx*math.cos(side*angle-step*0.08),
                       cy+portal_ry*math.sin(side*angle-step*0.08)) for step in range(21)]
            draw.line(points, fill=(*bright, 235), width=2)
    if "starburst" in selected:
        points = []
        for step in range(26):
            theta = angle + step*math.tau/26
            reach = 0.98 if step % 2 == 0 else 0.72
            points.append((cx+rx*reach*math.cos(theta), cy+ry*reach*math.sin(theta)))
        draw.polygon(points, fill=(*color, 40))
        draw.line(points+[points[0]], fill=(*bright, round(165+45*math.sin(angle))), width=1)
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
    if "shield" in selected:
        points = [(cx, cy-ry*0.95), (cx+rx*0.88, cy-ry*0.55),
                  (cx+rx*0.72, cy+ry*0.35), (cx, cy+ry*0.98),
                  (cx-rx*0.72, cy+ry*0.35), (cx-rx*0.88, cy-ry*0.55)]
        draw.polygon(points, fill=(*color, round(30+12*math.sin(angle))))
        draw.line(points+[points[0]], fill=(*bright, round(195+40*math.sin(angle))), width=2)
        scan = math.sin(angle)
        reach = rx*(0.28+0.48*(1-abs(scan)))
        py = cy+ry*0.8*scan
        draw.line([(cx-reach, py), (cx+reach, py)], fill=(*color, 180), width=2)
    if "ribbons" in selected:
        for side in (-1, 1):
            outer, inner = [], []
            for step in range(49):
                t = step*math.tau/48
                px = pad*0.7+(width-pad*1.4)*step/48
                py = cy+side*ry*(0.78+0.13*math.sin(t+angle))
                twist = pad*0.12*math.cos(t*2-angle)
                outer.append((px, py-twist))
                inner.append((px, py+twist))
            draw.polygon(outer+list(reversed(inner)), fill=(*color, 140))
            draw.line(outer, fill=(*bright, 205), width=1)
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
    if "light_curtain" in selected:
        for index in range(19):
            px = pad*0.8+(width-pad*1.6)*index/18
            pulse = 0.5+0.5*math.sin(angle+index*0.7)
            top = pad*0.45
            bottom = top+pad*(0.18+0.48*pulse)
            draw.line([(px, top), (px, bottom)], fill=(*color, round(70+110*pulse)), width=1)
            draw.ellipse((px-1, bottom-1, px+1, bottom+1), fill=(*bright, round(120+125*pulse)))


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
    if "music_notes" in selected:
        for index in range(8):
            progress = (phase+index/8) % 1
            px = pad*0.62 if index % 2 == 0 else width-pad*0.7
            px += pad*0.08*math.sin(angle+index)
            py = height-pad*0.85-progress*(height-pad*1.7)
            opacity = round(225*math.sin(math.pi*progress)**2)
            draw.ellipse((px-3, py-1.5, px+1, py+1.5), fill=(*bright, opacity))
            draw.line([(px+1, py), (px+1, py-7), (px+5, py-5)], fill=(*color, opacity), width=1)
            if index % 2:
                draw.line([(px+5, py-5), (px+5, py+1)], fill=(*color, opacity), width=1)
                draw.ellipse((px+1, py, px+5, py+3), fill=(*bright, opacity))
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
    if "scroll" in selected:
        for side in (-1, 1):
            py = cy+side*ry*0.88+math.sin(angle)*pad*0.04
            left, right, depth = cx-rx*0.64, cx+rx*0.64, pad*0.13
            points = [(left, py-depth), (right, py-depth), (right, py+depth), (left, py+depth)]
            draw.polygon(points, fill=(*color, 65))
            draw.line(points+[points[0]], fill=(*bright, round(170+55*math.sin(angle+side))), width=1)
            for px in (left, right):
                draw.ellipse((px-2, py-depth-1, px+2, py+depth+1), outline=(*color, 220), width=1)
            for index in range(7):
                px = left+(right-left)*(index+1)/8
                draw.line([(px-1, py+1), (px, py-1), (px+1, py+1)],
                          fill=(*bright, round(145+65*math.sin(angle+index))), width=1)
    if "compass" in selected:
        draw.ellipse((cx-rx*0.92, cy-ry*0.92, cx+rx*0.92, cy+ry*0.92), outline=(*color, 100), width=1)
        for index in range(8):
            theta = index*math.tau/8
            draw.line([(cx+rx*0.79*math.cos(theta), cy+ry*0.79*math.sin(theta)),
                       (cx+rx*0.92*math.cos(theta), cy+ry*0.92*math.sin(theta))], fill=(*bright, 195), width=1)
        for side in (-1, 1):
            points = [(cx+side*rx*0.88*math.cos(angle), cy+side*ry*0.88*math.sin(angle)),
                      (cx-rx*0.13*math.sin(angle), cy+ry*0.13*math.cos(angle)),
                      (cx+rx*0.13*math.sin(angle), cy-ry*0.13*math.cos(angle))]
            draw.polygon(points, fill=(*(bright if side == 1 else color), 190))
    if "dragon_scales" in selected:
        span = (width-pad*1.6)/12
        for side in (-1, 1):
            for row in range(2):
                for index in range(12-row):
                    px = pad*0.8+span*(index+0.5+row*0.5)
                    py = cy+side*(ry*0.96-row*pad*0.15)
                    pulse = 0.5+0.5*math.sin(angle-index*0.55+row+side)
                    points = [(px+span*0.48*math.cos(step*math.pi/12),
                               py-side*pad*0.2*math.sin(step*math.pi/12)) for step in range(13)]
                    draw.line(points, fill=(*(bright if row == 0 else color), round(100+135*pulse)), width=1)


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
        draw.ellipse((cx-rx, cy-ry, cx+rx, cy+ry), outline=(*color, 100), width=1)
        for index in range(16):
            theta = index * math.tau / 16
            draw.line([(cx+rx*0.92*math.cos(theta), cy+ry*0.92*math.sin(theta)),
                       (cx+rx*math.cos(theta), cy+ry*math.sin(theta))], fill=(*color, 150), width=1)
        trail = [(cx+rx*math.cos(angle-step/32), cy+ry*math.sin(angle-step/32)) for step in range(22)]
        draw.line(trail, fill=(*bright, 210), width=2)
        px, py = cx + rx * math.cos(angle), cy + ry * math.sin(angle)
        draw.ellipse((px-2, py-2, px+2, py+2), fill=(*bright, 250))
    if "fire" in selected:
        flame_width = max(2.5, (width-pad*2) / 16)
        fire_alpha = Image.new("L", alpha.size)
        fire_core = Image.new("L", alpha.size)
        for index, (px, py) in enumerate(fire_anchors):
            length = pad * (0.3 + 0.35 * (0.5 + 0.5 * math.sin(angle + index * 1.7)))
            sway = pad * 0.24 * math.sin(angle * 2 + index)
            for scale, opacity in ((1, 155), (0.5, 225)):
                fw, fh = flame_width * scale, length * scale
                tip = (px + sway * scale, py - fh)
                curves = [
                    [(px-fw, py+2), (px-fw*1.1, py-fh*0.25), (px+fw*0.25, py-fh*0.55), tip],
                    [tip, (tip[0]+fw*0.15, py-fh*0.55), (px+fw*1.1, py-fh*0.35), (px+fw, py+2)],
                ]
                points = []
                for curve in curves:
                    for step in range(11):
                        t = step / 10
                        weights = ((1-t)**3, 3*(1-t)**2*t, 3*(1-t)*t*t, t**3)
                        points.append(tuple(sum(weight*point[axis] for weight, point in zip(weights, curve)) for axis in (0, 1)))
                ImageDraw.Draw(fire_alpha if scale == 1 else fire_core).polygon(points, fill=opacity)
        for tint, mask in ((color, fire_alpha), (bright, fire_core)):
            flames = Image.new("RGBA", alpha.size, (*tint, 0))
            flames.putalpha(mask.filter(ImageFilter.GaussianBlur(0.8)))
            layer = Image.alpha_composite(layer, flames)
        draw = ImageDraw.Draw(layer)
    if "lightning" in selected:
        for side in (-1, 1):
            points = []
            for index in range(33):
                theta = math.pi * (0.04 + 0.92 * index / 32)
                ripple = pad * (0.2*math.sin(angle*2+index*2.1) + 0.09*math.sin(angle+index*4.3))
                px = cx + (rx+ripple) * math.cos(theta)
                py = cy + side * (ry+ripple*0.5) * math.sin(theta)
                points.append((px, py))
            draw.line(points, fill=(*color, 135), width=3)
            draw.line(points, fill=(*bright, 235), width=1)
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
            scale = 0.4 + progress * 0.6
            opacity = round(190 * math.sin(math.pi * progress) ** 2)
            draw.ellipse((cx-rx*scale, cy-ry*scale, cx+rx*scale, cy+ry*scale),
                         outline=(*color, opacity), width=2)
    if "orbit" in selected:
        for index in range(12):
            theta = angle + index * math.tau / 12
            px, py = cx + rx * math.cos(theta), cy + ry * math.sin(theta)
            radius = 1.5 + (index % 3) * 0.8
            draw.ellipse((px-radius, py-radius, px+radius, py+radius),
                         fill=(*(bright if index % 3 == 0 else color), 210))
    if "comet" in selected:
        for step in range(25, -1, -1):
            theta = angle - step * 0.035
            px, py = cx + rx * math.cos(theta), cy + ry * math.sin(theta)
            radius = 0.6 + 2 * (1-step/26)
            draw.ellipse((px-radius, py-radius, px+radius, py+radius),
                         fill=(*(bright if step < 4 else color), round(245 * (1-step/26)**2)))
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
    if "aurora" in selected:
        for side in (-1, 1):
            for band in range(4):
                outer, inner = [], []
                for step in range(41):
                    x = pad * 0.7 + (width-pad*1.4) * step / 40
                    y = cy + side * ry * (0.78 + 0.13 * math.sin(angle + step * math.tau/40)) - side*pad*0.13*band
                    depth = pad * (0.18 + 0.08 * math.sin(angle + step*0.3 + band))
                    outer.append((x, y))
                    inner.append((x, y-side*depth))
                draw.polygon(outer + list(reversed(inner)),
                             fill=(*(bright if band == 0 else color), 105-band*22))
        layer = layer.filter(ImageFilter.GaussianBlur(1.2))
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
    if "helix" in selected:
        strands = []
        for side in (-1, 1):
            points = [(pad*0.7+(width-pad*1.4)*step/48,
                       cy+side*ry*0.96*math.sin(angle+step*math.tau/48)) for step in range(49)]
            draw.line(points, fill=(*(bright if side == 1 else color), 185), width=2)
            strands.append(points)
        for step in range(0, 49, 4):
            draw.line([strands[0][step], strands[1][step]], fill=(*color, 75), width=1)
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
    if "radar" in selected:
        draw.ellipse((cx-rx, cy-ry, cx+rx, cy+ry), outline=(*color, 70), width=1)
        for step in range(24, -1, -1):
            theta = angle - step*0.035
            draw.polygon([(cx, cy), (cx+rx*math.cos(theta), cy+ry*math.sin(theta)),
                          (cx+rx*math.cos(theta-0.04), cy+ry*math.sin(theta-0.04))],
                         fill=(*color, round(100*(1-step/25))))
        draw.line([(cx, cy), (cx+rx*math.cos(angle), cy+ry*math.sin(angle))],
                  fill=(*bright, 220), width=1)
    if "waves" in selected:
        for index in range(22):
            px = pad*0.8 + (width-pad*1.6)*index/21
            pulse = 0.5 + 0.5*math.sin(angle*2 + index*0.8)
            reach = pad * (0.1 + 0.24*pulse)
            for side in (-1, 1):
                py = cy + side*ry*0.86
                draw.line([(px, py), (px, py+side*reach)], fill=(*color, 180), width=2)
                draw.ellipse((px-1, py+side*reach-1, px+1, py+side*reach+1), fill=(*bright, 225))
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
                   "chain", "portals", "starburst", "magic_grid"}:
        _draw_ornament_effects(layer, pad, color, phase, selected)
    if selected & {"constellation", "saturn", "crescent", "lanterns", "snowflakes",
                   "swords", "shield", "ribbons", "hexagons", "light_curtain"}:
        _draw_fantasy_effects(layer, pad, color, phase, selected)
    if selected & {"fan", "peacock", "hourglass", "dreamcatcher", "beads",
                   "music_notes", "paper_planes", "scroll", "compass", "dragon_scales"}:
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
    if not (glow or shimmer or particles or selected):
        raise ValueError("Vui lòng bật ít nhất một hiệu ứng.")
    image = image.convert("RGBA")
    alpha = image.getchannel("A")
    box = alpha.getbbox()
    if box is None or alpha.getextrema()[0] != 0:
        raise ValueError("Ảnh phải có nội dung và nền trong suốt.")
    image = image.crop(box)
    pad = max(12, min(48, round(max(image.size) * 0.12)))
    if selected:
        pad = max(20, pad)
    width, height = image.width + pad * 2, image.height + pad * 2
    if width * height * frame_count > 24_000_000:
        raise ValueError("Ảnh quá lớn để tạo hiệu ứng. Hãy giảm kích thước ảnh gốc.")
    base = Image.new("RGBA", (width, height))
    base.paste(image, (pad, pad))
    alpha = base.getchannel("A")
    fire_anchors = []
    if "fire" in selected:
        for index in range(14):
            px = pad + round((image.width-1) * index / 13)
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
