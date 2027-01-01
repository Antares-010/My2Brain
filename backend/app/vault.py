from __future__ import annotations

import os
import shutil
import stat
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml

from .config import AppConfig
from .utils import now_local, slugify

READONLY_BANNER = (
    "> [!WARNING] Bản xuất CHỈ ĐỌC (Read-Only Mirror) từ My2Brain — SQLite là nguồn chân lý duy nhất (SSOT).\n"
    "> Mọi chỉnh sửa trực tiếp trong Obsidian sẽ bị ghi đè. Hãy thêm/sửa/xóa qua Web App My2Brain."
)


def _make_writable(path: Path) -> None:
    if path.exists():
        try:
            mode = path.stat().st_mode
            os.chmod(path, mode | stat.S_IWUSR | stat.S_IRUSR)
        except Exception:
            pass


def _make_readonly(path: Path) -> None:
    if path.exists():
        try:
            os.chmod(path, stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH)  # 0o444
        except Exception:
            pass


class VaultManager:
    """
    Quản lý Raw Archive bất biến + Markdown Vault Read-Only (Hướng A — SQLite SSOT).
    Thư mục 02_Vault/ được gắn quyền chỉ đọc (0444) để xem trên Obsidian & sao lưu an toàn,
    tránh xung đột dữ liệu 2 chiều.
    """

    def __init__(self, cfg: AppConfig) -> None:
        self.cfg = cfg

    def save_raw_file(
        self,
        data: bytes,
        original_filename: str,
        sha256_hex: str,
        ingested_at_iso: str | None = None,
    ) -> str:
        """Lưu bản gốc bất biến vào 01_Raw_Archive/YYYY/MM/<short_hash>_<safe_name>."""
        dt = now_local(self.cfg.settings.timezone)
        if ingested_at_iso:
            try:
                dt = datetime.fromisoformat(ingested_at_iso)
            except Exception:
                pass
        subdir = self.cfg.raw_archive_dir / f"{dt.year:04d}" / f"{dt.month:02d}"
        subdir.mkdir(parents=True, exist_ok=True)
        orig = Path(original_filename or "file.bin")
        ext = orig.suffix.lower()[:12]
        stem = slugify(orig.stem, max_len=48)
        target = subdir / f"{sha256_hex[:10]}_{stem}{ext}"
        if not target.exists():
            target.write_bytes(data)
        return str(target.relative_to(self.cfg.data_dir))

    def resolve_data_path(self, rel_path: str | None) -> Path | None:
        if not rel_path:
            return None
        candidate = (self.cfg.data_dir / rel_path).resolve()
        try:
            candidate.relative_to(self.cfg.data_dir.resolve())
        except ValueError:
            return None
        return candidate

    def write_markdown_note(self, doc: dict[str, Any]) -> str:
        """Tạo/cập nhật file Markdown Read-Only (0444) chuẩn Obsidian từ SQLite SSOT."""
        domain_slug = slugify(doc.get("primary_domain") or "05_knowledge")
        domain_dir = self.cfg.vault_dir / domain_slug
        domain_dir.mkdir(parents=True, exist_ok=True)

        old_md = doc.get("markdown_path")
        new_filename = f"{doc['id']}_{slugify(doc.get('title') or 'note', max_len=42)}.md"
        target_path = domain_dir / new_filename
        new_rel = str(target_path.relative_to(self.cfg.data_dir))

        if old_md and old_md != new_rel:
            self.delete_file_safe(old_md)

        frontmatter = {
            "id": doc["id"],
            "title": doc.get("title", ""),
            "primary_domain": doc.get("primary_domain", ""),
            "secondary_domains": doc.get("secondary_domains", []),
            "tags": doc.get("tags", []),
            "sensitivity": doc.get("sensitivity", "normal"),
            "status": doc.get("status", "active"),
            "read_only_mirror": True,
            "ssot": "sqlite",
            "confidence": doc.get("confidence", 1.0),
            "source_channel": doc.get("source_channel", "web"),
            "source_file": doc.get("raw_file_path") or "",
            "ingested_at": doc.get("ingested_at", ""),
            "source_created_at": doc.get("source_created_at") or "",
            "effective_date": doc.get("effective_date") or "",
            "updated_at": doc.get("updated_at", ""),
        }
        yaml_str = yaml.safe_dump(frontmatter, allow_unicode=True, sort_keys=False).strip()

        sections: list[str] = [
            f"---\n{yaml_str}\n---",
            READONLY_BANNER,
            f"# {doc.get('title', 'Ghi chú')}",
        ]
        if doc.get("summary"):
            sections.append(f"## Tóm tắt\n{doc['summary']}")

        entities_lines: list[str] = []
        for ev in doc.get("date_events", []):
            if ev.get("calendar_type") == "lunar":
                leap_txt = " tháng nhuận" if ev.get("is_leap_month") else ""
                cal_label = f"Âm lịch VN UTC+7{leap_txt}"
            else:
                cal_label = "Dương lịch"
            entities_lines.append(
                f"- **Sự kiện/Ngày ({cal_label})**: {ev.get('title')} — `{ev.get('event_date')}` (lặp: {ev.get('recurrence', 'none')})"
            )
        for aw in doc.get("asset_warranties", []):
            entities_lines.append(
                f"- **Tài sản/Bảo hành**: {aw.get('item_name')} | Mua: `{aw.get('purchase_date') or '—'}` | Hết hạn: `{aw.get('expiry_date') or '—'}` | Nơi mua: {aw.get('vendor') or '—'}"
            )
        for tg in doc.get("tasks_goals", []):
            entities_lines.append(
                f"- **Công việc/Mục tiêu** [{tg.get('status', 'todo')}]: {tg.get('title')} (Năm: {tg.get('target_year') or '—'}, Hạn: `{tg.get('due_date') or '—'}`)"
            )
        for pf in doc.get("preferences", []):
            entities_lines.append(
                f"- **Sở thích/Ghi nhận ({pf.get('person_name', 'Bản thân')})**: [{pf.get('sentiment', 'like')}] {pf.get('detail')}"
            )

        if entities_lines:
            sections.append("## Thực thể đã trích xuất\n" + "\n".join(entities_lines))

        content_text = (doc.get("content") or "").strip()
        if content_text:
            sections.append(f"## Nội dung đầy đủ\n{content_text}")

        _make_writable(target_path)
        target_path.write_text("\n\n".join(sections) + "\n", encoding="utf-8")
        _make_readonly(target_path)
        return new_rel

    def move_markdown_to_trash(self, rel_path: str | None) -> str | None:
        if not rel_path:
            return None
        full = self.resolve_data_path(rel_path)
        if not full or not full.exists():
            return rel_path
        self.cfg.trash_dir.mkdir(parents=True, exist_ok=True)
        dest = self.cfg.trash_dir / full.name
        _make_writable(full)
        _make_writable(dest)
        shutil.move(str(full), str(dest))
        return str(dest.relative_to(self.cfg.data_dir))

    def delete_file_safe(self, rel_path: str | None) -> bool:
        """Xóa an toàn 1 file (tự gỡ quyền read-only trước khi xóa). Trả về True nếu file đã không còn trên đĩa."""
        if not rel_path:
            return True
        p = self.resolve_data_path(rel_path)
        if not p or not p.exists():
            return True
        try:
            _make_writable(p)
            p.unlink()
            return not p.exists()
        except Exception:
            return False

    def rebuild_readonly_vault(self, active_docs: list[dict[str, Any]]) -> dict[str, Any]:
        """Xây dựng lại toàn bộ 02_Vault/ (Read-Only Mirror) sạch sẽ từ SQLite SSOT."""
        removed_stale = 0
        for md_file in self.cfg.vault_dir.rglob("*.md"):
            try:
                _make_writable(md_file)
                md_file.unlink()
                removed_stale += 1
            except Exception:
                pass

        written_paths: dict[str, str] = {}
        for doc in active_docs:
            rel = self.write_markdown_note(doc)
            written_paths[doc["id"]] = rel
        return {"rebuilt_count": len(written_paths), "removed_stale": removed_stale, "paths": written_paths}

    def sync_taxonomy_yaml(self, domains: list[dict[str, Any]]) -> None:
        """Đồng bộ danh sách miền ra file config/taxonomy.yaml dễ đọc."""
        payload = {
            "version": 1,
            "ssot": "sqlite",
            "vault_mode": "read_only_mirror",
            "updated_at": now_local(self.cfg.settings.timezone).isoformat(timespec="seconds"),
            "domains": [
                {
                    "slug": d["slug"],
                    "name": d["name"],
                    "default_sensitivity": d["default_sensitivity"],
                    "ai_description": d["ai_description"],
                    "examples": d.get("examples", []),
                    "preferred_entities": d.get("preferred_entities", []),
                    "is_system": bool(d.get("is_system", False)),
                }
                for d in domains
            ],
        }
        self.cfg.taxonomy_path.write_text(
            yaml.safe_dump(payload, allow_unicode=True, sort_keys=False),
            encoding="utf-8",
        )
        for d in domains:
            (self.cfg.vault_dir / slugify(d["slug"])).mkdir(parents=True, exist_ok=True)
