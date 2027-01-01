# My2Brain — Trợ lý Bộ não thứ 2 cục bộ (`Hybrid-Smart`)

**My2Brain** là trợ lý quản lý tri thức và cuộc sống cá nhân chạy trực tiếp trên máy tính của bạn (Local-First). Bạn có thể đưa vào gần như mọi loại thông tin và định dạng tệp — ngày tháng Dương & Âm lịch Việt Nam, bảo hành, hóa đơn, ảnh thời khóa biểu, công việc trong năm, sở thích, ghi chú, giấy tờ quan trọng — để hệ thống tự động phân loại theo **Bộ sưu tập Miền**, theo dõi đủ **4 mốc thời gian** (*"đã như thế bao lâu?"*), chủ động nhắc hạn và trả lời có trích dẫn nguồn gốc qua **Web App cục bộ** lẫn **Telegram Bot** trên điện thoại.

---

## Điểm nổi bật & Kiến trúc cốt lõi

### 1. Chế độ AI `Hybrid-Smart` tách rạch ròi 2 vùng `Private 🔒` và `Normal`
- **Vùng `Private 🔒` (Khóa cứng 100% Local)**: Mặc định chứa miền *Tài chính & Giấy tờ*, cho phép bạn tạo miền mới thẳng vào Private hoặc chuyển bất kỳ miền/mục nào sang Private. Toàn bộ việc phân loại, OCR, tìm kiếm và trả lời khi chạm tới dữ liệu Private **tuyệt đối không gửi ra Cloud API**.
- **Vùng `Normal` (Nhanh & Thông minh)**: Tìm kiếm SQLite + FTS5 + Vector chạy 100% cục bộ; kết hợp **Gemini API** (tùy chọn) để đọc ảnh bảng biểu/hóa đơn sắc nét và trả lời nhanh, tự fallback về **Ollama cục bộ** → **Bộ xử lý cục bộ**; có sẵn **1 nút gạt chuyển 100% Offline** trên thanh bên bất cứ lúc nào.

### 2. Nạp mọi định dạng tệp, OCR cục bộ & Kiểm soát trước khi lưu
- Hỗ trợ **PDF, DOCX, XLSX, CSV, TXT, MD, JSON, YAML, ICS (lịch), HTML, Ảnh chụp (PNG/JPG/WEBP), Ghi âm** và mọi tệp khác; chống trùng theo mã băm `SHA-256`.
- **OCR cục bộ 100% Offline (`rapidocr-onnxruntime`)** giữ bố cục hàng/cột giúp đọc chữ trong ảnh hóa đơn, thời khóa biểu ngay cả khi chưa kết nối Gemini/Ollama; hỗ trợ **Multimodal Visual Q&A** (AI nhìn trực tiếp ảnh gốc để trả lời) và nút **"🔍 Quét đọc lại tệp"** cho tệp đã tải lên trước đó.
- **Quy trình nạp thông minh**:
  - Khi để **`✨ Để AI tự phân loại`**: thả tệp vào để tự động phân tích & nạp ngay (có nút bật/tắt).
  - Khi chọn **miền cụ thể**: tệp được xếp vào **hàng chờ** để bạn điền đủ tiêu đề, ghi chú đi kèm, ngày bắt đầu thực tế, thẻ rồi mới bấm tải lên.
- **Drop-Zone tự động**: Copy file vào `My2Brain_Data/00_Inbox/` (hoặc `00_Inbox/private/` cho tài liệu mật) để tự động nạp ngầm.

