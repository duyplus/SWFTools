#!/usr/bin/env python3
"""SWFTools — GIF to SWF converter (GUI + CLI).

Launch with no arguments (or `--gui`) to open the modern dark-mode GUI,
or pass CLI arguments for batch/automated conversion.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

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
    parser.add_argument("--icon", action="store_true", help="Đặt tên file đầu ra là icon.swf")
    parser.add_argument("-r", "--recursive", action="store_true", help="Quét đệ quy thư mục con")
    args = parser.parse_args(args_list)

    if not 1 <= args.fps <= 60:
        parser.error("--fps phải nằm trong khoảng 1..60")

    src = Path(args.input)
    if not src.exists():
        print(f"Không tìm thấy: {src}", file=sys.stderr)
        return 1

    if src.is_file():
        if args.output:
            dst = Path(args.output)
        elif args.icon:
            dst = src.with_name("icon.swf")
        else:
            dst = src.with_suffix(".swf")
        w, h, n_frames = convert_file(src, dst, args.fps, args.fixed_fps)
        print(f"OK: {src} -> {dst} ({w}x{h}, {n_frames} frame GIF)")
        return 0

    gif_files, _ = collect_gif_paths([src], recursive=args.recursive)
    if not gif_files:
        print(f"Không tìm thấy file .gif nào trong: {src}")
        return 0

    for gif_file in gif_files:
        dst = gif_file.with_name("icon.swf") if args.icon else gif_file.with_suffix(".swf")
        w, h, n_frames = convert_file(gif_file, dst, args.fps, args.fixed_fps)
        print(f"OK: {gif_file} -> {dst} ({w}x{h}, {n_frames} frame GIF)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
