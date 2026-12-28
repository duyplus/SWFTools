#!/usr/bin/env python3
"""SWFTools — GIF to SWF converter (GUI + CLI).

Launch with no arguments (or `--gui`) to open the modern dark-mode GUI,
or pass CLI arguments for batch/automated conversion.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from swftools.core.bgremove import BgRemoveConfig, parse_hex_color
from swftools.core.gif2swf import build_swf, collect_gif_paths, convert_file, decode_gif

__all__ = ["decode_gif", "build_swf", "convert_file", "main"]


def main(argv: list[str] | None = None) -> int:
    args_list = sys.argv[1:] if argv is None else argv
    if not args_list or args_list == ["--gui"]:
        from swftools.ui.app import launch_gui

        return launch_gui()

    parser = argparse.ArgumentParser(description="Chuyển ảnh GIF (tĩnh/động) sang SWF chuẩn NewTitleIcon.")
    parser.add_argument("input", help="Đường dẫn file .gif hoặc thư mục chứa .gif")
    parser.add_argument("output", nargs="?", help="File .swf đầu ra (chỉ dùng khi input là 1 file)")
    parser.add_argument("--fps", type=int, default=24, help="FPS của SWF (mặc định: 24)")
    parser.add_argument("--fixed-fps", action="store_true", help="Mỗi frame GIF thành đúng 1 frame SWF")
    parser.add_argument("-r", "--recursive", action="store_true", help="Quét đệ quy thư mục con")
    parser.add_argument("--remove-bg", action="store_true", help="Tự động xóa nền đồng nhất của GIF")
    parser.add_argument("--bg-mode", choices=("edge", "global"), default="edge", help="Chế độ xóa nền (mặc định: edge)")
    parser.add_argument("--bg-color", action="append", default=[], help="Màu nền hex RRGGBB (lặp lại nhiều lần để xóa nhiều màu)")
    parser.add_argument("--bg-tolerance", type=int, default=28, help="Độ lệch màu nền 0..120 (mặc định: 28)")
    parser.add_argument("--bg-softness", type=int, default=12, help="Độ mịn viền 0..60 (mặc định: 12)")
    parser.add_argument("--despeckle", action="store_true", default=False, help="Bật lọc hạt nhiễu lẻ 1px")
    parser.add_argument("--no-despeckle", action="store_false", dest="despeckle", help="Tắt lọc hạt nhiễu lẻ 1px")
    parser.add_argument("--auto-crop", action="store_true", help="Cắt gọn vùng trong suốt thừa quanh ảnh")
    parser.add_argument("--resize", help="Đổi kích thước đầu ra WxH, W, hoặc xH (vd: 128x128)")
    parser.add_argument("--no-smooth", action="store_true", help="Tắt làm mượt bitmap khi phóng/thu trong Flash")
    args = parser.parse_args(args_list)

    if not 1 <= args.fps <= 60:
        parser.error("--fps phải nằm trong khoảng 1..60")

    resize_arg: tuple[int | None, int | None] | None = None
    if args.resize:
        raw_r = args.resize.lower().strip()
        try:
            if "x" in raw_r:
                w_s, h_s = raw_r.split("x", 1)
                resize_arg = (int(w_s) if w_s else None, int(h_s) if h_s else None)
            else:
                resize_arg = (int(raw_r), None)
        except ValueError:
            parser.error(f"--resize không hợp lệ: {args.resize!r} (vd: 128x128, 128, x128)")

    parsed_colors: list[tuple[int, int, int]] = []
    for raw_c in args.bg_color:
        try:
            parsed_colors.append(parse_hex_color(raw_c))
        except ValueError as exc:
            parser.error(str(exc))

    bg_cfg = BgRemoveConfig(
        enabled=args.remove_bg,
        mode=args.bg_mode,
        colors=tuple(parsed_colors),
        tolerance=args.bg_tolerance,
        softness=args.bg_softness,
        despeckle=args.despeckle,
        auto_crop=args.auto_crop,
    )

    src = Path(args.input)
    if not src.exists():
        print(f"Không tìm thấy: {src}", file=sys.stderr)
        return 1

    if src.is_file():
        dst = Path(args.output) if args.output else src.with_suffix(".swf")
        w, h, n_frames = convert_file(
            src,
            dst,
            args.fps,
            args.fixed_fps,
            bg_remove=bg_cfg,
            resize=resize_arg,
            smooth=not args.no_smooth,
        )
        print(f"OK: {src} -> {dst} ({w}x{h}, {n_frames} frame GIF)")
        return 0

    gif_files, _ = collect_gif_paths([src], recursive=args.recursive)
    if not gif_files:
        print(f"Không tìm thấy file .gif nào trong: {src}")
        return 0

    for gif_file in gif_files:
        dst = gif_file.with_suffix(".swf")
        w, h, n_frames = convert_file(
            gif_file,
            dst,
            args.fps,
            args.fixed_fps,
            bg_remove=bg_cfg,
            resize=resize_arg,
            smooth=not args.no_smooth,
        )
        print(f"OK: {gif_file} -> {dst} ({w}x{h}, {n_frames} frame GIF)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