### 3. Bộ sưu tập Miền động & Lọc 2 tầng (`Two-stage Filtering`)
- Khởi tạo sẵn **8 miền đời sống** (chia rõ khu vực `Private 🔒` và `Normal`), cho phép **Thêm / Sửa / Xóa miền** tự do (Tên + Mô tả cho AI hiểu + Ví dụ mẫu + Mức bảo mật mặc định).
- **Mỗi miền là một Bộ sưu tập (Collection)**: bấm vào bất kỳ miền nào để duyệt toàn bộ mục lưu trữ bên trong theo dạng **Lưới thẻ (có ảnh thu nhỏ)** hoặc **Danh sách**, tìm kiếm, sắp xếp và thêm mới trực tiếp vào miền đó.
- **Quét & phân loại lại dữ liệu cũ bằng Lọc 2 tầng**: Tầng 1 chạy Hybrid Search (FTS5 + Vector cục bộ) trên toàn bộ kho dữ liệu để rút gọn lấy **Top 40 ứng viên** (< 0.2 giây), Tầng 2 mới thẩm định chi tiết (giữ nguyên khóa Private 🔒 Local) — an toàn và tiết kiệm quota kể cả khi kho có hàng nghìn mục.

### 4. Hệ thống 4 mốc thời gian & Lịch Âm Việt Nam chuẩn `UTC+7`
- Mỗi mục lưu trữ tách bạch **4 mốc thời gian**:
  1. `ingested_at`: Ngày giờ chính xác lúc lưu vào My2Brain.
  2. `source_created_at`: Thời điểm tạo file gốc (tự đọc từ EXIF ảnh / metadata PDF, Office).
  3. `effective_date`: Ngày bắt đầu thực tế trong nội dung (để tính chính xác *"đã như thế bao lâu?"* ra năm/tháng/ngày bằng Python, không để LLM tự nhẩm).
  4. `updated_at` + `document_history`: Lịch sử mọi lần chỉnh sửa.
- **Lịch Âm Việt Nam chuẩn `UTC+7`** (thuật toán thiên văn Hồ Ngọc Đức viết bằng pure Python, không dùng thư viện múi giờ Trung Quốc `UTC+8`) hỗ trợ đầy đủ **tháng nhuận (`is_leap_month`)** cho ngày giỗ, sinh nhật âm lịch, Tết.
- **Nhận diện lịch theo thứ tiếng Việt**: Hỏi trực tiếp *"Thứ 3 tuần sau tôi học gì?"* → hệ thống tự tính chính xác ngày Dương lịch mục tiêu và trích đúng lịch học của thứ đó.

### 5. Toàn quyền CRUD, Chống dữ liệu ma & SQLite SSOT (`Read-Only Vault`)
- **Full CRUD**: Sửa trực tiếp tiêu đề, nội dung, miền, thẻ, vùng `Private/Normal`, ngày thực tế và từng thực thể (Ngày cần nhớ Dương/Âm, Bảo hành, Công việc, Sở thích); xóa mềm vào **Thùng rác** (khôi phục được).
- **Xóa vĩnh viễn an toàn (`pending_purge`)**: Khi bấm xóa vĩnh viễn, 1 transaction SQLite lập tức đổi trạng thái sang `pending_purge` và xóa sạch FTS5 + Vector chunks + thực thể con (không bao giờ sinh dữ liệu ma). Background Worker dọn tuần tự **File gốc → File Markdown → mới `DELETE` dòng SQLite**, tự retry nếu file tạm bị khóa.
- **SQLite SSOT + Obsidian Read-Only Mirror (Hướng A)**: `My2Brain_Data/db/brain.db` là nguồn chân lý duy nhất. Thư mục `My2Brain_Data/02_Vault/` xuất Markdown chuẩn Obsidian ở chế độ **chỉ đọc (`chmod 0444`)** để xem và sao lưu, tránh xung đột đồng bộ 2 chiều; có sẵn nút **"Tái tạo lại Vault"** trong mục Cài đặt.
- **Giữ lịch sử Hỏi – Đáp trọn phiên**: Lịch sử câu hỏi được lưu trong `sessionStorage`, chuyển tab hay `F5` đều không mất cho đến khi đóng trình duyệt hoặc bấm xóa phiên.

