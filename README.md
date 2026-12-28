# SWFTools — GIF to SWF

Công cụ chuyển đổi ảnh **GIF (tĩnh & động)** sang **SWF v10 (`CWS`, ActionScript 3, RGBA lossless)** viết bằng Python thuần (0 thư viện ngoài khi chạy), có cả giao diện **GUI hiện đại** lẫn **CLI**.

## Tính năng chính
- **Giao diện tối hiện đại** (HiDPI, thanh tiêu đề tối Windows 10/11).
- **Kéo & thả trực tiếp** một hoặc nhiều file `.gif` / thư mục từ Windows Explorer (hỗ trợ đường dẫn tiếng Việt Unicode).
- **Xem trước GIF động** trực tiếp trên nền caro trong suốt (có tạm dừng/tiếp tục).
- **Chuyển đổi hàng loạt** trên luồng nền với thanh tiến trình, nút **Hủy**, và cảnh báo nếu trùng đường dẫn đầu ra.
- **Xóa nền nhiều màu thuần Python:** Tự nhận nhiều màu nền từ viền hoặc **chấm màu trung vị 3×3 trực tiếp trên ảnh Xem trước** / `+ Chọn màu`, hỗ trợ **Từ viền / Toàn ảnh**, **Độ lệch màu**, **Làm mịn**, **Khử nhiễu** và **Cắt viền**.
- **Xem trước nhanh & So sánh Gốc/Kết quả:** Xử lý xem trước mượt với nút **Xem gốc**, khi xuất SWF vẫn xử lý ở nguyên độ phân giải gốc; hỗ trợ **Đổi kích thước (Resize)**.
- **Tương thích CLI cũ** khi truyền tham số dòng lệnh.

## Chạy từ mã nguồn (Python 3.10+) — 0 thư viện ngoài

Mở GUI:
```bash
python main.py
```

Hoặc chạy CLI:
```bash
python main.py input.gif [output.swf]
python main.py folder_path [-r] [--fps 24] [--fixed-fps] [--remove-bg] [--bg-mode edge|global] [--bg-color 444444 --bg-color 666666] [--bg-tolerance 28] [--bg-softness 12] [--despeckle] [--auto-crop] [--resize 128x128]
```

## Đóng gói file `.exe`

Yêu cầu cài công cụ build (chọn 1 trong 2):
- **Nuitka (mặc định, khuyến nghị):** `python -m pip install --upgrade nuitka zstandard`
- **PyInstaller:** `python -m pip install pyinstaller`

Nhấp đúp **`build.bat`** (hoặc chạy trong terminal):
```bat
build.bat
```
Hoặc chỉ định bundler:
```bat
build.bat nuitka
build.bat pyinstaller
```
Script sẽ tự động chạy toàn bộ unit test, build ra `dist\SWFTools.exe` và dọn sạch các file/thư mục build tạm.

## Kiểm thử & Cấu trúc dự án

Chạy bộ test (`unittest`):
```bash
python -m unittest discover -s tests -v
```

```text
SWFTools/
├── main.py                  # Điểm vào kép (GUI khi không đối số, CLI khi có đối số)
├── build.bat                # Script build 1-click trên Windows
├── build_exe.ps1            # Test, đóng gói (Nuitka / PyInstaller) và dọn file build tạm
├── swftools/
│   ├── core/gif2swf.py      # Giải mã GIF, mã hóa SWF v10 CWS, gom tệp & lập lịch đích
│   └── ui/
│       ├── app.py           # Giao diện GUI chính (tkinter / ttk)
│       ├── preview.py       # Thu phóng & mã hóa PNG xem trước thuần Python
│       └── win32.py         # Win32 ctypes: HiDPI, dark titlebar, WM_DROPFILES
└── tests/                   # Bộ kiểm thử unittest
```
