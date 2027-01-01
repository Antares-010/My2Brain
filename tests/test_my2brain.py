from __future__ import annotations

import io
from datetime import date
from pathlib import Path

import docx
import openpyxl
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from backend.app.config import AppConfig
from backend.app.main import create_app
from backend.app.utils import compute_elapsed_duration, next_occurrence_for_event


@pytest.fixture()
def client(tmp_path: Path):
    cfg = AppConfig(data_dir=tmp_path / "My2Brain_TestData")
    app = create_app(app_cfg=cfg, enable_background=False)
    with TestClient(app) as c:
        yield c


def test_default_domains_and_custom_private_domain(client: TestClient):
    res = client.get("/api/domains")
    assert res.status_code == 200
    domains = res.json()
    assert len(domains) == 8
    fin = next(d for d in domains if d["slug"] == "07_finance_legal")
    assert fin["default_sensitivity"] == "private"

    # Tạo miền mới thẳng vào Private 🔒
    created = client.post(
        "/api/domains",
        json={
            "name": "Sức khỏe & Bệnh án",
            "ai_description": "Hồ sơ khám bệnh, đơn thuốc, kết quả xét nghiệm máu, chỉ số sức khỏe cá nhân.",
            "examples": ["Kết quả xét nghiệm máu tổng quát", "Đơn thuốc đau vai gáy"],
            "default_sensitivity": "private",
            "preferred_entities": ["notes", "date_events"],
        },
    )
    assert created.status_code == 201
    custom = created.json()
    assert custom["default_sensitivity"] == "private"

    # Nạp ghi chú khớp miền mới -> tự động xếp vào miền Private và khóa Private 🔒
    ing = client.post(
        "/api/ingest/text",
        json={
            "content": "Kết quả xét nghiệm máu tổng quát tại bệnh viện ngày 15/06/2026: chỉ số đường huyết bình thường, hẹn tái khám 15/06/2027.",
        },
    )
    assert ing.status_code == 201
    doc = ing.json()
    assert doc["primary_domain"] == custom["slug"]
    assert doc["sensitivity"] == "private"

    # Xóa miền tùy chỉnh phải chuyển an toàn tài liệu sang fallback mà không mất dữ liệu
    deleted = client.delete(f"/api/domains/{custom['slug']}?fallback_domain=07_finance_legal")
    assert deleted.status_code == 200
    doc_after = client.get(f"/api/documents/{doc['id']}").json()
    assert doc_after["primary_domain"] == "07_finance_legal"


def test_four_timestamps_and_elapsed_duration_accuracy(client: TestClient):
    # Unit test cho hàm tính khoảng thời gian chính xác
    elapsed = compute_elapsed_duration("2025-06-15", ref_date=date(2027, 1, 1))
    assert elapsed["years"] == 1
    assert elapsed["months"] == 6
    assert elapsed["days"] == 17
    assert "1 năm 6 tháng 17 ngày" in elapsed["human_vi"]

    # Test end-to-end khi lưu ghi chú thói quen có mốc thực tế khác ngày lưu
    res = client.post(
        "/api/ingest/text",
        json={
            "content": "Mình đã bỏ uống cà phê sữa đá từ ngày 15/06/2025 để ngủ ngon hơn.",
            "effective_date": "2025-06-15",
            "sensitivity": "normal",
        },
    )
    assert res.status_code == 201
    doc = res.json()
    assert doc["ingested_at"]
    assert doc["effective_date"] == "2025-06-15"
    assert doc["updated_at"]
    assert doc["elapsed_effective"]["total_days"] > 365

    # Hỏi "đã bao lâu rồi?"
    ask = client.post("/api/ask", json={"question": "Mình bỏ cà phê được bao lâu rồi?", "scope": "all"})
    assert ask.status_code == 200
    body = ask.json()
    assert "time:elapsed_calculator" in body["route_used"]
    assert len(body["citations"]) >= 1
    assert body["citations"][0]["effective_date"] == "2025-06-15"


