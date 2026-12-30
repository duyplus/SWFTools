![](https://capsule-render.vercel.app/api?type=waving&height=200&color=gradient&text=SWFTools&fontAlignY=40)

Công cụ Windows gồm 2 chức năng chính: **Tạo ảnh động từ ảnh tĩnh** (tab mặc định) và **Chuyển đổi GIF → SWF v10 (`CWS`, AS3, RGBA lossless)**, kèm CLI. Chạy hoàn toàn cục bộ (chỉ dùng `Pillow` + Python stdlib + `tkinter`/Tcl-Tk 9.0).

![Release Date](https://img.shields.io/github/release-date/duyplus/SWFTools?style=flat-square)
[![Release](https://img.shields.io/github/v/release/duyplus/SWFTools?style=flat-square)](https://github.com/duyplus/SWFTools/releases)
![Downloads](https://img.shields.io/github/downloads/duyplus/SWFTools/total?style=flat-square)

## Tính năng chính

- **Tạo ảnh động (Tab 1):** Nhận PNG/WebP/GIF/JPEG/BMP, tạo vòng lặp 24 frame / 1 giây với **60 hiệu ứng** (chia 6 trang, kết hợp tự do), chọn màu nhanh SVG + bảng màu tùy chỉnh, tùy chọn xóa nền từ viền, xem trước/tạm dừng, xuất **SWF** (alpha mềm) hoặc **GIF** (trong suốt 1-bit).
- **GIF → SWF (Tab 2):** Chuyển đổi hàng loạt có kéo thả Windows Explorer (hỗ trợ tên tiếng Việt), xóa nền đa màu (chấm màu trung vị 3×3 trực tiếp trên ảnh xem trước), cắt viền, đổi kích thước, so sánh **Xem gốc / Kết quả** và hủy tác vụ nền.
- **Giao diện tối hiện đại:** HiDPI, thanh tiêu đề tối Windows 10/11, icon SVG mượt.

## Cài đặt & Chạy

Mở trực tiếp `SWFTools.exe` (nếu đã build), hoặc chạy từ mã nguồn (Python 3.10+, khuyến nghị **3.14** kèm Tcl/Tk 9.0+):

```bash
python -m pip install -r requirements.txt
python main.py
```

### CLI (chuyển GIF → SWF)

```bash
python main.py input.gif [output.swf]
python main.py folder_path [-r] [--fps 24] [--fixed-fps] [--remove-bg] [--bg-mode edge|global] [--bg-color 444444] [--bg-tolerance 28] [--bg-softness 12] [--despeckle] [--auto-crop] [--resize 128x128]
```

## Lưu ý nhanh (Tạo ảnh động)

- Ưu tiên ảnh PNG/WebP có nền trong suốt (GIF chỉ lấy frame đầu); ảnh rỗng hoặc chưa tách nền sẽ bị từ chối.
- Giới hạn: ảnh gốc tối đa **4 triệu px**, tổng 24 frame sau cắt/thêm lề tối đa **24 triệu px**.
- **SWF** giữ alpha mềm của viền sáng; **GIF** chỉ hỗ trợ trong suốt 1-bit (mọi trình xem ảnh/trình duyệt đều mở được). Không cho phép ghi đè lên file ảnh gốc.

## Đóng gói `.exe`

Cài 1 trong 2 công cụ:
- **Nuitka (mặc định):** `python -m pip install --upgrade nuitka zstandard`
- **PyInstaller:** `python -m pip install pyinstaller`

Chạy `build.bat` (hoặc `build.bat nuitka` / `build.bat pyinstaller`). Script tự chạy `unittest`, xuất `SWFTools.exe` tại thư mục gốc và dọn sạch file build tạm.

## Kiểm thử & Cấu trúc

```bash
python -m unittest discover -s tests -v
```

```text
SWFTools/
├── main.py                  # Điểm vào GUI / CLI
├── build.bat / build.ps1    # Test, đóng gói .exe và dọn rác build
├── core/                    # gif2swf.py, bgremove.py, animation.py
├── interface/               # app.py, animation.py, widgets.py, preview.py, icons.py, win32.py
└── tests/                   # Bộ kiểm thử unittest
```

## Giấy phép

Dự án được phát hành theo giấy phép **MIT License**.
Xem chi tiết tại [MIT License](https://github.com/duyplus/SWFTools/blob/main/LICENSE).
