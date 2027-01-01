from __future__ import annotations

import hashlib
import re
import unicodedata
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from .lunar_vn import lunar_to_solar_vn

VN_TZ = ZoneInfo("Asia/Ho_Chi_Minh")


def now_local(tz_name: str = "Asia/Ho_Chi_Minh") -> datetime:
    try:
        tz = ZoneInfo(tz_name)
    except Exception:
        tz = timezone(timedelta(hours=7))
    return datetime.now(tz)


def now_iso(tz_name: str = "Asia/Ho_Chi_Minh") -> str:
    return now_local(tz_name).isoformat(timespec="seconds")


def today_local(tz_name: str = "Asia/Ho_Chi_Minh") -> date:
    return now_local(tz_name).date()


def strip_vietnamese_accents(text: str) -> str:
    """Chuyển tiếng Việt có dấu thành không dấu để tìm kiếm FTS5 linh hoạt."""
    if not text:
        return ""
    text = text.replace("đ", "d").replace("Đ", "D")
    nfkd = unicodedata.normalize("NFKD", text)
    return "".join(c for c in nfkd if not unicodedata.combining(c))


def slugify(text: str, max_len: int = 64) -> str:
    clean = strip_vietnamese_accents(text).lower()
    clean = re.sub(r"[^a-z0-9]+", "_", clean).strip("_")
    return (clean[:max_len] or "item").strip("_")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def parse_date_flexible(value: str | date | datetime | None) -> date | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    raw = str(value).strip()
    if not raw:
        return None
    # ISO timestamp or ISO date
    iso_match = re.match(r"^(\d{4})-(\d{1,2})-(\d{1,2})", raw)
    if iso_match:
        try:
            return date(int(iso_match.group(1)), int(iso_match.group(2)), int(iso_match.group(3)))
        except ValueError:
            pass
    # Vietnamese DD/MM/YYYY or DD-MM-YYYY
    vn_match = re.match(r"^(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{4})$", raw)
    if vn_match:
        try:
            return date(int(vn_match.group(3)), int(vn_match.group(2)), int(vn_match.group(1)))
        except ValueError:
            pass
    # YYYY/MM or MM/YYYY -> day 1
    ym_match = re.match(r"^(\d{4})[/\-.](\d{1,2})$", raw)
    if ym_match:
        try:
            return date(int(ym_match.group(1)), int(ym_match.group(2)), 1)
        except ValueError:
            pass
    my_match = re.match(r"^(\d{1,2})[/\-.](\d{4})$", raw)
    if my_match:
        try:
            return date(int(my_match.group(2)), int(my_match.group(1)), 1)
        except ValueError:
            pass
    return None


def compute_elapsed_duration(
    anchor_date: str | date | datetime | None,
    ref_date: date | None = None,
) -> dict:
    """Tính chính xác 'đã như thế bao lâu?' (năm, tháng, ngày) bằng Python — không để LLM tự nhẩm."""
    start = parse_date_flexible(anchor_date)
    if start is None:
        return {
            "anchor_date": None,
            "total_days": None,
            "years": 0,
            "months": 0,
            "days": 0,
            "is_future": False,
            "human_vi": "Chưa rõ mốc thời gian",
        }
    today = ref_date or today_local()
    is_future = start > today
    d1, d2 = (today, start) if is_future else (start, today)
    total_days = (d2 - d1).days

    years = d2.year - d1.year
    months = d2.month - d1.month
    days = d2.day - d1.day

    if days < 0:
        # Borrow days from previous month of d2
        first_of_d2_month = d2.replace(day=1)
        last_prev_month = first_of_d2_month - timedelta(days=1)
        days += last_prev_month.day
        months -= 1
    if months < 0:
        months += 12
        years -= 1

    parts: list[str] = []
    if years > 0:
        parts.append(f"{years} năm")
    if months > 0:
        parts.append(f"{months} tháng")
    if days > 0 or not parts:
        parts.append(f"{days} ngày")

    if total_days == 0:
        human = "Hôm nay (0 ngày)"
    elif is_future:
        human = f"Còn {' '.join(parts)} nữa ({total_days} ngày)"
    else:
        human = f"Đã được {' '.join(parts)} ({total_days} ngày)"

    return {
        "anchor_date": start.isoformat(),
        "total_days": -total_days if is_future else total_days,
        "years": years,
        "months": months,
        "days": days,
        "is_future": is_future,
        "human_vi": human,
    }