def test_hybrid_smart_privacy_lock(client: TestClient):
    app = client.app
    # Giả lập đã nhập Gemini API key ở chế độ hybrid
    app.state.cfg.update_settings({"ai_mode": "hybrid", "gemini_api_key": "fake-key-for-privacy-test"})
    assert app.state.ai.can_use_cloud("normal") is True
    assert app.state.ai.can_use_cloud("private") is False

    # Lưu 1 mục Private 🔒
    res = client.post(
        "/api/ingest/text",
        json={
            "title": "Hợp đồng thuê nhà bí mật",
            "content": "Mã hợp đồng HD-9988, đặt cọc 30 triệu, hết hạn ngày 30/06/2028.",
            "primary_domain": "07_finance_legal",
            "sensitivity": "private",
        },
    )
    assert res.status_code == 201
    assert res.json()["sensitivity"] == "private"

    # Khi hỏi đụng tới tài liệu Private -> BẮT BUỘC ép local (privacy_enforced_local = True)
    ask = client.post("/api/ask", json={"question": "Mã hợp đồng thuê nhà HD-9988 là gì?", "scope": "all"})
    assert ask.status_code == 200
    ans = ask.json()
    assert ans["privacy_enforced_local"] is True
    assert not ans["ai_provider_used"].startswith("gemini:")


