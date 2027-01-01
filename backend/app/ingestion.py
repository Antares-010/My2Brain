from __future__ import annotations

import csv
import io
import json
import mimetypes
import re
import shutil
import subprocess
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any

from PIL import ExifTags, Image
from pypdf import PdfReader
import docx
import openpyxl

from .ai_router import HybridAIRouter
from .config import AppConfig
from .database import BrainDatabase
from .utils import now_iso, sha256_bytes
from .vault import VaultManager


_RAPID_OCR_INSTANCE: Any = None
_RAPID_OCR_TRIED: bool = False


def _get_rapid_ocr() -> Any:
    global _RAPID_OCR_INSTANCE, _RAPID_OCR_TRIED
    if _RAPID_OCR_TRIED:
        return _RAPID_OCR_INSTANCE
    _RAPID_OCR_TRIED = True
    try:
        from rapidocr_onnxruntime import RapidOCR  # type: ignore

        _RAPID_OCR_INSTANCE = RapidOCR()
    except Exception:
        _RAPID_OCR_INSTANCE = None
    return _RAPID_OCR_INSTANCE


def _run_local_ocr_layout(data: bytes, ext: str = ".png") -> str:
    """Chạy OCR cục bộ 100% offline (ưu tiên RapidOCR giữ bố cục hàng/cột bảng biểu, fallback tesseract)."""
    ocr = _get_rapid_ocr()
    if ocr is not None:
        try:
            result, _ = ocr(data)
            if result:
                # Nhóm các ô văn bản theo tọa độ Y để giữ cấu trúc hàng/cột của Thời khóa biểu & Hóa đơn
                items: list[tuple[float, float, float, str]] = []
                for box, txt, score in result:
                    if not txt or not str(txt).strip():
                        continue
                    xs = [p[0] for p in box]
                    ys = [p[1] for p in box]
                    y_mid = (min(ys) + max(ys)) / 2.0
                    h = max(ys) - min(ys)
                    x_left = min(xs)
                    items.append((y_mid, x_left, max(h, 12.0), str(txt).strip()))

                items.sort(key=lambda it: (it[0], it[1]))
                rows: list[list[tuple[float, str]]] = []
                row_ys: list[float] = []
                row_hs: list[float] = []

                for y_mid, x_left, h, txt in items:
                    placed = False
                    for idx, ry in enumerate(row_ys):
                        tol = max(row_hs[idx], h) * 0.65
                        if abs(y_mid - ry) <= tol:
                            rows[idx].append((x_left, txt))
                            row_ys[idx] = (ry + y_mid) / 2.0
                            placed = True
                            break
                    if not placed:
                        rows.append([(x_left, txt)])
                        row_ys.append(y_mid)
                        row_hs.append(h)

                lines: list[str] = []
                for r in rows:
                    r.sort(key=lambda cell: cell[0])
                    lines.append(" | ".join(cell[1] for cell in r))
                if lines:
                    return "\n".join(lines)
        except Exception:
            pass

    if shutil.which("tesseract"):
        try:
            with tempfile.NamedTemporaryFile(suffix=ext or ".png") as tmp:
                tmp.write(data)
                tmp.flush()
                out = subprocess.run(
                    ["tesseract", tmp.name, "stdout", "-l", "vie+eng"],
                    capture_output=True,
                    text=True,
                    timeout=15,
                )
                if out.returncode == 0 and out.stdout.strip():
                    return out.stdout.strip()
        except Exception:
            pass
    return ""


