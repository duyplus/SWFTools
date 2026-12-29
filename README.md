# SWFTools — GIF to SWF & Tạo ảnh động

Công cụ chuyển đổi **GIF sang SWF v10 (`CWS`, ActionScript 3, RGBA lossless)** và **tạo ảnh động từ ảnh tĩnh**, có GUI hai tab và CLI. Phần tạo ảnh động dùng Pillow, chạy tại máy, không cần AI/API hoặc GPU.

## Tính năng chính

- **Hai tab:** `GIF → SWF` giữ luồng chuyển đổi hiện tại; `Tạo ảnh động` tạo vòng lặp từ ảnh gốc.
- **60 hiệu ứng trên sáu trang Tab 1–Tab 6:** Bật riêng hoặc kết hợp hiệu ứng giữa các trang, chọn màu và xem trước/tạm dừng. Danh sách đầy đủ ở bên dưới.
- **Tạo ảnh động nền trong suốt:** Nhận PNG/WebP/GIF/JPEG/BMP; tạo vòng lặp 24 khung hình trong 1 giây, xuất SWF hoặc PNG động (APNG) giữ alpha mềm.
- **Giao diện tối hiện đại** (HiDPI, thanh tiêu đề tối Windows 10/11).
- **Kéo & thả trực tiếp** một hoặc nhiều file `.gif` / thư mục từ Windows Explorer (hỗ trợ đường dẫn tiếng Việt Unicode).
- **Xem trước GIF động** trực tiếp trên nền caro trong suốt (có tạm dừng/tiếp tục).
- **Chuyển đổi hàng loạt** trên luồng nền với thanh tiến trình, nút **Hủy**, và cảnh báo nếu trùng đường dẫn đầu ra.
- **Xóa nền nhiều màu thuần Python:** Tự nhận nhiều màu nền từ viền hoặc **chấm màu trung vị 3×3 trực tiếp trên ảnh Xem trước** / `+ Chọn màu`, hỗ trợ **Từ viền / Toàn ảnh**, **Độ lệch màu**, **Làm mịn**, **Khử nhiễu** và **Cắt viền**.
- **Xem trước nhanh & So sánh Gốc/Kết quả:** Xử lý xem trước mượt với nút **Xem gốc**, khi xuất SWF vẫn xử lý ở nguyên độ phân giải gốc; hỗ trợ **Đổi kích thước (Resize)**.
- **Tương thích CLI cũ** khi truyền tham số dòng lệnh.

## Mở ứng dụng

Nếu đã có bản đóng gói, mở `SWFTools.exe` ngay tại thư mục gốc dự án.

Để chạy từ mã nguồn, dùng **Python 3.10+**. Giao diện hiện cần **tkinter và Tcl/Tk 9.0+** để hiển thị biểu tượng SVG; đây là thành phần của bản cài Python, không cài bằng `pip`. Môi trường đã kiểm tra: Python 3.14, Tcl/Tk 9.0, Pillow 13.0.0.

`requirements.txt` chỉ chứa **Pillow**, thư viện bên ngoài cần để chạy ứng dụng. Cài bằng lệnh:

```bash
python -m pip install -r requirements.txt
```

Mở GUI:

```bash
python main.py
```

## Tạo ảnh động từ ảnh tĩnh

1. Mở tab chính **Tạo ảnh động**, nhấn **Chọn ảnh gốc** hoặc kéo thả một ảnh vào ứng dụng. Khi chọn ảnh, ứng dụng tự tạo bản xem trước với lựa chọn hiện tại.
2. Ưu tiên ảnh PNG/WebP đã có nền trong suốt. Nếu ảnh còn nền đồng nhất, bật **Xóa nền đồng nhất từ viền**, rồi nhấn **Tạo ảnh động**.
3. Chọn ít nhất một hiệu ứng trong **Tab 1–Tab 6** và chọn màu. Có thể kết hợp các hiệu ứng ở nhiều trang; chuyển trang giữ nguyên lựa chọn.
4. Sau mỗi lần thay đổi hiệu ứng hoặc màu, nhấn **Tạo ảnh động** để cập nhật xem trước. Có thể tạm dừng/tiếp tục hoạt ảnh trước khi xuất.
5. Nhấn **Xuất SWF** hoặc **Xuất PNG động** và chọn nơi lưu. Ứng dụng không cho xuất đè lên ảnh gốc.

### Danh sách 60 hiệu ứng

Sáu trang dưới đây nằm bên trong tab chính **Tạo ảnh động**. Mỗi trang có 10 hiệu ứng, bố trí hai cột.