def test_multiformat_file_ingestion_and_full_crud_lifecycle(client: TestClient):
    # 1. File ảnh hóa đơn PNG
    img_buf = io.BytesIO()
    Image.new("RGB", (64, 64), color=(27, 94, 74)).save(img_buf, format="PNG")
    res_img = client.post(
        "/api/ingest/file",
        files={"file": ("hoa_don_sharp.png", img_buf.getvalue(), "image/png")},
        data={
            "note": "Mua máy lọc không khí Sharp ngày 01/01/2027 giá 3.5 triệu bảo hành 12 tháng serial SH-7788",
            "sensitivity": "normal",
        },
    )
    assert res_img.status_code == 201
    img_doc = res_img.json()
    assert img_doc["raw_file_path"]
    assert len(img_doc["asset_warranties"]) >= 1
    assert img_doc["asset_warranties"][0]["expiry_date"] == "2028-01-01"

    # Tải lại tệp gốc thành công
    raw_resp = client.get(f"/api/documents/{img_doc['id']}/raw")
    assert raw_resp.status_code == 200
    assert len(raw_resp.content) > 20

    # 2. File DOCX
    d_buf = io.BytesIO()
    word_doc = docx.Document()
    word_doc.add_paragraph("Kế hoạch công việc Q1 2027: Hoàn thành hệ thống My2Brain.")
    word_doc.save(d_buf)
    res_docx = client.post(
        "/api/ingest/file",
        files={"file": ("ke_hoach_2027.docx", d_buf.getvalue(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
    )
    assert res_docx.status_code == 201
    assert "My2Brain" in res_docx.json()["content"]

    # 3. File XLSX
    x_buf = io.BytesIO()
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Thiết bị", "Bảo hành"])
    ws.append(["ThinkBook 16", "24 tháng"])
    wb.save(x_buf)
    res_xlsx = client.post(
        "/api/ingest/file",
        files={"file": ("tai_san.xlsx", x_buf.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert res_xlsx.status_code == 201
    assert "ThinkBook 16" in res_xlsx.json()["content"]

    # 4. File ICS lịch
    ics_bytes = (
        "BEGIN:VCALENDAR\nBEGIN:VEVENT\nSUMMARY:Khám sức khỏe định kỳ\n"
        "DTSTART:20270215T080000Z\nEND:VEVENT\nEND:VCALENDAR\n"
    ).encode("utf-8")
    res_ics = client.post(
        "/api/ingest/file",
        files={"file": ("lich.ics", ics_bytes, "text/calendar")},
    )
    assert res_ics.status_code == 201
    assert any(e["title"] == "Khám sức khỏe định kỳ" for e in res_ics.json()["date_events"])

    # 5. Full CRUD: Update -> Soft Delete -> Restore -> Permanent Purge
    doc_id = img_doc["id"]
    upd = client.patch(
        f"/api/documents/{doc_id}",
        json={
            "title": "Máy lọc không khí Sharp (Đã gia hạn)",
            "sensitivity": "private",
            "change_note": "Chuyển sang Private theo yêu cầu",
        },
    )
    assert upd.status_code == 200
    assert upd.json()["title"] == "Máy lọc không khí Sharp (Đã gia hạn)"
    assert upd.json()["sensitivity"] == "private"
    assert len(upd.json()["history"]) >= 2

    # Soft delete -> vào thùng rác, ẩn khỏi danh sách đang hoạt động
    tr = client.delete(f"/api/documents/{doc_id}")
    assert tr.status_code == 200
    active_ids = [d["id"] for d in client.get("/api/documents").json()]
    assert doc_id not in active_ids
    trash_ids = [d["id"] for d in client.get("/api/documents?status=trash").json()]
    assert doc_id in trash_ids

    # Restore -> quay lại hoạt động
    rst = client.post(f"/api/documents/{doc_id}/restore")
    assert rst.status_code == 200
    assert rst.json()["doc"]["status"] == "active"

    # Permanent Purge -> xóa sạch cả DB lẫn file trên ổ đĩa
    md_path = client.app.state.vault.resolve_data_path(rst.json()["doc"]["markdown_path"])
    raw_path = client.app.state.vault.resolve_data_path(rst.json()["doc"]["raw_file_path"])
    assert md_path and md_path.exists()
    assert raw_path and raw_path.exists()

    prg = client.delete(f"/api/documents/{doc_id}/purge?delete_raw_file=true")
    assert prg.status_code == 200
    assert client.get(f"/api/documents/{doc_id}").status_code == 404
    assert not md_path.exists()
    assert not raw_path.exists()


def test_lunar_calendar_conversion():
    from backend.app.lunar_vn import lunar_to_solar_vn, solar_to_lunar_vn

    # Kiểm tra Tết Nguyên Đán chuẩn Việt Nam UTC+7: Mùng 1 Tết 2025 = 29/01/2025, 2027 = 06/02/2027
    assert lunar_to_solar_vn(1, 1, 2025) == date(2025, 1, 29)
    assert lunar_to_solar_vn(1, 1, 2027) == date(2027, 2, 6)
    assert solar_to_lunar_vn(6, 2, 2027) == (1, 1, 2027, False)

    # Kiểm tra tháng nhuận: Năm 2025 có tháng 6 nhuận (âm lịch)
    m6_regular = lunar_to_solar_vn(15, 6, 2025, is_leap_month=False)
    m6_leap = lunar_to_solar_vn(15, 6, 2025, is_leap_month=True)
    assert 29 <= (m6_leap - m6_regular).days <= 30

    # Kiểm tra sự kiện âm lịch lặp hàng năm
    nxt = next_occurrence_for_event("2027-08-15", calendar_type="lunar", recurrence="yearly", ref_date=date(2027, 1, 1))
    assert nxt is not None
    assert nxt.year == 2027
    assert nxt.month in (9, 10)


def test_five_security_and_architecture_hardening(client: TestClient):
    import os
    import stat
    from backend.app.scheduler import build_daily_digest_text

    # 1. Bảo mật bản tin Telegram: KHÔNG lộ tiêu đề sự kiện Private 🔒
    priv_doc = client.post(
        "/api/ingest/text",
        json={
            "title": "Hạn đóng thuế bí mật Private-XYZ",
            "content": "Đóng thuế nhà đất hạn ngày 05/01/2027.",
            "primary_domain": "07_finance_legal",
            "sensitivity": "private",
        },
    ).json()
    client.patch(
        f"/api/documents/{priv_doc['id']}",
        json={
            "date_events": [
                {
                    "title": "BÍ MẬT ĐÓNG THUẾ PRIVATE-XYZ",
                    "event_type": "expiry",
                    "calendar_type": "solar",
                    "event_date": "2027-01-05",
                    "is_leap_month": False,
                    "recurrence": "none",
                    "remind_before_days": [7, 1],
                    "notes": "",
                }
            ]
        },
    )
    desktop_digest = build_daily_digest_text(client.app.state.db, include_private=True)
    telegram_digest = build_daily_digest_text(client.app.state.db, include_private=False)
    assert "BÍ MẬT ĐÓNG THUẾ PRIVATE-XYZ" in desktop_digest
    assert "BÍ MẬT ĐÓNG THUẾ PRIVATE-XYZ" not in telegram_digest
    assert "Private sắp đến hạn" in telegram_digest

    # 2. Read-Only Obsidian Vault Mirror (Hướng A: file quyền 0444 + banner cảnh báo + Rebuild API)
    md_path = client.app.state.vault.resolve_data_path(priv_doc["markdown_path"])
    assert md_path and md_path.exists()
    mode = stat.S_IMODE(os.stat(md_path).st_mode)
    assert mode == 0o444
    assert "CHỈ ĐỌC (Read-Only Mirror)" in md_path.read_text(encoding="utf-8")
    rb = client.post("/api/vault/rebuild")
    assert rb.status_code == 200
    assert rb.json()["rebuilt_count"] >= 1

    # 3. Two-Stage Reclassify Filtering (Lọc 2 tầng)
    new_dom = client.post(
        "/api/domains",
        json={
            "name": "Chăm sóc Xe cộ",
            "ai_description": "Bảo dưỡng xe máy, thay nhớt, đăng kiểm, bảo hiểm xe.",
            "examples": ["Thay nhớt xe máy định kỳ", "Gia hạn bảo hiểm xe máy"],
            "default_sensitivity": "normal",
        },
    ).json()
    client.post(
        "/api/ingest/text",
        json={
            "title": "Thay nhớt xe máy Honda",
            "content": "Thay nhớt xe máy định kỳ ở tiệm đầu ngõ hết 150k.",
            "primary_domain": "05_knowledge",
            "sensitivity": "normal",
        },
    )
    preview = client.post(f"/api/domains/{new_dom['slug']}/reclassify-preview")
    assert preview.status_code == 200
    pdata = preview.json()
    assert pdata["stage1_candidates_scanned"] >= 1
    assert any("nhớt" in s["title"].lower() for s in pdata["suggestions"])

    # 4. Pending Purge Worker: đánh dấu pending_purge -> ẩn ngay khỏi Search/API -> Worker dọn sạch đĩa + DB
    db = client.app.state.db
    assert db.request_purge_document(priv_doc["id"], delete_raw_file=True) is True
    # Đã ẩn hoàn toàn ngay lập tức (không bao giờ trả về dữ liệu ma)
    assert client.get(f"/api/documents/{priv_doc['id']}").status_code == 404
    # Nhưng hàng đợi pending_purge vẫn tồn tại cho đến khi worker chạy xong
    still_queued = db.get_document(priv_doc["id"], include_pending_purge=True)
    assert still_queued is not None and still_queued["status"] == "pending_purge"
    # Chạy Purge Worker -> dọn sạch file đĩa và xóa dòng SQLite
    worker_res = client.post("/api/system/purge-now").json()
    assert worker_res["purged"] >= 1
    assert db.get_document(priv_doc["id"], include_pending_purge=True) is None
    assert not md_path.exists()


def test_timetable_weekday_query_and_reanalyze(client: TestClient):
    from PIL import ImageDraw

    # Tạo 1 ảnh thời khóa biểu rõ nét có bảng Thứ 2 / Thứ 3 / Thứ 4 để test RapidOCR cục bộ
    img = Image.new("RGB", (760, 220), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    draw.text((20, 20), "THOI KHOA BIEU HOC KY 2", fill=(0, 0, 0))
    draw.text((20, 70), "Thu 2: Toan Cao Cap 7h30 - Phong A101", fill=(0, 0, 0))
    draw.text((20, 115), "Thu 3: Tri Tue Nhan Tao 8h00 - Phong B204", fill=(0, 0, 0))
    draw.text((20, 160), "Thu 4: Co So Du Lieu 13h30 - Phong C302", fill=(0, 0, 0))
    buf = io.BytesIO()
    img.save(buf, format="PNG")

    res = client.post(
        "/api/ingest/file",
        files={"file": ("tkb_hk2.png", buf.getvalue(), "image/png")},
        data={
            "title": "Thời khóa biểu học kỳ 2",
            "note": "Lịch học tuần từ thứ 2 đến thứ 6",
            "primary_domain": "05_knowledge",
            "sensitivity": "normal",
        },
    )
    assert res.status_code == 201
    doc = res.json()
    assert doc["title"] == "Thời khóa biểu học kỳ 2"
    assert "[Nội dung OCR từ ảnh]" in doc["content"]

    # Hỏi "Thứ 3 tuần sau tôi học gì?" -> phải giải đúng ngày thứ 3 tuần sau & trả ra môn học thứ 3!
    ask = client.post("/api/ask", json={"question": "Thứ 3 tuần sau tôi học gì?", "scope": "all"})
    assert ask.status_code == 200
    body = ask.json()
    assert body["structured_results"]["resolved_day"]["weekday_short"] == "T3"
    assert "Tri Tue Nhan Tao" in body["answer"] or "B204" in body["answer"]

    # Test nút Quét đọc lại tệp (/reanalyze)
    re_res = client.post(f"/api/documents/{doc['id']}/reanalyze")
    assert re_res.status_code == 200
    assert "[Nội dung OCR từ ảnh]" in re_res.json()["content"]