### 6. Telegram Bot (Long-Polling) bảo mật cho điện thoại
- Chạy chế độ **Long-Polling** trực tiếp từ máy tính — **không cần mở port mạng, không cần IP tĩnh hay thuê VPS**.
- **Khóa chặt 1 chủ nhân** bằng `ALLOWED_TELEGRAM_USER_ID` (mọi tài khoản khác bị từ chối).
- Gửi text, ảnh, file hoặc voice để lưu nhanh kèm nút bấm ngay dưới tin nhắn (`✅ Đúng rồi` | `✏️ Đổi miền` | `🗑️ Xóa`); hỗ trợ `/ask`, `/save`, `/today`, `/due`, `/domains`.
- **Bảo vệ vùng Private 🔒 trên Telegram**: Bản tin sáng & `/today` gửi ra Telegram **tự động ẩn chi tiết mục Private** (chỉ báo số lượng mục Private sắp hạn để mở Web App xem). Tự cảnh báo nếu phát hiện nội dung giống CCCD/mật khẩu/sao kê vì Telegram Bot không hỗ trợ mã hóa đầu cuối (E2EE).

---

## Cấu trúc thư mục dự án

```text
My2Brain/
├── start.sh                     # Khởi chạy toàn bộ ứng dụng bằng 1 lệnh
├── .env.example                 # Mẫu biến môi trường (KHÔNG commit .env thật)
├── pyproject.toml               # Cấu hình pytest
├── docs/
│   └── ARCHITECTURE.md          # Tài liệu kiến trúc chi tiết
├── backend/
│   ├── requirements.txt         # Thư viện Python Backend
│   └── app/
│       ├── main.py              # FastAPI REST API + phục vụ Web UI build
│       ├── config.py            # Cấu hình .env + settings.json
│       ├── database.py          # SQLite + FTS5 + Vector + CRUD + pending_purge
│       ├── vault.py             # Raw Archive bất biến + Read-Only Markdown Vault
│       ├── lunar_vn.py          # Thuật toán Âm lịch Việt Nam UTC+7 & tháng nhuận
│       ├── utils.py             # 4 mốc thời gian, tính "đã bao lâu?", lịch thứ trong tuần
│       ├── embeddings.py        # Vector embeddings cục bộ (Ollama + fallback 0-dep)
│       ├── ai_router.py         # Hybrid-Smart Router (Gemini / Ollama / Heuristic)
│       ├── ingestion.py         # Trích xuất đa định dạng + RapidOCR + Lọc 2 tầng
│       ├── query_engine.py      # Agentic Query Router + Multimodal Visual Q&A
│       ├── scheduler.py         # Drop-Zone Watcher + Bản tin sáng + Purge Worker
│       └── telegram_bot.py      # Telegram Bot Long-Polling bảo mật
├── frontend/                    # Web App React + TypeScript + Vite
│   └── src/
│       ├── App.tsx
│       ├── api.ts
│       ├── types.ts
│       ├── styles.css
│       └── components/          # Dashboard, Ask, CaptureInbox, VaultCrud, Domains, DocumentDrawer, Settings
└── tests/
    └── test_my2brain.py         # Bộ kiểm thử tự động (pytest)
```

Dữ liệu cá nhân của bạn khi chạy sẽ nằm gọn trong **1 thư mục duy nhất** `My2Brain_Data/` (đã bị loại trừ khỏi Git trong `.gitignore`):

```text
My2Brain_Data/
├── 00_Inbox/                    # Thư mục thả file tự động (có thư mục con private/)
├── 01_Raw_Archive/              # Bản gốc bất biến theo năm/tháng (YYYY/MM/<hash>_<file>)
├── 02_Vault/                    # Ghi chú Markdown Read-Only (0444) tương thích Obsidian
├── 03_Trash/                    # Tạm giữ bản ghi đã xóa mềm
├── config/
│   ├── settings.json            # Cấu hình lưu từ Web UI (chứa API key cục bộ)
│   └── taxonomy.yaml            # Danh sách miền phân loại hiện tại
└── db/
    └── brain.db                 # SQLite SSOT (Documents, Entities, FTS5, Vectors, History)
```

