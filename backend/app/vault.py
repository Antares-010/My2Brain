from __future__ import annotations

import shutil
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml

from .config import AppConfig
from .utils import now_local, slugify


class VaultManager:
    """Quản lý Raw Archive bất biến + Markdown Vault (tương thích Obsidian) + taxonomy.yaml."""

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
        """Tạo/cập nhật file Markdown chuẩn Obsidian (YAML frontmatter + nội dung + thực thể)."""
        domain_slug = slugify(doc.get("primary_domain") or "05_knowledge")
        domain_dir = self.cfg.vault_dir / domain_slug
        domain_dir.mkdir(parents=True, exist_ok=True)

        # Xóa file markdown cũ nếu đổi miền hoặc đổi đường dẫn
        old_md = doc.get("markdown_path")
        new_filename = f"{doc['id']}_{slugify(doc.get('title') or 'note', max_len=42)}.md"
        target_path = domain_dir / new_filename
        new_rel = str(target_path.relative_to(self.cfg.data_dir))

        if old_md and old_md != new_rel:
            old_full = self.resolve_data_path(old_md)
            if old_full and old_full.exists():
                try:
                    old_full.unlink()
                except Exception:
                    pass

        frontmatter = {
            "id": doc["id"],
            "title": doc.get("title", ""),
            "primary_domain": doc.get("primary_domain", ""),
            "secondary_domains": doc.get("secondary_domains", []),
            "tags": doc.get("tags", []),
            "sensitivity": doc.get("sensitivity", "normal"),
            "status": doc.get("status", "active"),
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
            f"# {doc.get('title', 'Ghi chú')}",
        ]
        if doc.get("summary"):
            sections.append(f"## Tóm tắt\n{doc['summary']}")

        entities_lines: list[str] = []
        for ev in doc.get("date_events", []):
            cal_label = "Âm lịch" if ev.get("calendar_type") == "lunar" else "Dương lịch"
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

        target_path.write_text("\n\n".join(sections) + "\n", encoding="utf-8")
        return new_rel

    def move_markdown_to_trash(self, rel_path: str | None) -> str | None:
        if not rel_path:
            return None
        full = self.resolve_data_path(rel_path)
        if not full or not full.exists():
            return rel_path
        self.cfg.trash_dir.mkdir(parents=True, exist_ok=True)
        dest = self.cfg.trash_dir / full.name
        shutil.move(str(full), str(dest))
        return str(dest.relative_to(self.cfg.data_dir))

    def delete_files_permanently(
        self,
        markdown_path: str | None,
        raw_file_path: str | None,
        delete_raw: bool = True,
    ) -> None:
        if markdown_path:
            p = self.resolve_data_path(markdown_path)
            if p and p.exists():
                try:
                    p.unlink()
                except Exception:
                    pass
        if delete_raw and raw_file_path:
            p = self.resolve_data_path(raw_file_path)
            if p and p.exists():
                try:
                    p.unlink()
                except Exception:
                    pass

    def sync_taxonomy_yaml(self, domains: list[dict[str, Any]]) -> None:
        """Đồng bộ danh sách miền ra file config/taxonomy.yaml dễ đọc."""
        payload = {
            "version": 1,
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
        # Đảm bảo mỗi miền đều có thư mục trong 02_Vault/
        for d in domains:
            (self.cfg.vault_dir / slugify(d["slug"])).mkdir(parents=True, exist_ok=True)
