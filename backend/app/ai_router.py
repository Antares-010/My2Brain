from __future__ import annotations

import base64
import json
import re
from typing import Any

import httpx

from .config import AppConfig
from .utils import (
    add_months,
    build_upcoming_calendar_reference,
    parse_date_flexible,
    strip_vietnamese_accents,
    today_local,
)

try:
    from google import genai
    from google.genai import types as genai_types
except Exception:
    genai = None  # type: ignore[assignment]
    genai_types = None  # type: ignore[assignment]


class HybridAIRouter:
    """
    Bộ định tuyến AI Hybrid-Smart:
    - Vùng Private 🔒 HOẶC chế độ local_only: KHÓA CỨNG 100% cục bộ (Ollama -> Heuristic).
      Tuyệt đối KHÔNG BAO GIỜ gửi dữ liệu Private ra Cloud API.
    - Vùng Normal ở chế độ hybrid: Ưu tiên Gemini API (nếu có key) -> fallback Ollama -> Heuristic cục bộ.
    """

    def __init__(self, cfg: AppConfig) -> None:
        self.cfg = cfg

    def can_use_cloud(self, sensitivity: str, force_local: bool = False) -> bool:
        if force_local:
            return False
        if sensitivity == "private":
            return False
        if self.cfg.settings.ai_mode != "hybrid":
            return False
        if not self.cfg.settings.gemini_api_key or genai is None:
            return False
        return True

    def check_status(self) -> dict[str, Any]:
        s = self.cfg.settings
        ollama_online = False
        ollama_models: list[str] = []
        try:
            resp = httpx.get(f"{s.ollama_base_url.rstrip('/')}/api/tags", timeout=1.5)
            if resp.status_code == 200:
                ollama_online = True
                ollama_models = [m.get("name", "") for m in resp.json().get("models", [])]
        except Exception:
            ollama_online = False

        gemini_ready = bool(s.gemini_api_key and genai is not None)
        return {
            "ai_mode": s.ai_mode,
            "gemini_ready": gemini_ready,
            "gemini_model": s.gemini_model,
            "ollama_online": ollama_online,
            "ollama_base_url": s.ollama_base_url,
            "ollama_model": s.ollama_model,
            "ollama_models_installed": ollama_models,
            "private_lane_engine": f"Ollama ({s.ollama_model})" if ollama_online else "Local Heuristic Engine (Offline)",
            "normal_lane_engine": (
                f"Gemini ({s.gemini_model})"
                if (s.ai_mode == "hybrid" and gemini_ready)
                else (f"Ollama ({s.ollama_model})" if ollama_online else "Local Heuristic Engine (Offline)")
            ),
        }

    # ---------------- CLASSIFICATION & EXTRACTION ----------------
    def classify_and_extract(
        self,
        *,
        text: str,
        filename: str | None,
        domains: list[dict[str, Any]],
        sensitivity: str = "normal",
        preferred_domain: str | None = None,
        image_bytes: bytes | None = None,
        image_mime: str | None = None,
        force_local: bool = False,
    ) -> dict[str, Any]:
        today_str = today_local(self.cfg.settings.timezone).isoformat()
        domain_guide = "\n".join(
            f"- slug: `{d['slug']}` | tên: {d['name']} | vùng: {d['default_sensitivity']} | mô tả: {d['ai_description']}"
            + (f" | ví dụ: {'; '.join(d.get('examples', [])[:3])}" if d.get("examples") else "")
            for d in domains
        )

        prompt = f"""Bạn là bộ phân loại thông tin cho hệ thống Bộ não thứ 2 cá nhân (My2Brain).
Hôm nay là ngày: {today_str} (múi giờ Việt Nam +07:00).

DANH SÁCH MIỀN HIỆN CÓ:
{domain_guide}

Hãy phân tích tài liệu/ghi chú dưới đây và trả về JSON hợp lệ duy nhất (không kèm markdown fence) theo đúng cấu trúc:
{{
  "title": "Tiêu đề ngắn gọn, rõ ràng bằng tiếng Việt",
  "summary": "Tóm tắt 1-3 câu súc tích",
  "extracted_text": "QUAN TRỌNG: Nếu có ảnh (như thời khóa biểu, bảng biểu, lịch học, hóa đơn, tài liệu chụp), hãy chép ĐẦY ĐỦ 100% toàn bộ chữ, từng thứ/ngày, giờ/tiết, tên môn học, phòng học, số liệu dưới dạng bảng Markdown có cấu trúc rõ ràng, tuyệt đối không tóm tắt bỏ sót. Nếu chỉ có text thì để chuỗi rỗng.",
  "primary_domain": "slug của 1 miền phù hợp nhất trong danh sách trên",
  "secondary_domains": ["slug miền phụ nếu liên quan, có thể rỗng"],
  "tags": ["tag-khong-dau-hoac-ngan-gon"],
  "effective_date": "YYYY-MM-DD ngày thực sự bắt đầu/mua/diễn ra trong nội dung, hoặc null nếu không nêu rõ",
  "confidence": 0.90,
  "date_events": [
    {{
      "title": "Tên sự kiện/hạn chót",
      "event_type": "birthday|anniversary|memorial|expiry|appointment|reminder",
      "calendar_type": "solar|lunar",
      "event_date": "YYYY-MM-DD",
      "recurrence": "none|yearly|monthly|weekly",
      "remind_before_days": [30, 7, 1],
      "notes": ""
    }}
  ],
  "asset_warranties": [
    {{
      "item_name": "Tên sản phẩm/tài sản",
      "brand": "",
      "serial_no": "",
      "vendor": "",
      "purchase_date": "YYYY-MM-DD hoặc null",
      "warranty_months": 12,
      "expiry_date": "YYYY-MM-DD hoặc null",
      "price_vnd": 0,
      "notes": ""
    }}
  ],
  "tasks_goals": [
    {{
      "title": "Tên công việc hoặc mục tiêu",
      "target_year": {today_local(self.cfg.settings.timezone).year},
      "quarter": "Q1|Q2|Q3|Q4 hoặc null",
      "due_date": "YYYY-MM-DD hoặc null",
      "status": "todo|doing|done|blocked",
      "priority": "low|medium|high",
      "project": "",
      "notes": ""
    }}
  ],
  "preferences": [
    {{
      "person_name": "Bản thân hoặc tên người",
      "category": "ăn uống|sở thích|thói quen|size|sức khỏe|khác",
      "sentiment": "like|dislike|neutral",
      "detail": "Nội dung sở thích/thói quen",
      "effective_date": "YYYY-MM-DD hoặc null"
    }}
  ]
}}

TÊN FILE: {filename or "Ghi chú trực tiếp"}
NỘI DUNG:
{text[:8000]}
"""

        raw_result: dict[str, Any] | None = None
        provider_used = "local-heuristic"

        # 1. Cloud Gemini (CHỈ khi sensitivity != private và ai_mode == hybrid)
        if self.can_use_cloud(sensitivity, force_local=force_local):
            raw_result = self._call_gemini_json(prompt, image_bytes=image_bytes, image_mime=image_mime)
            if raw_result:
                provider_used = f"gemini:{self.cfg.settings.gemini_model}"

        # 2. Local Ollama (cho Private 🔒, chế độ local_only, hoặc fallback)
        if raw_result is None:
            raw_result = self._call_ollama_json(prompt, image_bytes=image_bytes)
            if raw_result:
                model_name = (
                    self.cfg.settings.ollama_vision_model if image_bytes else self.cfg.settings.ollama_model
                )
                provider_used = f"ollama:{model_name}"

        # 3. Deterministic Vietnamese Heuristic Fallback (luôn hoạt động 100% offline!)
        if raw_result is None:
            raw_result = self._heuristic_classify(text=text, filename=filename, domains=domains)
            provider_used = "local-heuristic"

        valid_slugs = {d["slug"] for d in domains}
        chosen_domain = preferred_domain if (preferred_domain in valid_slugs) else raw_result.get("primary_domain")
        if chosen_domain not in valid_slugs:
            chosen_domain = "05_knowledge" if "05_knowledge" in valid_slugs else domains[0]["slug"]

        raw_result["primary_domain"] = chosen_domain
        raw_result["secondary_domains"] = [
            s for s in (raw_result.get("secondary_domains") or []) if s in valid_slugs and s != chosen_domain
        ]
        raw_result["provider_used"] = provider_used
        return raw_result

    # ---------------- ANSWER SYNTHESIS ----------------
    def synthesize_answer(
        self,
        *,
        question: str,
        context_block: str,
        privacy_enforced_local: bool,
        images: list[tuple[bytes, str]] | None = None,
    ) -> tuple[str, str]:
        today = today_local(self.cfg.settings.timezone)
        cal_ref = build_upcoming_calendar_reference(today, days=14)
        prompt = f"""Bạn là trợ lý Bộ não thứ 2 cá nhân (My2Brain) trả lời bằng tiếng Việt rõ ràng, trực tiếp, súc tích, thân thiện.

LỊCH THAM CHIẾU CHÍNH XÁC (+07:00):
{cal_ref}

QUY TẮC BẮT BUỘC:
1. CHỈ trả lời dựa trên DỮ LIỆU TRONG BỘ NÃO và HÌNH ẢNH ĐÍNH KÈM (nếu có). Tuyệt đối KHÔNG bịa thông tin.
2. Nếu có hình ảnh đính kèm (ví dụ thời khóa biểu, hóa đơn, bảng lịch), hãy ĐỌC TRỰC TIẾP nội dung trong ảnh để trả lời chính xác câu hỏi (VD: Thứ 3 tuần sau học môn gì, tiết nào, mấy giờ, phòng nào).
3. Nếu dữ liệu không có thông tin cần hỏi, nói thẳng "Chưa tìm thấy thông tin này trong My2Brain".
4. Luôn trích dẫn nguồn rõ ràng theo định dạng `[Tiêu đề | Ngày lưu/Mốc]`.
5. Khi người dùng hỏi "đã bao lâu rồi", hãy sử dụng chính xác số năm/tháng/ngày đã được hệ thống tính sẵn trong dữ liệu.
6. Trả lời thẳng vào trọng tâm câu hỏi bằng gạch đầu dòng hoặc bảng ngắn dễ đọc.

CÂU HỎI CỦA NGƯỜI DÙNG:
{question}

DỮ LIỆU TRONG BỘ NÃO:
{context_block}
"""

        sensitivity = "private" if privacy_enforced_local else "normal"
        if self.can_use_cloud(sensitivity, force_local=privacy_enforced_local):
            ans = self._call_gemini_text(prompt, images=images)
            if ans:
                return ans, f"gemini:{self.cfg.settings.gemini_model}"

        ans = self._call_ollama_text(prompt, images=images)
        if ans:
            model_used = self.cfg.settings.ollama_vision_model if images else self.cfg.settings.ollama_model
            return ans, f"ollama:{model_used}"

        return "", "local-structured"

    # ---------------- LOW-LEVEL PROVIDERS ----------------
    def _call_gemini_json(
        self,
        prompt: str,
        image_bytes: bytes | None = None,
        image_mime: str | None = None,
    ) -> dict[str, Any] | None:
        if genai is None or genai_types is None or not self.cfg.settings.gemini_api_key:
            return None
        try:
            client = genai.Client(api_key=self.cfg.settings.gemini_api_key)
            contents: list[Any] = [prompt]
            if image_bytes and image_mime:
                contents.append(genai_types.Part.from_bytes(data=image_bytes, mime_type=image_mime))
            resp = client.models.generate_content(
                model=self.cfg.settings.gemini_model,
                contents=contents,
                config=genai_types.GenerateContentConfig(
                    response_mime_type="application/json",
                    temperature=0.1,
                ),
            )
            return self._parse_json_safe(resp.text or "")
        except Exception:
            return None

    def _call_gemini_text(
        self,
        prompt: str,
        images: list[tuple[bytes, str]] | None = None,
    ) -> str | None:
        if genai is None or not self.cfg.settings.gemini_api_key:
            return None
        try:
            client = genai.Client(api_key=self.cfg.settings.gemini_api_key)
            contents: list[Any] = [prompt]
            if images and genai_types is not None:
                for img_bytes, img_mime in images[:2]:
                    contents.append(genai_types.Part.from_bytes(data=img_bytes, mime_type=img_mime))
            resp = client.models.generate_content(
                model=self.cfg.settings.gemini_model,
                contents=contents,
            )
            return (resp.text or "").strip() or None
        except Exception:
            return None

    def _call_ollama_json(self, prompt: str, image_bytes: bytes | None = None) -> dict[str, Any] | None:
        base = self.cfg.settings.ollama_base_url.rstrip("/")
        model = self.cfg.settings.ollama_vision_model if image_bytes else self.cfg.settings.ollama_model
        payload: dict[str, Any] = {
            "model": model,
            "prompt": prompt,
            "stream": False,
            "format": "json",
            "options": {"temperature": 0.1},
        }
        if image_bytes:
            payload["images"] = [base64.b64encode(image_bytes).decode("ascii")]
        try:
            resp = httpx.post(f"{base}/api/generate", json=payload, timeout=45.0)
            if resp.status_code == 200:
                return self._parse_json_safe(resp.json().get("response", ""))
        except Exception:
            return None
        return None

    def _call_ollama_text(
        self,
        prompt: str,
        images: list[tuple[bytes, str]] | None = None,
    ) -> str | None:
        base = self.cfg.settings.ollama_base_url.rstrip("/")
        model = self.cfg.settings.ollama_vision_model if images else self.cfg.settings.ollama_model
        payload: dict[str, Any] = {
            "model": model,
            "prompt": prompt,
            "stream": False,
            "options": {"temperature": 0.2},
        }
        if images:
            payload["images"] = [base64.b64encode(b).decode("ascii") for b, _ in images[:2]]
        try:
            resp = httpx.post(f"{base}/api/generate", json=payload, timeout=45.0)
            if resp.status_code == 200:
                return (resp.json().get("response") or "").strip() or None
        except Exception:
            return None
        return None

    def _parse_json_safe(self, text: str) -> dict[str, Any] | None:
        raw = text.strip()
        if raw.startswith("```"):
            raw = re.sub(r"^```[a-zA-Z]*\n?", "", raw)
            raw = re.sub(r"\n?```$", "", raw).strip()
        try:
            obj = json.loads(raw)
            return obj if isinstance(obj, dict) else None
        except Exception:
            match = re.search(r"\{.*\}", raw, re.DOTALL)
            if match:
                try:
                    obj = json.loads(match.group(0))
                    return obj if isinstance(obj, dict) else None
                except Exception:
                    return None
        return None

    # ---------------- LOCAL VIETNAMESE HEURISTIC ENGINE ----------------
    def _heuristic_classify(
        self,
        *,
        text: str,
        filename: str | None,
        domains: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """Bộ phân loại & trích xuất thực thể cục bộ nhanh (tiếng Việt), luôn chạy 100% offline."""
        combined = f"{filename or ''} {text}".strip()
        norm = strip_vietnamese_accents(combined.lower())
        today = today_local(self.cfg.settings.timezone)

        # 1. Score every domain (kể cả miền người dùng tự tạo dựa trên name + ai_description + examples!)
        builtin_keywords: dict[str, list[str]] = {
            "01_profile": ["so thich", "thich", "ghet", "size", "di ung", "thoi quen", "ca phe", "chay bo", "bo thuoc", "tap gym", "nhom mau"],
            "02_dates": ["sinh nhat", "ky niem", "ngay gio", "am lich", "het han", "gia han", "dang kiem", "lich hen", "nhac nho"],
            "03_assets": ["bao hanh", "hoa don", "serial", "mua may", "thiet bi", "laptop", "dien thoai", "may loc", "tu lanh", "xe may", "bao duong"],
            "04_work": ["cong viec", "muc tieu", "ke hoach", "okr", "du an", "hop ", "bao cao", "deadline", "quy ", "q1", "q2", "q3", "q4", "task", "todo"],
            "05_knowledge": ["ghi chu", "y tuong", "tom tat", "sach", "huong dan", "kien thuc", "cong thuc", "hoc tap", "tai lieu"],
            "06_people": ["anh ", "chi ", "em ", "bo ", "me ", "vo ", "chong", "ban be", "dong nghiep", "doi tac", "tang qua"],
            "07_finance_legal": ["cccd", "cmnd", "ho chieu", "hop dong", "thue ", "ngan hang", "sao ke", "khoan vay", "cho vay", "bao hiem", "so tiet kiem", "phap ly", "mat khau"],
            "08_archive": ["da ban", "da xong", "luu tru", "lich su", "cu "],
        }

        domain_scores: dict[str, float] = {}
        for d in domains:
            slug = d["slug"]
            score = 0.0
            for kw in builtin_keywords.get(slug, []):
                if kw in norm:
                    score += 3.0
            # Match dynamically against user-provided name + ai_description + examples!
            desc_source = f"{d['name']} {d['ai_description']} {' '.join(d.get('examples', []))}"
            desc_tokens = {
                t for t in re.findall(r"[a-z0-9]{3,}", strip_vietnamese_accents(desc_source.lower()))
                if t not in {"cho", "cua", "cac", "nhung", "voi", "trong", "lien", "quan", "den", "thong", "tin", "luu", "tru", "ngay", "thang", "nam"}
            }
            for tok in desc_tokens:
                if tok in norm:
                    score += 1.2 if not d.get("is_system") else 0.45
            domain_scores[slug] = score

        ranked = sorted(domain_scores.items(), key=lambda x: x[1], reverse=True)
        best_slug, best_score = ranked[0] if ranked else ("05_knowledge", 0.0)
        if best_score < 1.5:
            best_slug = "05_knowledge" if "05_knowledge" in domain_scores else best_slug
            confidence = 0.65
        else:
            confidence = min(0.92, 0.72 + best_score * 0.03)

        secondary = [s for s, sc in ranked[1:3] if sc >= 2.5 and s != best_slug]

        # 2. Extract dates (DD/MM/YYYY, YYYY-MM-DD, tháng M/YYYY)
        date_matches = re.findall(r"\b(\d{1,2}[/\-.]\d{1,2}[/\-.]\d{4}|\d{4}-\d{1,2}-\d{1,2})\b", text)
        parsed_dates = [d for d in (parse_date_flexible(m) for m in date_matches) if d is not None]
        if not parsed_dates:
            my_matches = re.findall(r"(?:thang|tháng)\s*(\d{1,2})\s*[/\-.]\s*(\d{4})", text, re.IGNORECASE)
            for m_str, y_str in my_matches:
                pd = parse_date_flexible(f"{y_str}-{int(m_str):02d}-01")
                if pd:
                    parsed_dates.append(pd)

        # Effective date (e.g., "từ 15/06/2026" or first date in text)
        effective_date: str | None = parsed_dates[0].isoformat() if parsed_dates else None

        # 3. Extract title & summary
        first_line = next((ln.strip("# -*•\t ") for ln in text.splitlines() if ln.strip()), "")
        title = (first_line[:88] if first_line else (filename or "Ghi chú mới")).strip()
        summary = text.strip().replace("\n", " ")[:240]

        # 4. Extract structured entities
        date_events: list[dict[str, Any]] = []
        asset_warranties: list[dict[str, Any]] = []
        tasks_goals: list[dict[str, Any]] = []
        preferences: list[dict[str, Any]] = []

        is_lunar = "am lich" in norm or "ngay gio" in norm
        is_leap_month = is_lunar and ("nhuan" in norm)
        is_yearly = any(k in norm for k in ["hang nam", "sinh nhat", "ngay gio", "ky niem", "moi nam"])

        # Asset / Warranty extraction
        if any(k in norm for k in ["bao hanh", "hoa don", "serial", "mua "]):
            w_match = re.search(r"bao hanh\s*(?:chinh hang\s*)?(\d+)\s*(thang|nam)", norm)
            w_months: int | None = None
            if w_match:
                val = int(w_match.group(1))
                w_months = val * 12 if w_match.group(2) == "nam" else val
            p_date = parsed_dates[0] if parsed_dates else today
            exp_date = parsed_dates[1] if len(parsed_dates) >= 2 else (add_months(p_date, w_months) if w_months else None)
            serial_m = re.search(r"(?:serial|s/n|sn)\s*[:#]?\s*([A-Za-z0-9\-]+)", text, re.IGNORECASE)
            price_vnd: float | None = None
            price_m = re.search(r"(\d+(?:[.,]\d+)?)\s*(trieu|tr\b|k\b|vnd|dong)", norm)
            if price_m:
                num = float(price_m.group(1).replace(",", "."))
                unit = price_m.group(2)
                if unit in ("trieu", "tr"):
                    price_vnd = num * 1_000_000
                elif unit == "k":
                    price_vnd = num * 1_000
                else:
                    price_vnd = num
            asset_warranties.append(
                {
                    "item_name": title[:80],
                    "brand": "",
                    "serial_no": serial_m.group(1) if serial_m else "",
                    "vendor": "",
                    "purchase_date": p_date.isoformat(),
                    "warranty_months": w_months,
                    "expiry_date": exp_date.isoformat() if exp_date else None,
                    "price_vnd": price_vnd,
                    "notes": "",
                }
            )
            if exp_date:
                date_events.append(
                    {
                        "title": f"Hết hạn bảo hành: {title[:60]}",
                        "event_type": "expiry",
                        "calendar_type": "solar",
                        "event_date": exp_date.isoformat(),
                        "recurrence": "none",
                        "remind_before_days": [30, 7, 1],
                        "notes": "",
                    }
                )

        # Date events (sinh nhật, ngày giỗ, hết hạn...)
        if any(k in norm for k in ["sinh nhat", "ky niem", "ngay gio", "het han", "gia han", "dang kiem", "lich hen"]) and not asset_warranties:
            ev_date = parsed_dates[0] if parsed_dates else None
            if not ev_date:
                dm = re.search(r"\b(\d{1,2})[/\-.](\d{1,2})\b", text)
                if dm:
                    ev_date = parse_date_flexible(f"{today.year}-{int(dm.group(2)):02d}-{int(dm.group(1)):02d}")
            if ev_date:
                ev_type = "birthday" if "sinh nhat" in norm else ("memorial" if "ngay gio" in norm else ("expiry" if any(k in norm for k in ["het han", "gia han", "dang kiem"]) else "reminder"))
                date_events.append(
                    {
                        "title": title[:80],
                        "event_type": ev_type,
                        "calendar_type": "lunar" if is_lunar else "solar",
                        "event_date": ev_date.isoformat(),
                        "is_leap_month": is_leap_month,
                        "recurrence": "yearly" if is_yearly else "none",
                        "remind_before_days": [30, 7, 1] if ev_type == "expiry" else [7, 1],
                        "notes": "",
                    }
                )

        # Tasks / Yearly Goals
        if best_slug == "04_work" or any(k in norm for k in ["muc tieu", "ke hoach", "cong viec", "hoan thanh", "deadline", "q1", "q2", "q3", "q4"]):
            q_match = re.search(r"\b(q[1-4]|quy\s*[1-4])\b", norm)
            quarter = f"Q{q_match.group(1)[-1]}" if q_match else None
            y_match = re.search(r"\b(202\d|203\d)\b", text)
            target_year = int(y_match.group(1)) if y_match else today.year
            status = "done" if any(k in norm for k in ["da xong", "hoan thanh roi", "[x]"]) else ("doing" if "dang lam" in norm else "todo")
            tasks_goals.append(
                {
                    "title": title[:90],
                    "target_year": target_year,
                    "quarter": quarter,
                    "due_date": parsed_dates[-1].isoformat() if parsed_dates else None,
                    "status": status,
                    "priority": "high" if any(k in norm for k in ["gap", "quan trong", "uu tien"]) else "medium",
                    "project": "",
                    "notes": "",
                }
            )

        # Preferences / Habits
        if best_slug in ("01_profile", "06_people") or any(k in norm for k in ["so thich", "thich ", "ghet ", "khong an", "size ", "thoi quen", "bo ca phe", "chay bo"]):
            sentiment = "dislike" if any(k in norm for k in ["ghet", "khong thich", "di ung", "khong an", "bo "]) else "like"
            preferences.append(
                {
                    "person_name": "Bản thân" if best_slug != "06_people" else "Người liên quan",
                    "category": "sở thích / thói quen",
                    "sentiment": sentiment,
                    "detail": summary[:160],
                    "effective_date": effective_date,
                }
            )

        # Simple tags
        tags: list[str] = []
        for tag_kw, tag_name in [
            ("bao hanh", "bao-hanh"),
            ("hoa don", "hoa-don"),
            ("sinh nhat", "sinh-nhat"),
            ("am lich", "am-lich"),
            ("het han", "het-han"),
            ("muc tieu", "muc-tieu-nam"),
            ("so thich", "so-thich"),
            ("hop dong", "hop-dong"),
            ("xe ", "xe-co"),
        ]:
            if tag_kw in norm:
                tags.append(tag_name)

        return {
            "title": title,
            "summary": summary,
            "extracted_text": "",
            "primary_domain": best_slug,
            "secondary_domains": secondary,
            "tags": tags,
            "effective_date": effective_date,
            "confidence": round(confidence, 2),
            "date_events": date_events,
            "asset_warranties": asset_warranties,
            "tasks_goals": tasks_goals,
            "preferences": preferences,
        }

    def verify_reclassify_batch(
        self,
        *,
        target_domain: dict[str, Any],
        candidates: list[dict[str, Any]],
        force_local: bool = False,
    ) -> tuple[list[dict[str, Any]], str]:
        """
        Tầng 2 của Lọc 2 tầng (Two-stage Filtering):
        Chỉ gửi tối đa Top 40 ứng viên đã được FTS5 + Vector lọc gọn qua LLM (1 request batch gọn nhẹ)
        để thẩm định xem mục nào thật sự nên chuyển sang target_domain.
        Tôn trọng tuyệt đối khóa Private 🔒 (nếu có bất kỳ mục Private nào -> force_local=True).
        """
        if not candidates:
            return [], "none"

        has_private = force_local or target_domain["default_sensitivity"] == "private" or any(
            c.get("sensitivity") == "private" for c in candidates
        )

        items_text = "\n".join(
            f"- id: `{c['id']}` | miền hiện tại: `{c['primary_domain']}` | tiêu đề: {c['title']} | tóm tắt: {(c.get('summary') or c.get('content', ''))[:180]}"
            for c in candidates[:40]
        )
        prompt = f"""Bạn đang thẩm định đề xuất phân loại lại dữ liệu cũ cho miền mới trong My2Brain.

MIỀN ĐÍCH MỚI:
- slug: `{target_domain['slug']}`
- tên: {target_domain['name']}
- mô tả: {target_domain['ai_description']}
- ví dụ: {'; '.join(target_domain.get('examples', [])[:4])}

DANH SÁCH ỨNG VIÊN ĐÃ QUA TẦNG LỌC VECTOR/FTS5 ({len(candidates[:40])} mục):
{items_text}

Hãy chọn CHỈ những mục thực sự phù hợp nhất với miền đích `{target_domain['slug']}` hơn là miền hiện tại của chúng.
Trả về JSON duy nhất:
{{
  "matches": [
    {{"doc_id": "...", "confidence": 0.9, "reason": "Lý do ngắn gọn 1 câu"}}
  ]
}}
"""
        raw: dict[str, Any] | None = None
        provider = "local-heuristic"
        if self.can_use_cloud("private" if has_private else "normal", force_local=has_private):
            raw = self._call_gemini_json(prompt)
            if raw:
                provider = f"gemini:{self.cfg.settings.gemini_model}"
        if raw is None:
            raw = self._call_ollama_json(prompt)
            if raw:
                provider = f"ollama:{self.cfg.settings.ollama_model}"

        if raw and isinstance(raw.get("matches"), list):
            cand_map = {c["id"]: c for c in candidates}
            out: list[dict[str, Any]] = []
            for m in raw["matches"]:
                did = m.get("doc_id")
                if did in cand_map:
                    doc = cand_map[did]
                    out.append(
                        {
                            "doc_id": did,
                            "title": doc["title"],
                            "current_domain": doc["primary_domain"],
                            "suggested_domain": target_domain["slug"],
                            "sensitivity": doc["sensitivity"],
                            "confidence": round(float(m.get("confidence", 0.85)), 2),
                            "reason": str(m.get("reason", "")).strip(),
                            "summary": (doc.get("summary") or doc.get("content", ""))[:160],
                        }
                    )
            return out, provider

        # Heuristic fallback trên tập ứng viên đã qua tầng 1
        return [], "local-heuristic"