def add_months(base: date, months: int) -> date:
    month_index = base.month - 1 + months
    year = base.year + month_index // 12
    month = month_index % 12 + 1
    # Clamp day to last day of target month
    next_month = date(year + (month // 12), (month % 12) + 1, 1)
    max_day = (next_month - timedelta(days=1)).day
    return date(year, month, min(base.day, max_day))


def next_occurrence_for_event(
    event_date_str: str,
    calendar_type: str = "solar",
    recurrence: str = "none",
    ref_date: date | None = None,
    is_leap_month: bool = False,
) -> date | None:
    """Tính ngày Dương lịch kế tiếp của một sự kiện (hỗ trợ Dương lịch và Âm lịch Việt Nam UTC+7 kèm tháng nhuận)."""
    today = ref_date or today_local()
    parsed = parse_date_flexible(event_date_str)
    if parsed is None:
        return None

    if calendar_type == "lunar":
        # event_date lưu theo YYYY-MM-DD (ngày/tháng âm lịch), không lưu cứng ngày Dương tương ứng
        if recurrence == "yearly":
            for yr in (today.year - 1, today.year, today.year + 1):
                try:
                    solar = lunar_to_solar_vn(parsed.day, parsed.month, yr, is_leap_month=is_leap_month, tz=7.0)
                    if solar >= today:
                        return solar
                except Exception:
                    continue
            return None
        try:
            return lunar_to_solar_vn(parsed.day, parsed.month, parsed.year, is_leap_month=is_leap_month, tz=7.0)
        except Exception:
            return parsed

    # Solar calendar
    if recurrence == "yearly":
        for yr in (today.year, today.year + 1):
            try:
                candidate = date(yr, parsed.month, parsed.day)
            except ValueError:
                # 29/02 on non-leap year -> 28/02
                candidate = date(yr, parsed.month, 28)
            if candidate >= today:
                return candidate
    elif recurrence == "monthly":
        for delta in range(0, 14):
            cand = add_months(date(today.year, today.month, min(parsed.day, 28)), delta)
            try:
                cand = cand.replace(day=parsed.day)
            except ValueError:
                pass
            if cand >= today:
                return cand
    return parsed


VN_WEEKDAYS = [
    "Thứ Hai",
    "Thứ Ba",
    "Thứ Tư",
    "Thứ Năm",
    "Thứ Sáu",
    "Thứ Bảy",
    "Chủ Nhật",
]

VN_WEEKDAY_SHORT = ["T2", "T3", "T4", "T5", "T6", "T7", "CN"]


def format_vietnamese_date_with_weekday(d: date) -> str:
    return f"{VN_WEEKDAYS[d.weekday()]}, ngày {d.strftime('%d/%m/%Y')}"


def resolve_relative_weekday_query(question: str, ref_date: date | None = None) -> dict | None:
    """
    Nhận diện câu hỏi về thứ trong tuần (VD: 'thứ 3 tuần sau', 'thứ 5 tuần này', 'ngày mai', 'hôm nay')
    và trả về chính xác ngày Dương lịch + các bí danh thứ để đối chiếu với thời khóa biểu.
    """
    today = ref_date or today_local()
    norm = strip_vietnamese_accents(question.lower())

    if "ngay mai" in norm or "mai toi" in norm or "mai hoc" in norm:
        target = today + timedelta(days=1)
        wd = target.weekday()
        return {
            "target_date": target.isoformat(),
            "weekday_index": wd,
            "weekday_name": VN_WEEKDAYS[wd],
            "weekday_short": VN_WEEKDAY_SHORT[wd],
            "human": format_vietnamese_date_with_weekday(target),
        }

    if "hom nay" in norm:
        wd = today.weekday()
        return {
            "target_date": today.isoformat(),
            "weekday_index": wd,
            "weekday_name": VN_WEEKDAYS[wd],
            "weekday_short": VN_WEEKDAY_SHORT[wd],
            "human": format_vietnamese_date_with_weekday(today),
        }

    weekday_patterns: list[tuple[int, str]] = [
        (0, r"\b(?:thu\s*2|thu\s*hai|t2)\b"),
        (1, r"\b(?:thu\s*3|thu\s*ba|t3)\b"),
        (2, r"\b(?:thu\s*4|thu\s*tu|t4)\b"),
        (3, r"\b(?:thu\s*5|thu\s*nam|t5)\b"),
        (4, r"\b(?:thu\s*6|thu\s*sau|t6)\b"),
        (5, r"\b(?:thu\s*7|thu\s*bay|t7)\b"),
        (6, r"\b(?:chu\s*nhat|cn)\b"),
    ]

    matched_wd: int | None = None
    for idx, pat in weekday_patterns:
        if re.search(pat, norm):
            matched_wd = idx
            break

    if matched_wd is None:
        return None

    monday_this_week = today - timedelta(days=today.weekday())
    if any(k in norm for k in ["tuan sau", "tuan toi", "tuan ke"]):
        target = monday_this_week + timedelta(days=7 + matched_wd)
    elif "tuan truoc" in norm:
        target = monday_this_week + timedelta(days=-7 + matched_wd)
    elif "tuan nay" in norm:
        target = monday_this_week + timedelta(days=matched_wd)
    else:
        delta = (matched_wd - today.weekday()) % 7
        target = today + timedelta(days=delta)

    return {
        "target_date": target.isoformat(),
        "weekday_index": matched_wd,
        "weekday_name": VN_WEEKDAYS[matched_wd],
        "weekday_short": VN_WEEKDAY_SHORT[matched_wd],
        "human": format_vietnamese_date_with_weekday(target),
    }


def build_upcoming_calendar_reference(ref_date: date | None = None, days: int = 14) -> str:
    today = ref_date or today_local()
    lines = [f"- Hôm nay: {format_vietnamese_date_with_weekday(today)} ({today.isoformat()})"]
    for i in range(1, days + 1):
        d = today + timedelta(days=i)
        lines.append(f"- +{i} ngày: {format_vietnamese_date_with_weekday(d)} ({d.isoformat()})")
    return "\n".join(lines)