class IngestionService:
    """Pipeline nạp & phân loại đa định dạng file (TXT/MD/PDF/DOCX/XLSX/CSV/JSON/ICS/HTML/Ảnh/Audio/Mọi file)."""

    def __init__(
        self,
        cfg: AppConfig,
        db: BrainDatabase,
        vault: VaultManager,
        ai: HybridAIRouter,
    ) -> None:
        self.cfg = cfg
        self.db = db
        self.vault = vault
        self.ai = ai

    def ingest_text(
        self,
        *,
        content: str,
        title: str | None = None,
        primary_domain: str | None = None,
        sensitivity: str | None = None,
        tags: list[str] | None = None,
        effective_date: str | None = None,
        source_channel: str = "web",
        force_local: bool = False,
    ) -> dict[str, Any]:
        domains = self.db.list_domains()
        # Xác định vùng bảo mật trước khi gọi AI để đảm bảo Private KHÔNG BAO GIỜ chạm Cloud
        eff_sensitivity = self._resolve_pre_sensitivity(sensitivity, primary_domain, domains)

        ai_res = self.ai.classify_and_extract(
            text=content,
            filename=title,
            domains=domains,
            sensitivity=eff_sensitivity,
            preferred_domain=primary_domain,
            force_local=force_local,
        )

        chosen_domain = primary_domain or ai_res["primary_domain"]
        domain_obj = self.db.get_domain(chosen_domain)
        final_sensitivity = sensitivity or (domain_obj["default_sensitivity"] if domain_obj else eff_sensitivity)

        confidence = float(ai_res.get("confidence", 0.85))
        status = (
            "active"
            if (primary_domain is not None or confidence >= self.cfg.settings.auto_approve_confidence)
            else "review"
        )

        merged_tags = list({*(tags or []), *(ai_res.get("tags") or [])})
        doc = self.db.create_document(
            title=(title or ai_res.get("title") or "Ghi chú mới"),
            summary=ai_res.get("summary") or content[:220],
            content=content,
            primary_domain=chosen_domain,
            secondary_domains=ai_res.get("secondary_domains") or [],
            tags=merged_tags,
            sensitivity=final_sensitivity,
            status=status,
            confidence=confidence,
            source_channel=source_channel,
            mime_type="text/plain",
            sha256_hex=sha256_bytes(content.encode("utf-8")),
            effective_date=effective_date or ai_res.get("effective_date"),
            entities={
                "date_events": ai_res.get("date_events") or [],
                "asset_warranties": ai_res.get("asset_warranties") or [],
                "tasks_goals": ai_res.get("tasks_goals") or [],
                "preferences": ai_res.get("preferences") or [],
            },
        )
        doc["ai_provider_used"] = ai_res.get("provider_used", "local-heuristic")
        return doc

    def ingest_file(
        self,
        *,
        data: bytes,
        filename: str,
        mime_type: str | None = None,
        title: str | None = None,
        note: str = "",
        primary_domain: str | None = None,
        sensitivity: str | None = None,
        tags: list[str] | None = None,
        effective_date: str | None = None,
        source_channel: str = "web",
        force_local: bool = False,
        file_mtime_iso: str | None = None,
    ) -> dict[str, Any]:
        digest = sha256_bytes(data)
        existing = self.db.find_by_sha256(digest)
        if existing:
            existing["duplicate_detected"] = True
            return existing

        guessed_mime = mime_type or mimetypes.guess_type(filename)[0] or "application/octet-stream"
        ingested_at = now_iso(self.cfg.settings.timezone)
        raw_rel_path = self.vault.save_raw_file(data, filename, digest, ingested_at)

        domains = self.db.list_domains()
        eff_sensitivity = self._resolve_pre_sensitivity(sensitivity, primary_domain, domains)

        extracted_text, source_created_at, image_bytes, image_mime, direct_entities = self._extract_from_bytes(
            data=data,
            filename=filename,
            mime_type=guessed_mime,
            file_mtime_iso=file_mtime_iso,
        )

        combined_text = "\n\n".join(part for part in [note.strip(), extracted_text.strip()] if part)
        if not combined_text:
            combined_text = f"Tệp đính kèm: {filename} ({guessed_mime}, {len(data):,} bytes)"

        ai_res = self.ai.classify_and_extract(
            text=combined_text,
            filename=title or filename,
            domains=domains,
            sensitivity=eff_sensitivity,
            preferred_domain=primary_domain,
            image_bytes=image_bytes,
            image_mime=image_mime,
            force_local=force_local,
        )

        # Nếu VLM đọc được chữ từ ảnh, bổ sung vào nội dung để tìm kiếm FTS5/Vector sau này!
        vlm_text = (ai_res.get("extracted_text") or "").strip()
        final_content = combined_text
        if vlm_text and vlm_text not in final_content:
            final_content = f"{final_content}\n\n[Nội dung đọc từ ảnh]\n{vlm_text}".strip()

        chosen_domain = primary_domain or ai_res["primary_domain"]
        domain_obj = self.db.get_domain(chosen_domain)
        final_sensitivity = sensitivity or (domain_obj["default_sensitivity"] if domain_obj else eff_sensitivity)

        confidence = float(ai_res.get("confidence", 0.80))
        status = (
            "active"
            if (primary_domain is not None or confidence >= self.cfg.settings.auto_approve_confidence)
            else "review"
        )

        merged_tags = list({*(tags or []), *(ai_res.get("tags") or [])})
        merged_entities = {
            "date_events": [*(direct_entities.get("date_events") or []), *(ai_res.get("date_events") or [])],
            "asset_warranties": [*(direct_entities.get("asset_warranties") or []), *(ai_res.get("asset_warranties") or [])],
            "tasks_goals": [*(direct_entities.get("tasks_goals") or []), *(ai_res.get("tasks_goals") or [])],
            "preferences": [*(direct_entities.get("preferences") or []), *(ai_res.get("preferences") or [])],
        }

        doc = self.db.create_document(
            title=(title.strip() if title and title.strip() else None) or ai_res.get("title") or Path(filename).stem or filename,
            summary=ai_res.get("summary") or final_content[:220],
            content=final_content,
            primary_domain=chosen_domain,
            secondary_domains=ai_res.get("secondary_domains") or [],
            tags=merged_tags,
            sensitivity=final_sensitivity,
            status=status,
            confidence=confidence,
            source_channel=source_channel,
            mime_type=guessed_mime,
            original_filename=filename,
            raw_file_path=raw_rel_path,
            sha256_hex=digest,
            ingested_at=ingested_at,
            source_created_at=source_created_at,
            effective_date=effective_date or ai_res.get("effective_date") or (source_created_at[:10] if source_created_at else None),
            entities=merged_entities,
        )
        doc["ai_provider_used"] = ai_res.get("provider_used", "local-heuristic")
        doc["duplicate_detected"] = False
        return doc

    def reanalyze_document(self, doc_id: str) -> dict[str, Any] | None:
        """Quét OCR + phân tích lại bằng AI cho tài liệu/ảnh đã lưu trước đó (VD: sau khi cài OCR hoặc bật Gemini/Ollama)."""
        doc = self.db.get_document(doc_id)
        if not doc:
            return None
        image_bytes: bytes | None = None
        image_mime: str | None = None
        ocr_text = ""

        if doc.get("raw_file_path"):
            full = self.vault.resolve_data_path(doc["raw_file_path"])
            if full and full.exists():
                data = full.read_bytes()
                extracted, _, img_b, img_m, _ = self._extract_from_bytes(
                    data=data,
                    filename=doc.get("original_filename") or full.name,
                    mime_type=doc.get("mime_type") or "application/octet-stream",
                )
                ocr_text = extracted
                image_bytes = img_b
                image_mime = img_m

        base_text = doc.get("content") or ""
        if ocr_text and ocr_text not in base_text:
            base_text = f"{base_text}\n\n{ocr_text}".strip()

        domains = self.db.list_domains()
        ai_res = self.ai.classify_and_extract(
            text=base_text,
            filename=doc.get("title") or doc.get("original_filename"),
            domains=domains,
            sensitivity=doc["sensitivity"],
            preferred_domain=doc["primary_domain"],
            image_bytes=image_bytes,
            image_mime=image_mime,
        )
        vlm_text = (ai_res.get("extracted_text") or "").strip()
        final_content = base_text
        if vlm_text and vlm_text not in final_content:
            final_content = f"{final_content}\n\n[Nội dung đọc từ ảnh]\n{vlm_text}".strip()

        updated = self.db.update_document(
            doc_id,
            {
                "content": final_content,
                "summary": ai_res.get("summary") or doc["summary"],
                "change_note": f"Quét OCR / phân tích lại bằng {ai_res.get('provider_used', 'local')}",
            },
        )
        return updated

    def preview_reclassify_for_domain(
        self,
        target_domain_slug: str,
        max_candidates: int = 40,
    ) -> dict[str, Any]:
        """
        Kỹ thuật Lọc 2 tầng (Two-stage Filtering) cho kho dữ liệu lớn (2.000+ mục):
        - Tầng 1 (Siêu tốc trên toàn bộ DB): Dùng mô tả + ví dụ của miền mới chạy Hybrid Search (FTS5 + Vector cục bộ)
          để rút gọn toàn kho xuống Top 30–40 ứng viên có khả năng liên quan nhất.
        - Tầng 2 (Thẩm định chính xác): Chỉ đẩy đúng đám ứng viên đó qua LLM batch (tách riêng làn Private 🔒 Local
          vs Normal Hybrid) hoặc bộ chấm điểm cục bộ để tạo danh sách đề xuất cho người dùng duyệt.
        """
        target = self.db.get_domain(target_domain_slug)
        if not target:
            return {
                "total_docs_in_db": 0,
                "stage1_candidates_scanned": 0,
                "stage2_engine": "none",
                "suggestions": [],
            }

        dash_counts = self.db.get_dashboard_data(scope="all", days_ahead=7)["counts"]
        total_docs = dash_counts["total_active"]

        # TẦNG 1: Hybrid Search (FTS5 + Vector) trên TOÀN BỘ kho -> lấy Top max_candidates ứng viên
        query_text = f"{target['name']} {target['ai_description']} {' '.join(target.get('examples', []))}"
        raw_candidates = self.db.hybrid_search(query_text, scope="all", limit=max_candidates + 10)
        candidates = [d for d in raw_candidates if d["primary_domain"] != target_domain_slug][:max_candidates]

        if not candidates:
            return {
                "total_docs_in_db": total_docs,
                "stage1_candidates_scanned": 0,
                "stage2_engine": "stage1-empty",
                "suggestions": [],
            }

        # TẦNG 2: Thẩm định tách làn (Private 🔒 ép Local, Normal theo Hybrid-Smart)
        private_cands = [c for c in candidates if c["sensitivity"] == "private"]
        normal_cands = [c for c in candidates if c["sensitivity"] != "private"]

        suggestions: list[dict[str, Any]] = []
        engines_used: list[str] = []

        for group, force_loc in [(normal_cands, target["default_sensitivity"] == "private"), (private_cands, True)]:
            if not group:
                continue
            verified, engine = self.ai.verify_reclassify_batch(
                target_domain=target,
                candidates=group,
                force_local=force_loc,
            )
            engines_used.append(engine)
            if verified:
                suggestions.extend(verified)
            else:
                # Fallback cục bộ trên đúng tập ứng viên Tầng 1
                domains = self.db.list_domains()
                for d in group:
                    res = self.ai._heuristic_classify(
                        text=f"{d['title']}\n{d['summary']}\n{d['content'][:1500]}",
                        filename=d.get("original_filename"),
                        domains=domains,
                    )
                    if res["primary_domain"] == target_domain_slug or target_domain_slug in (res.get("secondary_domains") or []):
                        suggestions.append(
                            {
                                "doc_id": d["id"],
                                "title": d["title"],
                                "current_domain": d["primary_domain"],
                                "suggested_domain": target_domain_slug,
                                "sensitivity": d["sensitivity"],
                                "confidence": res.get("confidence", 0.78),
                                "reason": f"Khớp từ khóa & ngữ nghĩa với miền {target['name']}",
                                "summary": (d.get("summary") or d.get("content", ""))[:160],
                            }
                        )

        return {
            "total_docs_in_db": total_docs,
            "stage1_candidates_scanned": len(candidates),
            "stage2_engine": " + ".join(sorted(set(engines_used))) or "local-heuristic",
            "suggestions": suggestions,
        }

    def _resolve_pre_sensitivity(
        self,
        explicit_sensitivity: str | None,
        explicit_domain: str | None,
        domains: list[dict[str, Any]],
    ) -> str:
        if explicit_sensitivity in ("private", "normal"):
            return explicit_sensitivity
        if explicit_domain:
            for d in domains:
                if d["slug"] == explicit_domain:
                    return d["default_sensitivity"]
        return "normal"

    def _extract_from_bytes(
        self,
        *,
        data: bytes,
        filename: str,
        mime_type: str,
        file_mtime_iso: str | None = None,
    ) -> tuple[str, str | None, bytes | None, str | None, dict[str, list[dict[str, Any]]]]:
        ext = Path(filename).suffix.lower()
        source_created_at: str | None = file_mtime_iso
        image_bytes: bytes | None = None
        image_mime: str | None = None
        direct_entities: dict[str, list[dict[str, Any]]] = {}
        text = ""

        # 1. PDF
        if ext == ".pdf" or mime_type == "application/pdf":
            try:
                reader = PdfReader(io.BytesIO(data))
                parts = []
                for idx, page in enumerate(reader.pages[:60]):
                    pt = (page.extract_text() or "").strip()
                    if pt:
                        parts.append(f"[Trang {idx + 1}]\n{pt}")
                text = "\n\n".join(parts)
                meta = reader.metadata
                if meta and meta.creation_date:
                    source_created_at = meta.creation_date.isoformat(timespec="seconds")
            except Exception as e:
                text = f"[Không thể trích xuất văn bản PDF: {e}]"

        # 2. Word .docx
        elif ext == ".docx":
            try:
                document = docx.Document(io.BytesIO(data))
                paras = [p.text.strip() for p in document.paragraphs if p.text.strip()]
                tables_txt: list[str] = []
                for tbl in document.tables:
                    for row in tbl.rows:
                        cells = [c.text.strip() for c in row.cells]
                        if any(cells):
                            tables_txt.append(" | ".join(cells))
                text = "\n".join(paras + tables_txt)
                if document.core_properties.created:
                    source_created_at = document.core_properties.created.isoformat(timespec="seconds")
            except Exception as e:
                text = f"[Lỗi đọc DOCX: {e}]"

        # 3. Excel .xlsx
        elif ext in (".xlsx", ".xlsm"):
            try:
                wb = openpyxl.load_workbook(io.BytesIO(data), data_only=True, read_only=True)
                lines: list[str] = []
                for sheet_name in wb.sheetnames[:10]:
                    ws = wb[sheet_name]
                    lines.append(f"### Sheet: {sheet_name}")
                    for r_idx, row in enumerate(ws.iter_rows(values_only=True)):
                        if r_idx > 250:
                            break
                        vals = [str(v).strip() for v in row if v is not None and str(v).strip() != ""]
                        if vals:
                            lines.append(" | ".join(vals))
                text = "\n".join(lines)
                if wb.properties and wb.properties.created:
                    source_created_at = wb.properties.created.isoformat(timespec="seconds")
            except Exception as e:
                text = f"[Lỗi đọc XLSX: {e}]"

        # 4. CSV
        elif ext == ".csv":
            try:
                decoded = data.decode("utf-8", errors="replace")
                reader = csv.reader(io.StringIO(decoded))
                rows = [" | ".join(r) for idx, r in enumerate(reader) if idx < 300 and any(r)]
                text = "\n".join(rows)
            except Exception:
                text = data.decode("utf-8", errors="replace")

        # 5. ICS Calendar
        elif ext == ".ics":
            decoded = data.decode("utf-8", errors="replace")
            text = decoded
            events: list[dict[str, Any]] = []
            for block in decoded.split("BEGIN:VEVENT")[1:]:
                sm = re.search(r"SUMMARY:(.*)", block)
                dm = re.search(r"DTSTART[^:]*:(\d{8})", block)
                if sm and dm:
                    raw_d = dm.group(1)
                    iso_d = f"{raw_d[:4]}-{raw_d[4:6]}-{raw_d[6:8]}"
                    events.append(
                        {
                            "title": sm.group(1).strip(),
                            "event_type": "appointment",
                            "calendar_type": "solar",
                            "event_date": iso_d,
                            "recurrence": "yearly" if "FREQ=YEARLY" in block else "none",
                            "remind_before_days": [7, 1],
                            "notes": "Nhập từ file lịch .ics",
                        }
                    )
            if events:
                direct_entities["date_events"] = events

        # 6. Images (JPG, PNG, WEBP, BMP, GIF)
        elif ext in (".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif") or mime_type.startswith("image/"):
            image_bytes = data
            image_mime = mime_type if mime_type.startswith("image/") else "image/jpeg"
            try:
                img = Image.open(io.BytesIO(data))
                exif = img.getexif()
                if exif:
                    for tag_id, val in exif.items():
                        tag_name = ExifTags.TAGS.get(tag_id, "")
                        if tag_name in ("DateTimeOriginal", "DateTime") and isinstance(val, str):
                            try:
                                dt = datetime.strptime(val.strip(), "%Y:%m:%d %H:%M:%S")
                                source_created_at = dt.isoformat(timespec="seconds")
                                break
                            except Exception:
                                pass
                text = f"Ảnh đính kèm: {filename} ({img.width}x{img.height}px)"
            except Exception:
                text = f"Ảnh đính kèm: {filename}"

            # Chạy OCR cục bộ 100% offline (RapidOCR giữ bố cục hàng/cột -> fallback tesseract)
            ocr_text = _run_local_ocr_layout(data, ext=ext or ".png")
            if ocr_text:
                text = f"{text}\n\n[Nội dung OCR từ ảnh]\n{ocr_text}"

        # 7. Audio / Voice Memo
        elif ext in (".mp3", ".wav", ".m4a", ".ogg", ".opus", ".flac") or mime_type.startswith("audio/"):
            text = f"Bản ghi âm: {filename} ({len(data):,} bytes)"
            # Tự động nhận diện giọng nói cục bộ nếu người dùng đã cài faster-whisper
            try:
                from faster_whisper import WhisperModel  # type: ignore

                with tempfile.NamedTemporaryFile(suffix=ext or ".ogg") as tmp:
                    tmp.write(data)
                    tmp.flush()
                    model = WhisperModel("small", device="cpu", compute_type="int8")
                    segments, _ = model.transcribe(tmp.name, language="vi")
                    transcript = " ".join(seg.text.strip() for seg in segments).strip()
                    if transcript:
                        text = f"[Gỡ băng ghi âm]\n{transcript}"
            except Exception:
                text += "\n(Mẹo: cài thêm `faster-whisper` để tự động chuyển ghi âm tiếng Việt thành văn bản cục bộ)."

        # 8. HTML
        elif ext in (".html", ".htm"):
            raw_html = data.decode("utf-8", errors="replace")
            cleaned = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", raw_html, flags=re.S | re.I)
            cleaned = re.sub(r"<[^>]+>", " ", cleaned)
            text = re.sub(r"\s+", " ", cleaned).strip()

        # 9. JSON / YAML / Plain text / Markdown / Code
        elif ext in (".txt", ".md", ".json", ".yaml", ".yml", ".log", ".py", ".js", ".ts", ".sql", ".xml") or mime_type.startswith("text/"):
            decoded = data.decode("utf-8", errors="replace")
            if ext == ".json":
                try:
                    text = json.dumps(json.loads(decoded), ensure_ascii=False, indent=2)
                except Exception:
                    text = decoded
            else:
                text = decoded

        # 10. Bất kỳ định dạng file nào khác
        else:
            text = f"Tệp lưu trữ đa định dạng: {filename} (loại: {mime_type}, dung lượng: {len(data):,} bytes)"

        return text, source_created_at, image_bytes, image_mime, direct_entities
