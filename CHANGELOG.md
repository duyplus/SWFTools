# Changelog

Tất cả các thay đổi đáng chú ý của **SWFTools** sẽ được ghi lại tại tệp này.

## [1.0.0] - 2026-12-30

Phiên bản phát hành đầu tiên của **SWFTools** — ứng dụng desktop Windows (kèm CLI) chạy hoàn toàn cục bộ, gồm 2 công cụ chính: **Tạo ảnh động từ ảnh tĩnh** và **Chuyển đổi GIF → SWF**.

### Thêm mới

#### Tạo ảnh động
- Nhận ảnh tĩnh `PNG`, `WebP`, `GIF` (lấy khung đầu), `JPEG`, `BMP` và xuất vòng lặp trong suốt **24 khung hình / 1 giây**.
- **60 hiệu ứng** (chia 6 trang `Tab 1`–`Tab 6`, có thể bật kết hợp tự do), bao gồm nhóm cơ bản (`Hào quang`, `Ánh sáng quét`, `Hạt sáng`) và 57 hiệu ứng bổ sung (`Lửa viền`, `Viền tia điện`, `Vòng phép`, `Viền neon nhịp`, `Bụi vàng bay`, `Bùng nổ sáng`, `Lửa linh hồn`, `Lông phượng hoàng`, `Viền kim cương`, `Vệt lửa bay`, `Thác sao rơi`, `Ngọc lấp lánh`, `Lưỡi kiếm khí`, `Vòng sao xoay`, …).
- **8 hiệu ứng Chuyển động & biến dạng:** `Lơ lửng`, `Nhịp thở`, `Lắc lư`, `Rung nhẹ`, `Đàn hồi`, `Gợn sóng`, `Nảy nhịp`, `Nghiêng trượt` — có thể dùng độc lập hoặc kết hợp với 60 hiệu ứng trên.
- **Hover xem trước động:** Rê chuột lên bất kỳ công tắc hiệu ứng nào để xem trước vòng lặp động ngay cạnh công tắc (render nền, tự lưu cache, khung ôm sát ảnh).
- Bộ chọn **màu hiệu ứng** hiện đại dạng thanh bo tròn với 8 màu gợi ý SVG và bảng chọn màu tùy chỉnh.
- Tùy chọn **Xóa nền đồng nhất từ viền** và **Căn giữa** (tự đặt trọng tâm vùng nội dung vào giữa khung xuất, chừa lề hiệu ứng).
- Xem trước trực tiếp trên nền caro, nút **Tạm dừng / Tiếp tục**, **Hủy** tác vụ nền và xuất ra **SWF** (alpha mềm) hoặc **GIF** (trong suốt 1-bit).

#### Chuyển đổi GIF → SWF
- Chuyển đổi hàng loạt **GIF → SWF v10 (`CWS`, AS3, RGBA lossless)** giữ nguyên kênh alpha và hỗ trợ tên tệp/thư mục tiếng Việt.
- Kéo thả trực tiếp tệp hoặc thư mục từ Windows Explorer vào ứng dụng; nút gộp **Chọn GIF...** (menu chọn tệp `Ctrl+O` hoặc chọn thư mục `Ctrl+Shift+O`).
- Xóa nền đa màu thuần Python: chế độ **Từ viền / Toàn ảnh**, thanh chỉnh **Độ lệch màu**, **Làm mịn**, khử nhiễu, và chấm màu trung vị `3×3` trực tiếp trên ảnh xem trước.
- Hỗ trợ tùy chỉnh FPS, quét thư mục con (`-r`), cắt viền, đổi kích thước, so sánh **Xem gốc / Kết quả** tức thì và hủy tác vụ nền.
- Hỗ trợ giao diện dòng lệnh (**CLI**) cho tự động hóa và xử lý hàng loạt.

#### Giao diện & Đóng gói
- Giao diện tối hiện đại (OLED), hỗ trợ HiDPI, icon SVG sắc nét, thanh tab bo tròn tùy chỉnh và thanh tiêu đề theo mặc định Windows.
- Popup **Thông tin** khi nhấn vào logo `icon.ico` ở thanh điều hướng trên cùng.
- Script đóng gói `build.bat` / `build.ps1` (hỗ trợ **Nuitka** mặc định và **PyInstaller**), xuất trực tiếp `SWFTools.exe` tại thư mục gốc và tự dọn tệp build tạm.
- Bộ kiểm thử tự động `unittest` cho lõi xử lý, giao diện và Win32 helpers.
