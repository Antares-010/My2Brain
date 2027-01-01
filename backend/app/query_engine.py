from __future__ import annotations

import re
from typing import Any

from .ai_router import HybridAIRouter
from .config import AppConfig
from .database import BrainDatabase
from .ingestion import _run_local_ocr_layout
from .models import AskCitation, AskResponse
from .utils import (
    resolve_relative_weekday_query,
    strip_vietnamese_accents,
    today_local,
)
from .vault import VaultManager


class QueryEngine:
    """
    Agentic Query Router:
    - Nhận diện ý định: Thời khóa biểu/Lịch học theo thứ, Hết hạn/Bảo hành, Ngày tháng Dương/Âm, Kế hoạch năm, Sở thích, "Đã bao lâu rồi?", Tìm kiếm tổng hợp.
    - Hỗ trợ Multimodal Visual Q&A: tự động đính kèm ảnh gốc (VD: ảnh thời khóa biểu, hóa đơn) khi tổng hợp câu trả lời với Gemini/Ollama Vision, đồng thời tự chạy RapidOCR cục bộ nếu ảnh cũ chưa được đọc chữ.
    - BẢO MẬT TUYỆT ĐỐI: Nếu phạm vi hỏi là Private HOẶC bất kỳ kết quả tìm thấy nào thuộc vùng Private 🔒,
      hệ thống TỰ ĐỘNG KHÓA tổng hợp ở chế độ 100% Local (không gửi dữ liệu Private lên Cloud API).
    """

    def __init__(
        self,
        cfg: AppConfig,
        db: BrainDatabase,
        ai: HybridAIRouter,
        vault: VaultManager,
    ) -> None:
        self.cfg = cfg
        self.db = db
        self.ai = ai
        self.vault = vault

    def ask(
        self,
        *,
        question: str,
        scope: str = "all",
        domain: str | None = None,
        force_local: bool = False,
    ) -> AskResponse:
        norm_q = strip_vietnamese_accents(question.lower())
        today = today_local(self.cfg.settings.timezone)

        weekday_info = resolve_relative_weekday_query(question, ref_date=today)
        wants_schedule = bool(weekday_info) or any(
            k in norm_q for k in ["thoi khoa bieu", "tkb", "lich hoc", "hoc gi", "tiet ", "mon hoc", "lich lam"]
        )
        wants_duration = any(
            k in norm_q for k in ["bao lau", "tu bao gio", "tu khi nao", "may thang", "may nam", "may ngay", "luu luc nao", "tao luc nao"]
        )
        wants_expiry = any(k in norm_q for k in ["het han", "bao hanh", "sap het", "tai san", "hoa don", "serial"])
        wants_dates = any(k in norm_q for k in ["ngay nao", "sinh nhat", "ngay gio", "am lich", "ky niem", "sap toi", "thang toi", "tuan nay", "hom nay"])
        wants_tasks = any(k in norm_q for k in ["cong viec", "ke hoach", "muc tieu", "chua xong", "tien do", "quy ", "trong nam"])
        wants_prefs = any(k in norm_q for k in ["so thich", "thich ", "ghet ", "size ", "thoi quen"])

        routes: list[str] = []
        structured: dict[str, Any] = {}
        dash = self.db.get_dashboard_data(scope=scope, days_ahead=90)

        if weekday_info:
            routes.append(f"calendar:{weekday_info['weekday_short']}({weekday_info['target_date']})")
            structured["resolved_day"] = weekday_info
        if wants_expiry:
            routes.append("sql:warranties")
            structured["warranties"] = dash["warranties"]
        if wants_dates:
            routes.append("sql:upcoming_events")
            structured["upcoming_events"] = dash["upcoming_events"]
        if wants_tasks:
            routes.append("sql:tasks_goals")
            structured["tasks"] = dash["tasks"]
            structured["yearly_progress"] = dash["yearly_progress"]
        if wants_prefs:
            routes.append("sql:preferences")
            structured["preferences"] = dash["preferences"]
        if wants_duration:
            routes.append("time:elapsed_calculator")

        # Mở rộng truy vấn tìm kiếm cho câu hỏi thời khóa biểu / lịch học để luôn tìm trúng ảnh/ghi chú TKB
        expanded_query = question
        if wants_schedule:
            extra_terms = ["thoi khoa bieu", "tkb", "lich hoc"]
            if weekday_info:
                extra_terms.extend([weekday_info["weekday_name"], weekday_info["weekday_short"]])
            expanded_query = f"{question} {' '.join(extra_terms)}"

        hits = self.db.hybrid_search(expanded_query, scope=scope, domain=domain, limit=8)
        routes.append("hybrid:fts5+vector")

        if not hits and any(k in norm_q for k in ["tong hop", "liet ke", "tat ca", "co gi", "tom tat"]):
            hits = self.db.list_documents(
                domain=domain,
                sensitivity=scope if scope in ("normal", "private") else None,
                limit=10,
            )

        # Kiểm tra khóa riêng tư: nếu CÓ BẤT KỲ bản ghi Private nào trong ngữ cảnh -> ép 100% Local!
        has_private_hit = (
            scope == "private"
            or any(d["sensitivity"] == "private" for d in hits)
            or any(w.get("sensitivity") == "private" for w in structured.get("warranties", []))
            or any(e.get("sensitivity") == "private" for e in structured.get("upcoming_events", []))
            or any(t.get("sensitivity") == "private" for t in structured.get("tasks", []))
            or any(p.get("sensitivity") == "private" for p in structured.get("preferences", []))
        )
        privacy_enforced_local = bool(force_local or has_private_hit or self.cfg.settings.ai_mode == "local_only")

        # Với các mục ảnh tìm thấy: tự động đọc OCR cục bộ nếu ảnh cũ chưa từng được trích xuất chữ,
        # và chuẩn bị ảnh gốc cho Multimodal Visual Q&A!
        attached_images: list[tuple[bytes, str]] = []
        for idx, d in enumerate(hits[:4]):
            mime = d.get("mime_type") or ""
            raw_rel = d.get("raw_file_path")
            if raw_rel and mime.startswith("image/"):
                full_path = self.vault.resolve_data_path(raw_rel)
                if full_path and full_path.exists():
                    img_bytes = full_path.read_bytes()
                    if len(attached_images) < 2:
                        attached_images.append((img_bytes, mime))
                    content_now = d.get("content") or ""
                    if "[Nội dung OCR từ ảnh]" not in content_now and "[Nội dung đọc từ ảnh]" not in content_now:
                        ocr_txt = _run_local_ocr_layout(img_bytes, ext=full_path.suffix or ".png")
                        if ocr_txt:
                            new_content = f"{content_now}\n\n[Nội dung OCR từ ảnh]\n{ocr_txt}".strip()
                            updated = self.db.update_document(
                                d["id"],
                                {
                                    "content": new_content,
                                    "change_note": "Tự động đọc OCR cục bộ khi tra cứu",
                                },
                            )
                            if updated:
                                hits[idx] = updated

        citations = [
            AskCitation(
                doc_id=d["id"],
                title=d["title"],
                primary_domain=d["primary_domain"],
                sensitivity=d["sensitivity"],
                ingested_at=d["ingested_at"],
                effective_date=d.get("effective_date"),
                elapsed_human=d["elapsed_effective"]["human_vi"],
                snippet=(d.get("snippet") or d.get("summary") or d.get("content", ""))[:240],
                raw_file_name=d.get("original_filename"),
            )
            for d in hits
        ]

        context_block = self._build_context_block(hits, structured)
        if not hits and not any(v for k, v in structured.items() if k != "resolved_day"):
            return AskResponse(
                answer="Chưa tìm thấy thông tin phù hợp trong My2Brain. Bạn có thể kéo thả file hoặc thêm ghi chú mới ở mục **Nạp & Duyệt** hoặc nhắn trực tiếp vào Telegram Bot.",
                route_used=" + ".join(routes),
                ai_provider_used="local-structured",
                privacy_enforced_local=privacy_enforced_local,
                citations=[],
                structured_results={},
            )

        answer, provider_used = self.ai.synthesize_answer(
            question=question,
            context_block=context_block,
            privacy_enforced_local=privacy_enforced_local,
            images=attached_images if attached_images else None,
        )

        if not answer:
            answer = self._build_local_deterministic_answer(
                question=question,
                hits=hits,
                structured=structured,
                wants_duration=wants_duration,
                wants_schedule=wants_schedule,
                weekday_info=weekday_info,
            )
            provider_used = "local-structured"

        return AskResponse(
            answer=answer,
            route_used=" + ".join(routes),
            ai_provider_used=provider_used,
            privacy_enforced_local=privacy_enforced_local,
            citations=citations,
            structured_results=structured,
        )

    def _build_context_block(self, hits: list[dict[str, Any]], structured: dict[str, Any]) -> str:
        sections: list[str] = []
        if structured.get("resolved_day"):
            rd = structured["resolved_day"]
            sections.append(
                f"### NGÀY MỤC TIÊU ĐÃ TÍNH CHÍNH XÁC:\n- Người dùng đang hỏi về: **{rd['human']}** (Thứ: {rd['weekday_name']} / {rd['weekday_short']}, ngày `{rd['target_date']}`)"
            )

        if structured.get("warranties"):
            lines = ["### TÀI SẢN & BẢO HÀNH (SQL chính xác):"]
            for w in structured["warranties"][:15]:
                days_txt = (
                    f"còn {w['days_left']} ngày"
                    if (w["days_left"] is not None and w["days_left"] >= 0)
                    else (f"đã hết hạn {-w['days_left']} ngày" if w["days_left"] is not None else "chưa rõ hạn")
                )
                lines.append(
                    f"- {w['item_name']} | Mua: {w['purchase_date'] or '—'} ({w['owned_duration'] or '—'}) | Hết hạn BH: {w['expiry_date'] or '—'} ({days_txt}) | Serial: {w['serial_no'] or '—'} | Nơi mua: {w['vendor'] or '—'}"
                )
            sections.append("\n".join(lines))

        if structured.get("upcoming_events"):
            lines = ["### SỰ KIỆN & NGÀY CẦN NHỚ SẮP TỚI (Dương & Âm lịch):"]
            for ev in structured["upcoming_events"][:15]:
                cal = "Âm lịch" if ev["calendar_type"] == "lunar" else "Dương lịch"
                lines.append(
                    f"- {ev['title']} ({cal}: {ev['original_date']}) -> Ngày dương sắp tới: {ev['next_solar_date']} (còn {ev['days_left']} ngày)"
                )
            sections.append("\n".join(lines))

        if structured.get("tasks"):
            prog = structured.get("yearly_progress", {})
            lines = [
                f"### CÔNG VIỆC & KẾ HOẠCH NĂM {prog.get('year', '')} (Hoàn thành {prog.get('done', 0)}/{prog.get('total', 0)} - {prog.get('percent', 0)}%):"
            ]
            for t in structured["tasks"][:20]:
                lines.append(
                    f"- [{t['status']}] {t['title']} | Năm {t['target_year'] or '—'} {t['quarter'] or ''} | Hạn: {t['due_date'] or '—'} | Ưu tiên: {t['priority']}"
                )
            sections.append("\n".join(lines))

        if structured.get("preferences"):
            lines = ["### SỞ THÍCH & THÓI QUEN:"]
            for p in structured["preferences"][:15]:
                lines.append(
                    f"- ({p['person_name']} - {p['sentiment']}) {p['detail']} | Mốc: {p['effective_date'] or '—'} ({p['elapsed'] or '—'})"
                )
            sections.append("\n".join(lines))

        if hits:
            lines = ["### TÀI LIỆU / GHI CHÚ LIÊN QUAN:"]
            for d in hits:
                lock = " [PRIVATE 🔒]" if d["sensitivity"] == "private" else ""
                lines.append(
                    f"- [{d['title']} | Lưu: {d['ingested_at'][:10]} | Mốc: {d['effective_date'] or d['ingested_at'][:10]} | {d['elapsed_effective']['human_vi']}]{lock}\n"
                    f"  Miền: {d['primary_domain']} | Thẻ: {', '.join(d['tags'])}\n"
                    f"  Tóm tắt: {d['summary']}\n"
                    f"  Nội dung chi tiết:\n{d['content'][:2500]}"
                )
            sections.append("\n".join(lines))

        return "\n\n".join(sections)

    def _extract_schedule_for_weekday(self, content: str, weekday_info: dict[str, Any]) -> list[str]:
        """Trích xuất dòng/cột tương ứng với thứ đang hỏi từ bảng OCR hoặc ghi chú thời khóa biểu."""
        wd_idx = weekday_info["weekday_index"]
        aliases_map = {
            0: ["thu 2", "thu hai", "t2", "monday", "mon"],
            1: ["thu 3", "thu ba", "t3", "tuesday", "tue"],
            2: ["thu 4", "thu tu", "t4", "wednesday", "wed"],
            3: ["thu 5", "thu nam", "t5", "thursday", "thu"],
            4: ["thu 6", "thu sau", "t6", "friday", "fri"],
            5: ["thu 7", "thu bay", "t7", "saturday", "sat"],
            6: ["chu nhat", "cn", "sunday", "sun"],
        }
        target_aliases = aliases_map.get(wd_idx, [])
        all_other_aliases = [
            a for k, vals in aliases_map.items() if k != wd_idx for a in vals
        ]

        lines = [ln.strip() for ln in content.splitlines() if ln.strip()]
        matched_lines: list[str] = []

        # Trường hợp 1: Bảng có hàng tiêu đề chứa nhiều thứ (VD: Tiết | Thứ 2 | Thứ 3 | Thứ 4...)
        header_idx: int | None = None
        target_col: int | None = None
        for idx, ln in enumerate(lines):
            if "|" not in ln:
                continue
            cells = [c.strip() for c in ln.split("|")]
            norm_cells = [strip_vietnamese_accents(c.lower()) for c in cells]
            day_cols = [
                ci for ci, nc in enumerate(norm_cells)
                if any(re.search(rf"\b{re.escape(a)}\b", nc) for vals in aliases_map.values() for a in vals)
            ]
            if len(day_cols) >= 2:
                for ci, nc in enumerate(norm_cells):
                    if any(re.search(rf"\b{re.escape(a)}\b", nc) for a in target_aliases):
                        header_idx = idx
                        target_col = ci
                        break
                if header_idx is not None:
                    break

        if header_idx is not None and target_col is not None:
            for row_ln in lines[header_idx + 1 :]:
                if "|" not in row_ln:
                    continue
                cells = [c.strip() for c in row_ln.split("|")]
                if target_col < len(cells):
                    row_label = cells[0] if target_col > 0 else ""
                    val = cells[target_col]
                    if val and val not in ("-", "—", "---"):
                        matched_lines.append(f"{row_label}: {val}" if row_label else val)
            if matched_lines:
                return matched_lines

        # Trường hợp 2: Ghi chú / OCR theo từng dòng hoặc từng mục bắt đầu bằng "Thứ 3: ..."
        capturing = False
        for ln in lines:
            norm_ln = strip_vietnamese_accents(ln.lower())
            hits_target = any(re.search(rf"\b{re.escape(a)}\b", norm_ln) for a in target_aliases)
            hits_other = any(re.search(rf"\b{re.escape(a)}\b", norm_ln) for a in all_other_aliases)
            if hits_target:
                matched_lines.append(ln)
                capturing = True
            elif capturing:
                if hits_other or ln.startswith("["):
                    capturing = False
                else:
                    matched_lines.append(ln)

        return matched_lines

    def _build_local_deterministic_answer(
        self,
        *,
        question: str,
        hits: list[dict[str, Any]],
        structured: dict[str, Any],
        wants_duration: bool,
        wants_schedule: bool,
        weekday_info: dict[str, Any] | None,
    ) -> str:
        """Trả lời rõ ràng, có cấu trúc và trích dẫn ngay cả khi không kết nối Gemini hay Ollama."""
        parts: list[str] = []

        if wants_schedule and weekday_info:
            parts.append(
                f"📅 **Mốc lịch đang hỏi:** {weekday_info['human']} (`{weekday_info['target_date']}`)"
            )
            found_schedule_entries: list[str] = []
            ocr_content_preview: list[str] = []
            has_unreadable_image = False

            for d in hits[:4]:
                content = d.get("content") or ""
                extracted = self._extract_schedule_for_weekday(content, weekday_info)
                if extracted:
                    found_schedule_entries.append(f"**Từ [{d['title']}]:**")
                    for item in extracted[:10]:
                        found_schedule_entries.append(f"- {item}")
                elif "[Nội dung OCR từ ảnh]" in content or "[Nội dung đọc từ ảnh]" in content:
                    marker = "[Nội dung đọc từ ảnh]" if "[Nội dung đọc từ ảnh]" in content else "[Nội dung OCR từ ảnh]"
                    body_txt = content.split(marker, 1)[1].strip()
                    if body_txt:
                        ocr_content_preview.append(f"**Nội dung đọc được từ [{d['title']}]:**\n{body_txt[:900]}")
                elif (d.get("mime_type") or "").startswith("image/"):
                    has_unreadable_image = True

            if found_schedule_entries:
                parts.append(f"**Lịch / Môn học cho {weekday_info['weekday_name']}:**")
                parts.extend(found_schedule_entries)
            elif ocr_content_preview:
                parts.append(
                    f"Mình đọc được nội dung bảng lịch dưới đây nhưng chưa tách riêng được cột **{weekday_info['weekday_name']}** (vì chưa bật Gemini/Ollama Vision để suy luận ảnh dạng bảng):"
                )
                parts.extend(ocr_content_preview)
            elif has_unreadable_image:
                parts.append(
                    f"⚠️ Mình đã tìm thấy tệp ảnh thời khóa biểu của bạn nhưng hiện **chưa đọc được chữ trong ảnh** (hoặc ảnh chữ nhỏ/mờ). "
                    f"Bạn hãy nhập **Gemini API Key** (cho vùng Normal) hoặc bật **Ollama Vision** (cho vùng Private) trong mục **Cài đặt**, rồi bấm nút **Đọc lại ảnh** — trợ lý sẽ nhìn thẳng vào ảnh thời khóa biểu và trả lời chính xác từng môn học!"
                )

        if structured.get("warranties"):
            parts.append("**Tài sản & Bảo hành tìm thấy:**")
            for w in structured["warranties"][:8]:
                dleft = w["days_left"]
                status_str = (
                    f"còn **{dleft} ngày**"
                    if (dleft is not None and dleft >= 0)
                    else (f"đã hết hạn **{-dleft} ngày**" if dleft is not None else "chưa có ngày hết hạn")
                )
                parts.append(
                    f"- **{w['item_name']}**: Mua `{w['purchase_date'] or '—'}` ({w['owned_duration'] or '—'}), hết bảo hành `{w['expiry_date'] or '—'}` ({status_str})."
                )

        if structured.get("upcoming_events"):
            parts.append("**Ngày cần nhớ & Sắp hết hạn:**")
            for ev in structured["upcoming_events"][:8]:
                cal = "Âm lịch" if ev["calendar_type"] == "lunar" else "Dương lịch"
                parts.append(
                    f"- **{ev['title']}** ({cal} `{ev['original_date']}`) → Dương lịch `{ev['next_solar_date']}` (**còn {ev['days_left']} ngày**)."
                )

        if structured.get("tasks"):
            prog = structured.get("yearly_progress", {})
            parts.append(
                f"**Công việc & Kế hoạch năm {prog.get('year', '')}** (Hoàn thành {prog.get('done', 0)}/{prog.get('total', 0)} — {prog.get('percent', 0)}%):"
            )
            for t in structured["tasks"][:10]:
                parts.append(f"- `[{t['status']}]` **{t['title']}** (Hạn: `{t['due_date'] or '—'}` {t['quarter'] or ''})")

        if structured.get("preferences"):
            parts.append("**Sở thích & Ghi nhận:**")
            for p in structured["preferences"][:8]:
                parts.append(f"- **{p['person_name']}** ({p['sentiment']}): {p['detail']} — _{p['elapsed'] or ''}_")

        if hits and (not wants_schedule or wants_duration):
            header = "**Thời gian & Nguồn lưu trữ liên quan:**" if wants_duration else "**Thông tin tìm thấy trong My2Brain:**"
            parts.append(header)
            for d in hits[:6]:
                lock = " 🔒" if d["sensitivity"] == "private" else ""
                parts.append(
                    f"- **{d['title']}**{lock} (`{d['primary_domain']}`)\n"
                    f"  - Lưu lúc: `{d['ingested_at'][:16].replace('T', ' ')}` ({d['elapsed_ingested']['human_vi']})\n"
                    f"  - Mốc bắt đầu: `{d['effective_date'] or d['ingested_at'][:10]}` — **{d['elapsed_effective']['human_vi']}**\n"
                    f"  - Nội dung: {d['summary'] or d['content'][:220]}"
                )

        return "\n".join(parts)