---

## Cài đặt & Khởi chạy

### Yêu cầu hệ thống
- Linux / macOS (hoặc WSL2 trên Windows)
- Python **3.11+** (`venv` + `pip`)
- Node.js **18+** & `npm`

### 1. Chạy nhanh bằng 1 lệnh (Khuyên dùng)

```bash
chmod +x start.sh
./start.sh
```

Script sẽ tự tạo `.venv`, cài thư viện Python, build giao diện Web UI (nếu chưa có `frontend/dist`) và khởi chạy server tại:
👉 **http://127.0.0.1:8000**

### 2. Chế độ phát triển (Hot Reload Backend + Frontend)

```bash
# Terminal 1 — Backend (cổng 8000)
python3 -m venv .venv
.venv/bin/pip install -r backend/requirements.txt
.venv/bin/uvicorn backend.app.main:app --reload --host 127.0.0.1 --port 8000

# Terminal 2 — Frontend Vite (cổng 5173, tự proxy /api sang 8000)
cd frontend && npm install && npm run dev
```

---

## Cấu hình AI & Telegram Bot

Bạn có thể cấu hình trực tiếp trên Web UI tại mục **Cài đặt & Telegram** (hoặc sao chép `.env.example` thành `.env`):

1. **Ollama cục bộ (Khuyên dùng cho vùng `Private 🔒` & chế độ 100% Offline)**:
   ```bash
   curl -fsSL https://ollama.com/install.sh | sh
   ollama pull qwen2.5:7b       # Phân loại, JSON & trả lời tiếng Việt
   ollama pull bge-m3           # Embedding đa ngôn ngữ / tiếng Việt
   ollama pull qwen2.5vl:7b     # (Tùy chọn) Đọc ảnh hóa đơn / thời khóa biểu cục bộ
   ```
2. **Gemini API Key (Tùy chọn cho vùng `Normal`)**:
   - Tạo key tại Google AI Studio và dán vào mục **Cài đặt** trên Web UI (mặc định dùng `gemini-2.5-flash`).
   - Dữ liệu vùng `Private 🔒` sẽ **không bao giờ** đi qua key này.
3. **Telegram Bot**:
   - Tạo bot qua `@BotFather` để lấy `TELEGRAM_BOT_TOKEN`.
   - Nhắn `@userinfobot` để lấy ID số của bạn điền vào `ALLOWED_TELEGRAM_USER_ID` (bắt buộc để khóa quyền truy cập).
   - Dán cả hai vào mục **Cài đặt** → **Lưu toàn bộ cài đặt** → Bot tự khởi động Long-Polling ngay.
   - *Lưu ý*: Khi laptop tắt/ngủ, Telegram giữ hàng đợi tin nhắn gửi vào bot tối đa 24 giờ và My2Brain tự kéo về khi máy bật lại.

---

## Kiểm thử & Sao lưu

### Chạy bộ kiểm thử tự động

```bash
.venv/bin/pytest -v
```

Bộ test kiểm chứng đầy đủ: tạo miền Private/Normal động, tính chính xác 4 mốc thời gian & *"đã bao lâu?"*, khóa cứng Private không chạm Cloud, nạp đa định dạng (PNG OCR, DOCX, XLSX, ICS), đọc thời khóa biểu theo thứ tiếng Việt, Âm lịch Việt Nam `UTC+7` & tháng nhuận, bảo mật bản tin Telegram, Vault Read-Only `0444`, lọc 2 tầng và `pending_purge` worker.

### Sao lưu Bộ não thứ 2
Toàn bộ dữ liệu nằm gọn trong thư mục `My2Brain_Data/`. Bạn chỉ cần sao lưu hoặc đồng bộ mã hóa thư mục này (ví dụ bằng `Restic`, `BorgBackup` hoặc `Syncthing`).