| Trang | Thứ tự | Hiệu ứng |
| --- | --- | --- |
| **Tab 1** | 1–10 | Hào quang, Ánh sáng quét, Hạt sáng, Lửa viền, Tia điện, Vòng phép, Sao lấp lánh, Trái tim bay, Tuyết rơi, Tia sáng |
| **Tab 2** | 11–20 | Viền cầu vồng, Sóng năng lượng, Hạt quỹ đạo, Sao băng, Bong bóng, Cánh hoa bay, Lá rơi, Pháo giấy, Khói sương, Dải cực quang |
| **Tab 3** | 21–30 | Viền plasma, Mảnh băng, Bướm bay, Pháo hoa, Chuỗi xoắn kép, Tinh thể xoay, Quét radar, Sóng âm, Bánh răng phép, Lốc xoáy |
| **Tab 4** | 31–40 | Cổ tự xoay, Lông vũ bay, Mưa ánh sáng, Vương miện sáng, Cánh năng lượng, Sen ánh sáng, Dây xích sáng, Cổng không gian, Mặt trời xoay, Lưới ma thuật |
| **Tab 5** | 41–50 | Chòm sao, Vành đai hành tinh, Trăng lưỡi liềm, Đèn lồng bay, Hoa tuyết xoay, Kiếm giao nhau, Khiên năng lượng, Dải lụa bay, Lục giác nổi, Rèm ánh sáng |
| **Tab 6** | 51–60 | Quạt ánh sáng, Đuôi công, Đồng hồ cát, Bùa bắt giấc mơ, Chuỗi ngọc sáng, Nốt nhạc bay, Máy bay giấy, Cuộn thư phép, La bàn xoay, Vảy rồng |

Hào quang, Ánh sáng quét và Hạt sáng được bật mặc định; các hiệu ứng còn lại mặc định tắt. Hiệu ứng trang trí nằm phía sau ảnh gốc để giữ chữ rõ; Ánh sáng quét chỉ làm sáng phần nội dung bằng màu trắng ấm cố định. Viền cầu vồng dùng bảng màu cố định; các hiệu ứng còn lại sử dụng màu đã chọn hoặc các sắc độ của màu đó.

### Nền trong suốt và giới hạn

- Ảnh phải có nội dung và nền trong suốt; ảnh chưa xóa được nền hoặc hoàn toàn rỗng sẽ bị từ chối. GIF đầu vào chỉ lấy khung hình đầu.
- Vùng trong suốt thừa được cắt gọn và thêm lề cho hiệu ứng, vì vậy kích thước đầu ra có thể khác ảnh gốc.
- Ảnh đầu vào tối đa **4 triệu điểm ảnh**. Tổng vùng ảnh của 24 khung hình sau khi cắt và thêm lề tối đa **24 triệu điểm ảnh**; nếu vượt giới hạn, hãy giảm kích thước ảnh gốc.
- SWF và APNG giữ nền trong suốt cùng alpha mềm của viền sáng. Nền caro chỉ xuất hiện trong xem trước. **PNG động** là APNG, cần trình xem hỗ trợ hoạt ảnh; tab này không xuất GIF vì GIF không giữ đầy đủ alpha.
- Các hiệu ứng được lập trình sẵn, chạy tại máy; không tự tách riêng cánh/rồng/vòng phép từ ảnh phẳng.

## Chuyển GIF sang SWF

Trong tab chính **GIF → SWF**, chọn hoặc kéo thả các file GIF/thư mục, xem trước và điều chỉnh xóa nền hoặc kích thước nếu cần, rồi chuyển đổi. Tab này hỗ trợ xử lý hàng loạt và hủy tác vụ.

CLI hiện phục vụ chuyển GIF sang SWF:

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
Script sẽ tự động chạy toàn bộ unit test, build ra `SWFTools.exe` ngay tại thư mục gốc dự án và dọn sạch các file/thư mục build tạm.

Nếu khi đóng gói có cảnh báo thiếu Windows Runtime DLL, máy chạy bản EXE cần được cài Windows Runtime tương ứng.

## Kiểm thử & Cấu trúc dự án

Chạy bộ test (`unittest`):

```bash
python -m unittest discover -s tests -v
```

Bộ kiểm thử bao gồm chuyển đổi GIF/SWF, xóa nền, chuyển động và độ trong suốt của từng hiệu ứng, xuất SWF/APNG, kết hợp hiệu ứng giữa các trang, bố cục sáu tab ở cửa sổ 1000×700 và vòng đời tác vụ nền.

```text
SWFTools/
├── main.py                  # Điểm vào kép (GUI khi không đối số, CLI khi có đối số)
├── requirements.txt         # Thư viện xử lý ảnh Pillow
├── build.bat                # Script build 1-click trên Windows
├── build.ps1                # Test, đóng gói (Nuitka / PyInstaller) và dọn file build tạm
├── icon.ico                 # Biểu tượng ứng dụng
├── core/
│   ├── gif2swf.py           # Giải mã GIF, mã hóa SWF, gom tệp & lập lịch đích
│   ├── bgremove.py          # Xóa nền, cắt viền và đổi kích thước ảnh
│   └── animation.py         # Tạo khung hình hiệu ứng RGBA và xuất SWF/APNG
├── ui/
│   ├── app.py               # Giao diện GUI chính (tkinter / ttk)
│   ├── animation.py         # Tab tạo ảnh động từ ảnh tĩnh
│   ├── preview.py           # Thu phóng & mã hóa PNG xem trước thuần Python
│   ├── icons.py             # Các biểu tượng SVG
│   ├── widgets.py           # Thành phần giao diện dùng chung
│   └── win32.py             # Win32 ctypes: HiDPI, dark titlebar, WM_DROPFILES
└── tests/                   # Bộ kiểm thử unittest
```
