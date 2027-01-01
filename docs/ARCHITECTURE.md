# Kiến trúc Kỹ thuật — My2Brain

Tài liệu tóm tắt các quyết định kiến trúc cốt lõi của **My2Brain** để bảo trì và mở rộng lâu dài.

## 1. Kiến trúc 5 tầng

```mermaid
flowchart TD
    subgraph L1["1. Kênh nạp (Capture)"]
        C1["Web App (Staging theo miền / Tự nạp AI)"]
        C2["Drop-Zone 00_Inbox/ & 00_Inbox/private/"]
        C3["Telegram Bot (Long-Polling, vùng Normal)"]
    end

    subgraph L2["2. Ingestion & Phân loại"]
        I1["SHA-256 chống trùng + Lưu Raw Archive bất biến"]
        I2["Trích xuất đa định dạng (PDF/DOCX/XLSX/ICS/RapidOCR/Audio)"]
        I3["Hybrid-Smart AI Router (Private -> Local; Normal -> Gemini/Ollama/Heuristic)"]
    end

    subgraph L3["3. Lưu trữ SSOT (My2Brain_Data)"]
        D1["SQLite brain.db (SSOT: Documents, Entities, History, FTS5, Vectors)"]
        D2["01_Raw_Archive/ (Tệp gốc bất biến)"]
        D3["02_Vault/ (Read-Only Mirror chmod 0444 cho Obsidian)"]
    end

    subgraph L4["4. Truy vấn & Hỏi-Đáp (Query Engine)"]
        Q1["Query Router (SQL Lịch/Bảo hành/Task + FTS5/Vector + Tính 'đã bao lâu')"]
        Q2["Multimodal Visual Q&A (đính kèm ảnh gốc khi hỏi thời khóa biểu/hóa đơn)"]
        Q3["Khóa bảo mật động: chạm Private -> ép tổng hợp 100% Local"]
    end

    subgraph L5["5. Background Workers"]
        B1["Purge Worker (dọn tuần tự PENDING_PURGE mỗi 60s + lúc khởi động)"]
        B2["Daily Digest (Desktop đầy đủ / Telegram ẩn chi tiết Private)"]
        B3["Inbox Watcher (watchdog)"]
    end

    C1 & C2 & C3 --> I1 --> I2 --> I3 --> D1
    D1 --> D2 & D3
    D1 & D2 --> Q1 --> Q2 --> Q3
    D1 --> B1 & B2
```

## 2. Các nguyên tắc bảo mật & toàn vẹn dữ liệu

1. **Tách rạch ròi Private 🔒 vs Cloud & Telegram**:
   - `HybridAIRouter.can_use_cloud(sensitivity, force_local)` luôn trả về `False` khi `sensitivity == "private"`, `ai_mode == "local_only"`, hoặc `force_local == True`.
   - Trong `QueryEngine.ask()`, nếu **bất kỳ** trích dẫn hoặc thực thể cấu trúc nào khớp câu hỏi thuộc `private`, cờ `privacy_enforced_local` tự động bật `True` trước khi gọi tổng hợp.
   - Trên Telegram Bot (không có E2EE): tin nhắn nạp vào luôn đi qua làn `normal`, bản tin sáng & `/today` dùng `include_private=False` (chỉ báo số lượng mục Private sắp hạn), và có cảnh báo khi phát hiện từ khóa giấy tờ mật.

2. **Single Source of Truth (Hướng A — SQLite SSOT)**:
   - `brain.db` là nguồn chân lý duy nhất.
   - Mọi file Markdown trong `02_Vault/` được xuất ở chế độ chỉ đọc (`0o444`) kèm banner cảnh báo để tránh sửa trực tiếp trong Obsidian gây lệch dữ liệu. Có API `POST /api/vault/rebuild` tái tạo sạch toàn bộ Vault từ SQLite.

3. **Xóa vĩnh viễn chống dữ liệu ma (`pending_purge`)**:
   - Request `DELETE /api/documents/{id}/purge` thực thi trong 1 transaction SQLite: đặt `status = 'pending_purge'`, xóa ngay `documents_fts`, `chunks` và các bảng thực thể con (`date_events`, `asset_warranties`, `tasks_goals`, `preferences`).
   - Background Worker (`process_pending_purges`) dọn đĩa theo thứ tự: `01_Raw_Archive` (chỉ xóa nếu không còn mục active nào dùng chung) → `02_Vault`/`03_Trash` → chỉ khi file trên đĩa đã sạch hoàn toàn mới `DELETE FROM documents`.

4. **Âm lịch Việt Nam `UTC+7` & Tháng nhuận**:
   - Thực thi thuần Python tại `backend/app/lunar_vn.py` theo thuật toán Hồ Ngọc Đức với múi giờ `tz = 7.0`, lưu `calendar_type = 'lunar'`, ngày/tháng âm gốc và `is_leap_month`, không hardcode ngày Dương cố định.

5. **Lọc 2 tầng cho Quét & Phân loại lại dữ liệu cũ (`Two-stage Filtering`)**:
   - Tầng 1: Dùng `name + ai_description + examples` của miền mới chạy Hybrid Search (FTS5 + Vector cục bộ) trên toàn bộ kho để rút gọn Top 40 ứng viên.
   - Tầng 2: Chỉ thẩm định đúng tập ứng viên Tầng 1 (tách riêng làn Private Local vs Normal Hybrid) và hiển thị preview trước khi người dùng xác nhận di chuyển.
