# My2Brain — Trợ lý Bộ não thứ 2 cục bộ (Hybrid-Smart)

Trợ lý cá nhân chạy trực tiếp trên máy tính của bạn: lưu trữ và phân loại mọi định dạng tài liệu/ghi chú (ngày tháng Dương & Âm lịch, bảo hành, công việc năm, sở thích, giấy tờ nhạy cảm...), theo dõi đủ **4 mốc thời gian** để trả lời chính xác *"đã như thế bao lâu?"*, hỗ trợ **Web App cục bộ** kết hợp **Telegram Bot** trên điện thoại.

## Tính năng cốt lõi

- **Chế độ AI `Hybrid-Smart` tách rõ 2 vùng `Private 🔒` và `Normal`**:
  - **Vùng `Private 🔒`**: Khóa cứng 100% xử lý cục bộ (`Ollama` / Heuristic cục bộ), tuyệt đối không gửi dữ liệu ra Cloud. Bạn có thể tạo miền mới thẳng vào `Private 🔒` hoặc chuyển miền/mục bất kỳ vào `Private 🔒`.
  - **Vùng `Normal`**: Tìm kiếm SQLite + FTS5 + Vector cục bộ, kết hợp Gemini API (tùy chọn) để phân loại nhanh & đọc ảnh hóa đơn chuẩn; kèm **1 nút gạt chuyển 100% Offline** bất cứ lúc nào.
- **Tự tạo thêm Miền động (Custom Domains)**: Nút tạo miền mới (*Tên + Mô tả cho AI hiểu + Ví dụ mẫu + chọn vùng `Private` hay `Normal`*) kèm tính năng **Quét & phân loại lại dữ liệu cũ** (xem trước trước khi chuyển).
- **Toàn quyền Thêm · Sửa · Xóa (Full CRUD)**:
  - Sửa trực tiếp tiêu đề, nội dung, miền, thẻ, vùng `Private/Normal`, ngày bắt đầu thực tế và từng thực thể (Ngày cần nhớ Dương/Âm, Bảo hành, Công việc, Sở thích).
  - Xóa mềm vào **Thùng rác** (khôi phục được) hoặc **Xóa vĩnh viễn** đồng bộ sạch SQLite, FTS5, Vector, Markdown Vault và file gốc.
- **4 mốc thời gian chuẩn xác**: `ingested_at` (lúc lưu), `source_created_at` (EXIF/metadata gốc), `effective_date` (ngày bắt đầu thực tế), `updated_at` + lịch sử thay đổi.
- **Đa định dạng file & tương thích Obsidian**: Nạp PDF, DOCX, XLSX, CSV, TXT, MD, JSON, ICS, HTML, Ảnh, Audio và mọi file khác; lưu bản gốc bất biến trong `My2Brain_Data/01_Raw_Archive/` và xuất ghi chú Markdown chuẩn trong `My2Brain_Data/02_Vault/`.
- **Telegram Bot (Long-Polling)**: Không cần mở port mạng hay thuê VPS. Khóa chặt theo `ALLOWED_TELEGRAM_USER_ID`, hỗ trợ gửi text/ảnh/file/voice để lưu nhanh, hỏi đáp, nút bấm duyệt/đổi miền/xóa và nhận bản tin nhắc việc hàng sáng.

## Khởi chạy nhanh (1 lệnh)

```bash
chmod +x start.sh
./start.sh
```

Sau đó mở trình duyệt tại: **http://127.0.0.1:8000**

## Chế độ phát triển (Backend + Vite hot reload)

```bash
# Terminal 1 — Backend
.venv/bin/uvicorn backend.app.main:app --reload --host 127.0.0.1 --port 8000

# Terminal 2 — Frontend
cd frontend && npm run dev
```

## Cấu hình AI & Telegram (trực tiếp trên Web UI → mục **Cài đặt**)

1. **Ollama cục bộ (khuyên cài cho vùng Private 🔒)**:
   ```bash
   curl -fsSL https://ollama.com/install.sh | sh
   ollama pull qwen2.5:7b
   ollama pull bge-m3
   # Tùy chọn đọc ảnh cục bộ:
   ollama pull qwen2.5vl:7b
   ```
2. **Gemini API Key (tùy chọn cho vùng Normal nhanh & đọc ảnh hóa đơn sắc nét)**: dán trực tiếp vào mục **Cài đặt** trên Web UI.
3. **Telegram Bot**:
   - Tạo bot với `@BotFather` để lấy `Bot Token`.
   - Nhắn `@userinfobot` để lấy `User ID` của bạn (bắt buộc để khóa quyền truy cập duy nhất cho bạn).
   - Dán cả hai vào mục **Cài đặt** trên Web UI → bấm **Lưu toàn bộ cài đặt**.

## Chạy bộ kiểm thử tự động

```bash
.venv/bin/pytest -v
```
