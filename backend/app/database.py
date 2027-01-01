from __future__ import annotations

import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import date, timedelta
from typing import Any, Iterator

from .config import AppConfig
from .embeddings import cosine_similarity, embedder, pack_vector, unpack_vector
from .utils import (
    add_months,
    compute_elapsed_duration,
    next_occurrence_for_event,
    now_iso,
    parse_date_flexible,
    slugify,
    strip_vietnamese_accents,
    today_local,
)
from .vault import VaultManager

DEFAULT_DOMAINS: list[dict[str, Any]] = [
    {
        "slug": "01_profile",
        "name": "Bản thân & Sở thích",
        "ai_description": "Sở thích cá nhân, gu ăn uống, âm nhạc, phim ảnh, sách, size quần áo, thói quen, dị ứng, mục tiêu sống và nguyên tắc cá nhân.",
        "examples": ["Mình thích cà phê sữa đá ít ngọt", "Size giày 42, áo size L", "Bắt đầu chạy bộ 5km mỗi sáng từ tháng 3/2026"],
        "default_sensitivity": "normal",
        "preferred_entities": ["preferences", "notes"],
        "icon": "user",
        "color": "#0F766E",
        "is_system": True,
    },
    {
        "slug": "02_dates",
        "name": "Ngày cần nhớ & Hết hạn",
        "ai_description": "Sinh nhật, ngày kỷ niệm, ngày giỗ (cả Dương lịch và Âm lịch), lịch hẹn quan trọng, hạn gia hạn dịch vụ, bảo hiểm, đăng kiểm, giấy tờ sắp hết hạn.",
        "examples": ["Sinh nhật mẹ ngày 15/08 âm lịch hàng năm", "Gia hạn tên miền mybrain.vn ngày 20/11/2027", "Ngày giỗ ông nội 12/04 âm lịch"],
        "default_sensitivity": "normal",
        "preferred_entities": ["date_events"],
        "icon": "calendar",
        "color": "#B45309",
        "is_system": True,
    },
    {
        "slug": "03_assets",
        "name": "Tài sản & Bảo hành",
        "ai_description": "Thiết bị điện tử, đồ gia dụng, xe cộ, hóa đơn mua sắm, phiếu bảo hành, số serial, thời hạn bảo hành, lịch bảo dưỡng sửa chữa.",
        "examples": ["Mua laptop ThinkBook 16 ngày 01/01/2027 bảo hành 24 tháng", "Hóa đơn máy lọc không khí Sharp serial SH88421"],
        "default_sensitivity": "normal",
        "preferred_entities": ["asset_warranties", "date_events"],
        "icon": "shield",
        "color": "#1D4ED8",
        "is_system": True,
    },
    {
        "slug": "04_work",
        "name": "Công việc & Kế hoạch năm",
        "ai_description": "Mục tiêu năm, kế hoạch theo quý/tháng (OKR), danh sách công việc, dự án đang triển khai, biên bản họp, báo cáo công việc.",
        "examples": ["Mục tiêu Q1/2027 hoàn thành chứng chỉ Cloud", "Họp review dự án X với team thứ 5 tuần sau"],
        "default_sensitivity": "normal",
        "preferred_entities": ["tasks_goals", "date_events"],
        "icon": "briefcase",
        "color": "#1B5E4A",
        "is_system": True,
    },
    {
        "slug": "05_knowledge",
        "name": "Tri thức & Ghi chú",
        "ai_description": "Ý tưởng, bài viết tham khảo, tóm tắt sách, kiến thức chuyên môn, hướng dẫn kỹ thuật, công thức nấu ăn, ghi chú học tập.",
        "examples": ["Ghi chú cách tối ưu SQLite FTS5 cho tiếng Việt", "Tóm tắt sách Atomic Habits"],
        "default_sensitivity": "normal",
        "preferred_entities": ["notes"],
        "icon": "book",
        "color": "#4338CA",
        "is_system": True,
    },
    {
        "slug": "06_people",
        "name": "Con người & Mối quan hệ",
        "ai_description": "Thông tin về gia đình, bạn bè, đồng nghiệp, đối tác: sở thích của họ, món quà đã tặng, ghi chú những lần gặp mặt, liên hệ.",
        "examples": ["Anh Minh ở công ty thích uống trà ô long, không ăn cay", "Tặng vợ vòng tay dịp kỷ niệm năm 2026"],
        "default_sensitivity": "normal",
        "preferred_entities": ["preferences", "date_events"],
        "icon": "users",
        "color": "#9333EA",
        "is_system": True,
    },
    {
        "slug": "07_finance_legal",
        "name": "Tài chính & Giấy tờ",
        "ai_description": "Hợp đồng, giấy tờ tùy thân (CCCD, hộ chiếu), thuế, bảo hiểm, tài khoản ngân hàng, khoản vay/cho vay, sao kê và tài liệu nhạy cảm.",
        "examples": ["Hợp đồng thuê nhà hết hạn 30/06/2028", "Số hộ chiếu và ngày hết hạn", "Khoản vay mua xe trả góp"],
        "default_sensitivity": "private",
        "preferred_entities": ["date_events", "notes"],
        "icon": "lock",
        "color": "#9A3412",
        "is_system": True,
    },
    {
        "slug": "08_archive",
        "name": "Lưu trữ (Lịch sử)",
        "ai_description": "Dự án đã hoàn tất, đồ đạc đã bán hoặc bỏ, tài liệu lịch sử cũ không còn hiệu lực hiện tại nhưng muốn giữ để tra cứu lại.",
        "examples": ["Dự án năm 2024 đã kết thúc", "Đã bán chiếc xe máy cũ tháng 05/2025"],
        "default_sensitivity": "normal",
        "preferred_entities": ["notes"],
        "icon": "archive",
        "color": "#475569",
        "is_system": True,
    },
]


class BrainDatabase:
    def __init__(self, cfg: AppConfig, vault: VaultManager) -> None:
        self.cfg = cfg
        self.vault = vault
        self.init_schema()
        self.seed_default_domains()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.cfg.db_path), timeout=30.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA journal_mode = WAL;")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def init_schema(self) -> None:
        with self.connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS domains (
                    slug TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    ai_description TEXT NOT NULL,
                    examples_json TEXT NOT NULL DEFAULT '[]',
                    default_sensitivity TEXT NOT NULL DEFAULT 'normal',
                    preferred_entities_json TEXT NOT NULL DEFAULT '["notes"]',
                    icon TEXT NOT NULL DEFAULT 'folder',
                    color TEXT NOT NULL DEFAULT '#1B5E4A',
                    is_system INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS documents (
                    id TEXT PRIMARY KEY,
                    sha256 TEXT,
                    title TEXT NOT NULL,
                    summary TEXT NOT NULL DEFAULT '',
                    content TEXT NOT NULL DEFAULT '',
                    primary_domain TEXT NOT NULL,
                    secondary_domains_json TEXT NOT NULL DEFAULT '[]',
                    tags_json TEXT NOT NULL DEFAULT '[]',
                    sensitivity TEXT NOT NULL DEFAULT 'normal',
                    status TEXT NOT NULL DEFAULT 'active',
                    confidence REAL NOT NULL DEFAULT 1.0,
                    source_channel TEXT NOT NULL DEFAULT 'web',
                    mime_type TEXT NOT NULL DEFAULT 'text/plain',
                    original_filename TEXT,
                    raw_file_path TEXT,
                    markdown_path TEXT,
                    ingested_at TEXT NOT NULL,
                    source_created_at TEXT,
                    effective_date TEXT,
                    updated_at TEXT NOT NULL,
                    deleted_at TEXT,
                    purge_delete_raw INTEGER NOT NULL DEFAULT 1,
                    FOREIGN KEY (primary_domain) REFERENCES domains(slug) ON UPDATE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_docs_domain ON documents(primary_domain);
                CREATE INDEX IF NOT EXISTS idx_docs_sensitivity ON documents(sensitivity);
                CREATE INDEX IF NOT EXISTS idx_docs_status ON documents(status);
                CREATE INDEX IF NOT EXISTS idx_docs_sha256 ON documents(sha256);

                CREATE VIRTUAL TABLE IF NOT EXISTS documents_fts USING fts5(
                    doc_id UNINDEXED,
                    title,
                    summary,
                    content,
                    tags,
                    normalized_text,
                    tokenize = 'unicode61'
                );

                CREATE TABLE IF NOT EXISTS document_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    doc_id TEXT NOT NULL,
                    action TEXT NOT NULL,
                    change_note TEXT NOT NULL DEFAULT '',
                    snapshot_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (doc_id) REFERENCES documents(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS date_events (
                    id TEXT PRIMARY KEY,
                    doc_id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    event_type TEXT NOT NULL DEFAULT 'reminder',
                    calendar_type TEXT NOT NULL DEFAULT 'solar',
                    event_date TEXT NOT NULL,
                    is_leap_month INTEGER NOT NULL DEFAULT 0,
                    recurrence TEXT NOT NULL DEFAULT 'none',
                    remind_before_days_json TEXT NOT NULL DEFAULT '[7, 1]',
                    notes TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (doc_id) REFERENCES documents(id) ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS idx_events_date ON date_events(event_date);

                CREATE TABLE IF NOT EXISTS asset_warranties (
                    id TEXT PRIMARY KEY,
                    doc_id TEXT NOT NULL,
                    item_name TEXT NOT NULL,
                    brand TEXT NOT NULL DEFAULT '',
                    serial_no TEXT NOT NULL DEFAULT '',
                    vendor TEXT NOT NULL DEFAULT '',
                    purchase_date TEXT,
                    warranty_months INTEGER,
                    expiry_date TEXT,
                    price_vnd REAL,
                    notes TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (doc_id) REFERENCES documents(id) ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS idx_warranties_expiry ON asset_warranties(expiry_date);

                CREATE TABLE IF NOT EXISTS tasks_goals (
                    id TEXT PRIMARY KEY,
                    doc_id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    target_year INTEGER,
                    quarter TEXT,
                    due_date TEXT,
                    status TEXT NOT NULL DEFAULT 'todo',
                    priority TEXT NOT NULL DEFAULT 'medium',
                    project TEXT NOT NULL DEFAULT '',
                    notes TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY (doc_id) REFERENCES documents(id) ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS idx_tasks_year_status ON tasks_goals(target_year, status);

                CREATE TABLE IF NOT EXISTS preferences (
                    id TEXT PRIMARY KEY,
                    doc_id TEXT NOT NULL,
                    person_name TEXT NOT NULL DEFAULT 'Bản thân',
                    category TEXT NOT NULL DEFAULT 'chung',
                    sentiment TEXT NOT NULL DEFAULT 'like',
                    detail TEXT NOT NULL,
                    effective_date TEXT,
                    valid_to TEXT,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (doc_id) REFERENCES documents(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS chunks (
                    id TEXT PRIMARY KEY,
                    doc_id TEXT NOT NULL,
                    chunk_index INTEGER NOT NULL,
                    content TEXT NOT NULL,
                    embed_model TEXT NOT NULL DEFAULT 'local-hash-384',
                    embedding BLOB,
                    FOREIGN KEY (doc_id) REFERENCES documents(id) ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS idx_chunks_doc ON chunks(doc_id);
                """
            )
            # Safe live migrations cho database đã tạo từ trước (0 mất dữ liệu)
            doc_cols = {r["name"] for r in conn.execute("PRAGMA table_info(documents)").fetchall()}
            if "purge_delete_raw" not in doc_cols:
                conn.execute("ALTER TABLE documents ADD COLUMN purge_delete_raw INTEGER NOT NULL DEFAULT 1")
            ev_cols = {r["name"] for r in conn.execute("PRAGMA table_info(date_events)").fetchall()}
            if "is_leap_month" not in ev_cols:
                conn.execute("ALTER TABLE date_events ADD COLUMN is_leap_month INTEGER NOT NULL DEFAULT 0")

    def seed_default_domains(self) -> None:
        ts = now_iso(self.cfg.settings.timezone)
        with self.connect() as conn:
            count = conn.execute("SELECT COUNT(*) FROM domains").fetchone()[0]
            if count == 0:
                for d in DEFAULT_DOMAINS:
                    conn.execute(
                        """
                        INSERT INTO domains (
                            slug, name, ai_description, examples_json,
                            default_sensitivity, preferred_entities_json,
                            icon, color, is_system, created_at, updated_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            d["slug"],
                            d["name"],
                            d["ai_description"],
                            json.dumps(d["examples"], ensure_ascii=False),
                            d["default_sensitivity"],
                            json.dumps(d["preferred_entities"], ensure_ascii=False),
                            d["icon"],
                            d["color"],
                            1 if d["is_system"] else 0,
                            ts,
                            ts,
                        ),
                    )
        self.vault.sync_taxonomy_yaml(self.list_domains())

    # ---------------- DOMAINS CRUD ----------------
    def list_domains(self) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT d.*,
                       (SELECT COUNT(*) FROM documents doc
                        WHERE doc.primary_domain = d.slug AND doc.status NOT IN ('trash', 'pending_purge')) AS doc_count
                FROM domains d
                ORDER BY d.default_sensitivity DESC, d.is_system DESC, d.slug ASC
                """
            ).fetchall()
        return [self._row_to_domain(r) for r in rows]

    def get_domain(self, slug: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute(
                """
                SELECT d.*,
                       (SELECT COUNT(*) FROM documents doc
                        WHERE doc.primary_domain = d.slug AND doc.status NOT IN ('trash', 'pending_purge')) AS doc_count
                FROM domains d WHERE d.slug = ?
                """,
                (slug,),
            ).fetchone()
        return self._row_to_domain(row) if row else None

    def create_domain(self, payload: dict[str, Any]) -> dict[str, Any]:
        slug = slugify(payload.get("slug") or payload["name"], max_len=48)
        if not slug:
            slug = f"domain_{uuid.uuid4().hex[:6]}"
        ts = now_iso(self.cfg.settings.timezone)
        with self.connect() as conn:
            exists = conn.execute("SELECT 1 FROM domains WHERE slug = ?", (slug,)).fetchone()
            if exists:
                slug = f"{slug}_{uuid.uuid4().hex[:4]}"
            conn.execute(
                """
                INSERT INTO domains (
                    slug, name, ai_description, examples_json,
                    default_sensitivity, preferred_entities_json,
                    icon, color, is_system, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?)
                """,
                (
                    slug,
                    payload["name"].strip(),
                    payload["ai_description"].strip(),
                    json.dumps(payload.get("examples", []), ensure_ascii=False),
                    payload.get("default_sensitivity", "normal"),
                    json.dumps(payload.get("preferred_entities", ["notes"]), ensure_ascii=False),
                    payload.get("icon", "lock" if payload.get("default_sensitivity") == "private" else "folder"),
                    payload.get("color", "#9A3412" if payload.get("default_sensitivity") == "private" else "#1B5E4A"),
                    ts,
                    ts,
                ),
            )
        self.vault.sync_taxonomy_yaml(self.list_domains())
        return self.get_domain(slug)  # type: ignore[return-value]

    def update_domain(self, slug: str, patch: dict[str, Any]) -> dict[str, Any] | None:
        current = self.get_domain(slug)
        if not current:
            return None
        ts = now_iso(self.cfg.settings.timezone)
        name = patch.get("name") if patch.get("name") is not None else current["name"]
        ai_desc = patch.get("ai_description") if patch.get("ai_description") is not None else current["ai_description"]
        examples = patch.get("examples") if patch.get("examples") is not None else current["examples"]
        sens = patch.get("default_sensitivity") if patch.get("default_sensitivity") is not None else current["default_sensitivity"]
        pref_ent = patch.get("preferred_entities") if patch.get("preferred_entities") is not None else current["preferred_entities"]
        icon = patch.get("icon") if patch.get("icon") is not None else current["icon"]
        color = patch.get("color") if patch.get("color") is not None else current["color"]

        with self.connect() as conn:
            conn.execute(
                """
                UPDATE domains
                SET name=?, ai_description=?, examples_json=?, default_sensitivity=?,
                    preferred_entities_json=?, icon=?, color=?, updated_at=?
                WHERE slug=?
                """,
                (
                    name.strip(),
                    ai_desc.strip(),
                    json.dumps(examples, ensure_ascii=False),
                    sens,
                    json.dumps(pref_ent, ensure_ascii=False),
                    icon,
                    color,
                    ts,
                    slug,
                ),
            )
            if patch.get("cascade_documents_sensitivity") and patch.get("default_sensitivity"):
                conn.execute(
                    "UPDATE documents SET sensitivity=?, updated_at=? WHERE primary_domain=?",
                    (sens, ts, slug),
                )
        self.vault.sync_taxonomy_yaml(self.list_domains())
        return self.get_domain(slug)

    def delete_domain(self, slug: str, fallback_domain: str = "05_knowledge") -> bool:
        dom = self.get_domain(slug)
        if not dom:
            return False
        if slug == fallback_domain:
            fallback_domain = "08_archive"
        if not self.get_domain(fallback_domain):
            # Pick any remaining domain
            others = [d["slug"] for d in self.list_domains() if d["slug"] != slug]
            if not others:
                return False
            fallback_domain = others[0]
        ts = now_iso(self.cfg.settings.timezone)
        with self.connect() as conn:
            conn.execute(
                "UPDATE documents SET primary_domain=?, updated_at=? WHERE primary_domain=?",
                (fallback_domain, ts, slug),
            )
            conn.execute("DELETE FROM domains WHERE slug=?", (slug,))
        self.vault.sync_taxonomy_yaml(self.list_domains())
        return True

    def _row_to_domain(self, row: sqlite3.Row) -> dict[str, Any]:
        return {
            "slug": row["slug"],
            "name": row["name"],
            "ai_description": row["ai_description"],
            "examples": json.loads(row["examples_json"] or "[]"),
            "default_sensitivity": row["default_sensitivity"],
            "preferred_entities": json.loads(row["preferred_entities_json"] or '["notes"]'),
            "icon": row["icon"],
            "color": row["color"],
            "is_system": bool(row["is_system"]),
            "doc_count": int(row["doc_count"]) if "doc_count" in row.keys() else 0,
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    # ---------------- DOCUMENTS CRUD ----------------
    def find_by_sha256(self, sha256_hex: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT id FROM documents WHERE sha256 = ? AND status NOT IN ('trash', 'pending_purge') LIMIT 1",
                (sha256_hex,),
            ).fetchone()
        return self.get_document(row["id"]) if row else None

    def create_document(
        self,
        *,
        title: str,
        summary: str,
        content: str,
        primary_domain: str,
        secondary_domains: list[str] | None = None,
        tags: list[str] | None = None,
        sensitivity: str | None = None,
        status: str = "active",
        confidence: float = 1.0,
        source_channel: str = "web",
        mime_type: str = "text/plain",
        original_filename: str | None = None,
        raw_file_path: str | None = None,
        sha256_hex: str | None = None,
        ingested_at: str | None = None,
        source_created_at: str | None = None,
        effective_date: str | None = None,
        entities: dict[str, list[dict[str, Any]]] | None = None,
    ) -> dict[str, Any]:
        domain = self.get_domain(primary_domain)
        if not domain:
            primary_domain = "05_knowledge"
            domain = self.get_domain(primary_domain)
        # Nếu miền thuộc Private, tự động kế thừa Private 🔒 trừ khi user đã tường minh chọn khác
        eff_sensitivity = sensitivity or (domain["default_sensitivity"] if domain else "normal")

        ts = ingested_at or now_iso(self.cfg.settings.timezone)
        parsed_eff = parse_date_flexible(effective_date)
        eff_date_str = parsed_eff.isoformat() if parsed_eff else ts[:10]
        doc_id = f"doc_{ts[:10].replace('-', '')}_{uuid.uuid4().hex[:8]}"

        sec_domains = [s for s in (secondary_domains or []) if s != primary_domain]
        clean_tags = sorted({t.strip().lower() for t in (tags or []) if t and t.strip()})

        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO documents (
                    id, sha256, title, summary, content,
                    primary_domain, secondary_domains_json, tags_json,
                    sensitivity, status, confidence, source_channel,
                    mime_type, original_filename, raw_file_path, markdown_path,
                    ingested_at, source_created_at, effective_date, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    doc_id,
                    sha256_hex,
                    title.strip() or "Ghi chú không tiêu đề",
                    summary.strip(),
                    content,
                    primary_domain,
                    json.dumps(sec_domains, ensure_ascii=False),
                    json.dumps(clean_tags, ensure_ascii=False),
                    eff_sensitivity,
                    status,
                    float(confidence),
                    source_channel,
                    mime_type,
                    original_filename,
                    raw_file_path,
                    None,
                    ts,
                    source_created_at,
                    eff_date_str,
                    ts,
                ),
            )
            self._replace_entities(conn, doc_id, entities or {}, ts, eff_date_str)
            self._record_history(
                conn,
                doc_id,
                action="created",
                change_note=f"Tạo mới qua {source_channel} (vùng {eff_sensitivity})",
                snapshot={"title": title, "primary_domain": primary_domain, "sensitivity": eff_sensitivity, "effective_date": eff_date_str},
                ts=ts,
            )
            self._reindex_document_fts_and_chunks(conn, doc_id)

        full_doc = self.get_document(doc_id)
        assert full_doc is not None
        md_rel = self.vault.write_markdown_note(full_doc)
        with self.connect() as conn:
            conn.execute("UPDATE documents SET markdown_path=? WHERE id=?", (md_rel, doc_id))
        return self.get_document(doc_id)  # type: ignore[return-value]

    def update_document(self, doc_id: str, patch: dict[str, Any]) -> dict[str, Any] | None:
        existing = self.get_document(doc_id)
        if not existing:
            return None
        ts = now_iso(self.cfg.settings.timezone)

        title = patch["title"].strip() if patch.get("title") is not None else existing["title"]
        summary = patch["summary"].strip() if patch.get("summary") is not None else existing["summary"]
        content = patch["content"] if patch.get("content") is not None else existing["content"]
        primary_domain = patch["primary_domain"] if patch.get("primary_domain") is not None else existing["primary_domain"]
        if not self.get_domain(primary_domain):
            primary_domain = existing["primary_domain"]
        secondary_domains = (
            patch["secondary_domains"] if patch.get("secondary_domains") is not None else existing["secondary_domains"]
        )
        tags = (
            sorted({t.strip().lower() for t in patch["tags"] if t and t.strip()})
            if patch.get("tags") is not None
            else existing["tags"]
        )
        sensitivity = patch["sensitivity"] if patch.get("sensitivity") is not None else existing["sensitivity"]
        status = patch["status"] if patch.get("status") is not None else existing["status"]
        eff_date_raw = patch["effective_date"] if patch.get("effective_date") is not None else existing["effective_date"]
        parsed_eff = parse_date_flexible(eff_date_raw)
        effective_date = parsed_eff.isoformat() if parsed_eff else existing["effective_date"]

        changes: list[str] = []
        if title != existing["title"]:
            changes.append("tiêu đề")
        if primary_domain != existing["primary_domain"]:
            changes.append(f"miền ({existing['primary_domain']} -> {primary_domain})")
        if sensitivity != existing["sensitivity"]:
            changes.append(f"vùng ({existing['sensitivity']} -> {sensitivity})")
        if content != existing["content"] or summary != existing["summary"]:
            changes.append("nội dung")
        if effective_date != existing["effective_date"]:
            changes.append(f"mốc ngày ({existing['effective_date']} -> {effective_date})")
        if status != existing["status"]:
            changes.append(f"trạng thái ({existing['status']} -> {status})")

        change_note = patch.get("change_note") or (
            "Cập nhật: " + ", ".join(changes) if changes else "Cập nhật thông tin"
        )

        with self.connect() as conn:
            conn.execute(
                """
                UPDATE documents
                SET title=?, summary=?, content=?, primary_domain=?,
                    secondary_domains_json=?, tags_json=?, sensitivity=?,
                    status=?, effective_date=?, updated_at=?,
                    deleted_at = CASE WHEN ? = 'trash' THEN COALESCE(deleted_at, ?) ELSE NULL END
                WHERE id=?
                """,
                (
                    title,
                    summary,
                    content,
                    primary_domain,
                    json.dumps(secondary_domains, ensure_ascii=False),
                    json.dumps(tags, ensure_ascii=False),
                    sensitivity,
                    status,
                    effective_date,
                    ts,
                    status,
                    ts,
                    doc_id,
                ),
            )
            has_entity_patch = any(
                patch.get(k) is not None
                for k in ("date_events", "asset_warranties", "tasks_goals", "preferences")
            )
            if has_entity_patch:
                ent_bundle = {
                    "date_events": patch["date_events"] if patch.get("date_events") is not None else existing["date_events"],
                    "asset_warranties": patch["asset_warranties"] if patch.get("asset_warranties") is not None else existing["asset_warranties"],
                    "tasks_goals": patch["tasks_goals"] if patch.get("tasks_goals") is not None else existing["tasks_goals"],
                    "preferences": patch["preferences"] if patch.get("preferences") is not None else existing["preferences"],
                }
                self._replace_entities(conn, doc_id, ent_bundle, ts, effective_date)

            self._record_history(
                conn,
                doc_id,
                action="updated",
                change_note=change_note,
                snapshot={
                    "title": title,
                    "primary_domain": primary_domain,
                    "sensitivity": sensitivity,
                    "effective_date": effective_date,
                    "status": status,
                },
                ts=ts,
            )
            self._reindex_document_fts_and_chunks(conn, doc_id)

        updated = self.get_document(doc_id)
        assert updated is not None
        if updated["status"] != "trash":
            md_rel = self.vault.write_markdown_note(updated)
            if md_rel != updated.get("markdown_path"):
                with self.connect() as conn:
                    conn.execute("UPDATE documents SET markdown_path=? WHERE id=?", (md_rel, doc_id))
                updated["markdown_path"] = md_rel
        return updated

    def soft_delete_document(self, doc_id: str) -> dict[str, Any] | None:
        doc = self.get_document(doc_id)
        if not doc:
            return None
        ts = now_iso(self.cfg.settings.timezone)
        trashed_md = self.vault.move_markdown_to_trash(doc.get("markdown_path"))
        with self.connect() as conn:
            conn.execute(
                "UPDATE documents SET status='trash', deleted_at=?, updated_at=?, markdown_path=? WHERE id=?",
                (ts, ts, trashed_md, doc_id),
            )
            conn.execute("DELETE FROM documents_fts WHERE doc_id=?", (doc_id,))
            self._record_history(conn, doc_id, "trashed", "Chuyển vào thùng rác", {"status": "trash"}, ts)
        return self.get_document(doc_id)

    def restore_document(self, doc_id: str) -> dict[str, Any] | None:
        doc = self.get_document(doc_id)
        if not doc:
            return None
        ts = now_iso(self.cfg.settings.timezone)
        with self.connect() as conn:
            conn.execute(
                "UPDATE documents SET status='active', deleted_at=NULL, updated_at=? WHERE id=?",
                (ts, doc_id),
            )
            self._record_history(conn, doc_id, "restored", "Khôi phục từ thùng rác", {"status": "active"}, ts)
            self._reindex_document_fts_and_chunks(conn, doc_id)
        restored = self.get_document(doc_id)
        assert restored is not None
        md_rel = self.vault.write_markdown_note(restored)
        with self.connect() as conn:
            conn.execute("UPDATE documents SET markdown_path=? WHERE id=?", (md_rel, doc_id))
        return self.get_document(doc_id)

    def request_purge_document(self, doc_id: str, delete_raw_file: bool = True) -> bool:
        """
        Đánh dấu PENDING_PURGE an toàn (chống dữ liệu ma / Partial Failure):
        1. Ngay trong 1 transaction SQLite: ẩn hoàn toàn bản ghi, xóa FTS5 + Vector chunks + thực thể con
           để AI và Dashboard không bao giờ truy vấn ra nữa.
        2. Background Purge Worker sẽ dọn sạch từng file đĩa (Raw -> Markdown) rồi mới DELETE dòng documents.
        """
        ts = now_iso(self.cfg.settings.timezone)
        with self.connect() as conn:
            row = conn.execute("SELECT id FROM documents WHERE id=?", (doc_id,)).fetchone()
            if not row:
                return False
            conn.execute(
                "UPDATE documents SET status='pending_purge', purge_delete_raw=?, updated_at=? WHERE id=?",
                (1 if delete_raw_file else 0, ts, doc_id),
            )
            conn.execute("DELETE FROM documents_fts WHERE doc_id=?", (doc_id,))
            conn.execute("DELETE FROM chunks WHERE doc_id=?", (doc_id,))
            conn.execute("DELETE FROM date_events WHERE doc_id=?", (doc_id,))
            conn.execute("DELETE FROM asset_warranties WHERE doc_id=?", (doc_id,))
            conn.execute("DELETE FROM tasks_goals WHERE doc_id=?", (doc_id,))
            conn.execute("DELETE FROM preferences WHERE doc_id=?", (doc_id,))
        return True

    def process_pending_purges(self) -> dict[str, int]:
        """
        Worker chạy nền dọn tuần tự các mục PENDING_PURGE:
        File gốc (nếu không còn mục nào dùng chung) -> Markdown Vault -> chỉ khi sạch đĩa mới DELETE SQLite.
        Nếu lỗi khóa file (file lock), giữ lại trạng thái pending_purge để tự retry ở chu kỳ sau.
        """
        purged = 0
        retrying = 0
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT id, raw_file_path, markdown_path, purge_delete_raw FROM documents WHERE status='pending_purge'"
            ).fetchall()

        for r in rows:
            doc_id = r["id"]
            raw_path = r["raw_file_path"]
            md_path = r["markdown_path"]
            should_del_raw = bool(r["purge_delete_raw"])

            # 1. Xóa file gốc trước (kiểm tra không còn doc nào khác tham chiếu cùng raw_file_path)
            raw_ok = True
            if should_del_raw and raw_path:
                with self.connect() as conn:
                    shared_cnt = conn.execute(
                        "SELECT COUNT(*) FROM documents WHERE raw_file_path=? AND id != ? AND status != 'pending_purge'",
                        (raw_path, doc_id),
                    ).fetchone()[0]
                if shared_cnt == 0:
                    raw_ok = self.vault.delete_file_safe(raw_path)

            # 2. Xóa file Markdown trong Vault/Trash
            md_ok = self.vault.delete_file_safe(md_path)

            # 3. Chỉ khi xóa sạch đĩa mới DELETE khỏi bảng documents (đảm bảo không bao giờ để lại file mồ côi)
            if raw_ok and md_ok:
                with self.connect() as conn:
                    conn.execute("DELETE FROM documents_fts WHERE doc_id=?", (doc_id,))
                    conn.execute("DELETE FROM documents WHERE id=? AND status='pending_purge'", (doc_id,))
                purged += 1
            else:
                retrying += 1

        return {"purged": purged, "retrying": retrying}

    def purge_document(self, doc_id: str, delete_raw_file: bool = True, run_worker_now: bool = False) -> bool:
        """API xóa vĩnh viễn: chuyển sang PENDING_PURGE an toàn (có thể chạy worker ngay khi test)."""
        ok = self.request_purge_document(doc_id, delete_raw_file=delete_raw_file)
        if ok and run_worker_now:
            self.process_pending_purges()
        return ok

    def rebuild_readonly_vault(self) -> dict[str, Any]:
        """Tái tạo lại toàn bộ thư mục 02_Vault/ (Read-Only Mirror) từ SQLite SSOT."""
        docs = self.list_documents(limit=5000)
        res = self.vault.rebuild_readonly_vault(docs)
        with self.connect() as conn:
            for doc_id, rel_path in res["paths"].items():
                conn.execute("UPDATE documents SET markdown_path=? WHERE id=?", (rel_path, doc_id))
        return {"rebuilt_count": res["rebuilt_count"], "removed_stale": res["removed_stale"]}

    def get_document(self, doc_id: str, include_pending_purge: bool = False) -> dict[str, Any] | None:
        with self.connect() as conn:
            if include_pending_purge:
                row = conn.execute("SELECT * FROM documents WHERE id = ?", (doc_id,)).fetchone()
            else:
                row = conn.execute(
                    "SELECT * FROM documents WHERE id = ? AND status != 'pending_purge'",
                    (doc_id,),
                ).fetchone()
            if not row:
                return None
            return self._hydrate_document(conn, row, include_history=True)

    def list_documents(
        self,
        *,
        domain: str | None = None,
        sensitivity: str | None = None,
        status: str | None = None,
        tag: str | None = None,
        search: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []

        if status:
            clauses.append("status = ?")
            params.append(status)
        else:
            clauses.append("status NOT IN ('trash', 'pending_purge')")

        if domain:
            clauses.append("(primary_domain = ? OR secondary_domains_json LIKE ?)")
            params.extend([domain, f'%"{domain}"%'])
        if sensitivity in ("normal", "private"):
            clauses.append("sensitivity = ?")
            params.append(sensitivity)
        if tag:
            clauses.append("tags_json LIKE ?")
            params.append(f'%"{tag.lower()}"%')
        if search and search.strip():
            norm_q = strip_vietnamese_accents(search.strip().lower())
            like_q = f"%{search.strip()}%"
            like_norm = f"%{norm_q}%"
            clauses.append(
                "(title LIKE ? OR summary LIKE ? OR content LIKE ? OR tags_json LIKE ? OR id IN (SELECT doc_id FROM documents_fts WHERE normalized_text LIKE ?))"
            )
            params.extend([like_q, like_q, like_q, like_q, like_norm])

        where_sql = " AND ".join(clauses) if clauses else "1=1"
        with self.connect() as conn:
            rows = conn.execute(
                f"SELECT * FROM documents WHERE {where_sql} ORDER BY ingested_at DESC LIMIT ? OFFSET ?",
                (*params, limit, offset),
            ).fetchall()
            return [self._hydrate_document(conn, r, include_history=False) for r in rows]

    def _hydrate_document(
        self,
        conn: sqlite3.Connection,
        row: sqlite3.Row,
        include_history: bool = False,
    ) -> dict[str, Any]:
        doc_id = row["id"]
        events = [
            {
                "id": r["id"],
                "title": r["title"],
                "event_type": r["event_type"],
                "calendar_type": r["calendar_type"],
                "event_date": r["event_date"],
                "is_leap_month": bool(r["is_leap_month"]) if "is_leap_month" in r.keys() else False,
                "recurrence": r["recurrence"],
                "remind_before_days": json.loads(r["remind_before_days_json"] or "[7,1]"),
                "notes": r["notes"],
            }
            for r in conn.execute("SELECT * FROM date_events WHERE doc_id=?", (doc_id,)).fetchall()
        ]
        warranties = [
            {
                "id": r["id"],
                "item_name": r["item_name"],
                "brand": r["brand"],
                "serial_no": r["serial_no"],
                "vendor": r["vendor"],
                "purchase_date": r["purchase_date"],
                "warranty_months": r["warranty_months"],
                "expiry_date": r["expiry_date"],
                "price_vnd": r["price_vnd"],
                "notes": r["notes"],
            }
            for r in conn.execute("SELECT * FROM asset_warranties WHERE doc_id=?", (doc_id,)).fetchall()
        ]
        tasks = [
            {
                "id": r["id"],
                "title": r["title"],
                "target_year": r["target_year"],
                "quarter": r["quarter"],
                "due_date": r["due_date"],
                "status": r["status"],
                "priority": r["priority"],
                "project": r["project"],
                "notes": r["notes"],
            }
            for r in conn.execute("SELECT * FROM tasks_goals WHERE doc_id=?", (doc_id,)).fetchall()
        ]
        prefs = [
            {
                "id": r["id"],
                "person_name": r["person_name"],
                "category": r["category"],
                "sentiment": r["sentiment"],
                "detail": r["detail"],
                "effective_date": r["effective_date"],
                "valid_to": r["valid_to"],
            }
            for r in conn.execute("SELECT * FROM preferences WHERE doc_id=?", (doc_id,)).fetchall()
        ]

        history: list[dict[str, Any]] = []
        if include_history:
            history = [
                {
                    "id": r["id"],
                    "action": r["action"],
                    "change_note": r["change_note"],
                    "snapshot": json.loads(r["snapshot_json"] or "{}"),
                    "created_at": r["created_at"],
                }
                for r in conn.execute(
                    "SELECT * FROM document_history WHERE doc_id=? ORDER BY id DESC LIMIT 30",
                    (doc_id,),
                ).fetchall()
            ]

        anchor = row["effective_date"] or row["ingested_at"]
        elapsed_effective = compute_elapsed_duration(anchor, today_local(self.cfg.settings.timezone))
        elapsed_ingested = compute_elapsed_duration(row["ingested_at"], today_local(self.cfg.settings.timezone))

        return {
            "id": doc_id,
            "sha256": row["sha256"],
            "title": row["title"],
            "summary": row["summary"],
            "content": row["content"],
            "primary_domain": row["primary_domain"],
            "secondary_domains": json.loads(row["secondary_domains_json"] or "[]"),
            "tags": json.loads(row["tags_json"] or "[]"),
            "sensitivity": row["sensitivity"],
            "status": row["status"],
            "confidence": float(row["confidence"]),
            "source_channel": row["source_channel"],
            "mime_type": row["mime_type"],
            "original_filename": row["original_filename"],
            "raw_file_path": row["raw_file_path"],
            "markdown_path": row["markdown_path"],
            "ingested_at": row["ingested_at"],
            "source_created_at": row["source_created_at"],
            "effective_date": row["effective_date"],
            "updated_at": row["updated_at"],
            "deleted_at": row["deleted_at"],
            "elapsed_effective": elapsed_effective,
            "elapsed_ingested": elapsed_ingested,
            "date_events": events,
            "asset_warranties": warranties,
            "tasks_goals": tasks,
            "preferences": prefs,
            "history": history,
        }

    def _replace_entities(
        self,
        conn: sqlite3.Connection,
        doc_id: str,
        entities: dict[str, list[dict[str, Any]]],
        ts: str,
        default_eff_date: str | None,
    ) -> None:
        conn.execute("DELETE FROM date_events WHERE doc_id=?", (doc_id,))
        conn.execute("DELETE FROM asset_warranties WHERE doc_id=?", (doc_id,))
        conn.execute("DELETE FROM tasks_goals WHERE doc_id=?", (doc_id,))
        conn.execute("DELETE FROM preferences WHERE doc_id=?", (doc_id,))

        for ev in entities.get("date_events", []):
            ev_date = parse_date_flexible(ev.get("event_date"))
            if not ev_date:
                continue
            conn.execute(
                """
                INSERT INTO date_events (id, doc_id, title, event_type, calendar_type, event_date, is_leap_month, recurrence, remind_before_days_json, notes, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    ev.get("id") or f"ev_{uuid.uuid4().hex[:8]}",
                    doc_id,
                    str(ev.get("title", "Sự kiện")).strip(),
                    ev.get("event_type", "reminder"),
                    ev.get("calendar_type", "solar"),
                    ev_date.isoformat(),
                    1 if ev.get("is_leap_month") else 0,
                    ev.get("recurrence", "none"),
                    json.dumps(ev.get("remind_before_days", [7, 1])),
                    ev.get("notes", ""),
                    ts,
                ),
            )

        for aw in entities.get("asset_warranties", []):
            p_date = parse_date_flexible(aw.get("purchase_date"))
            e_date = parse_date_flexible(aw.get("expiry_date"))
            w_months = aw.get("warranty_months")
            if p_date and not e_date and w_months:
                try:
                    e_date = add_months(p_date, int(w_months))
                except Exception:
                    pass
            conn.execute(
                """
                INSERT INTO asset_warranties (id, doc_id, item_name, brand, serial_no, vendor, purchase_date, warranty_months, expiry_date, price_vnd, notes, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    aw.get("id") or f"aw_{uuid.uuid4().hex[:8]}",
                    doc_id,
                    str(aw.get("item_name", "Thiết bị")).strip(),
                    aw.get("brand", ""),
                    aw.get("serial_no", ""),
                    aw.get("vendor", ""),
                    p_date.isoformat() if p_date else None,
                    int(w_months) if w_months is not None else None,
                    e_date.isoformat() if e_date else None,
                    float(aw["price_vnd"]) if aw.get("price_vnd") is not None else None,
                    aw.get("notes", ""),
                    ts,
                ),
            )

        for tg in entities.get("tasks_goals", []):
            d_date = parse_date_flexible(tg.get("due_date"))
            target_year = tg.get("target_year") or (d_date.year if d_date else today_local(self.cfg.settings.timezone).year)
            conn.execute(
                """
                INSERT INTO tasks_goals (id, doc_id, title, target_year, quarter, due_date, status, priority, project, notes, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    tg.get("id") or f"tg_{uuid.uuid4().hex[:8]}",
                    doc_id,
                    str(tg.get("title", "Công việc")).strip(),
                    int(target_year) if target_year else None,
                    tg.get("quarter"),
                    d_date.isoformat() if d_date else None,
                    tg.get("status", "todo"),
                    tg.get("priority", "medium"),
                    tg.get("project", ""),
                    tg.get("notes", ""),
                    ts,
                    ts,
                ),
            )

        for pf in entities.get("preferences", []):
            eff = parse_date_flexible(pf.get("effective_date"))
            conn.execute(
                """
                INSERT INTO preferences (id, doc_id, person_name, category, sentiment, detail, effective_date, valid_to, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    pf.get("id") or f"pf_{uuid.uuid4().hex[:8]}",
                    doc_id,
                    pf.get("person_name", "Bản thân"),
                    pf.get("category", "chung"),
                    pf.get("sentiment", "like"),
                    str(pf.get("detail", "")).strip(),
                    eff.isoformat() if eff else default_eff_date,
                    pf.get("valid_to"),
                    ts,
                ),
            )

    def update_task_status(self, task_id: str, status: str) -> dict[str, Any] | None:
        ts = now_iso(self.cfg.settings.timezone)
        with self.connect() as conn:
            row = conn.execute("SELECT doc_id FROM tasks_goals WHERE id=?", (task_id,)).fetchone()
            if not row:
                return None
            conn.execute("UPDATE tasks_goals SET status=?, updated_at=? WHERE id=?", (status, ts, task_id))
            doc_id = row["doc_id"]
        doc = self.get_document(doc_id)
        if doc:
            self.vault.write_markdown_note(doc)
        return doc

    def _record_history(
        self,
        conn: sqlite3.Connection,
        doc_id: str,
        action: str,
        change_note: str,
        snapshot: dict[str, Any],
        ts: str,
    ) -> None:
        conn.execute(
            "INSERT INTO document_history (doc_id, action, change_note, snapshot_json, created_at) VALUES (?, ?, ?, ?, ?)",
            (doc_id, action, change_note, json.dumps(snapshot, ensure_ascii=False), ts),
        )

    def _reindex_document_fts_and_chunks(self, conn: sqlite3.Connection, doc_id: str) -> None:
        row = conn.execute("SELECT * FROM documents WHERE id=?", (doc_id,)).fetchone()
        if not row:
            return
        conn.execute("DELETE FROM documents_fts WHERE doc_id=?", (doc_id,))
        conn.execute("DELETE FROM chunks WHERE doc_id=?", (doc_id,))

        if row["status"] in ("trash", "pending_purge"):
            return

        tags_list = json.loads(row["tags_json"] or "[]")
        tags_str = " ".join(tags_list)
        combined = f"{row['title']}\n{row['summary']}\n{row['content']}\n{tags_str}"
        normalized = strip_vietnamese_accents(combined.lower())

        conn.execute(
            "INSERT INTO documents_fts (doc_id, title, summary, content, tags, normalized_text) VALUES (?, ?, ?, ?, ?, ?)",
            (doc_id, row["title"], row["summary"], row["content"], tags_str, normalized),
        )

        # Chunking (~900 chars with 120 overlap)
        text = combined.strip()
        chunk_size = 900
        overlap = 120
        chunks: list[str] = []
        if len(text) <= chunk_size:
            chunks = [text] if text else []
        else:
            start = 0
            while start < len(text):
                chunks.append(text[start : start + chunk_size])
                start += chunk_size - overlap

        ollama_url = self.cfg.settings.ollama_base_url
        embed_model = self.cfg.settings.ollama_embed_model
        for idx, ch in enumerate(chunks[:20]):
            vec, model_used = embedder.embed(ch, ollama_base_url=ollama_url, embed_model=embed_model)
            conn.execute(
                "INSERT INTO chunks (id, doc_id, chunk_index, content, embed_model, embedding) VALUES (?, ?, ?, ?, ?, ?)",
                (f"ch_{doc_id}_{idx}", doc_id, idx, ch, model_used, pack_vector(vec)),
            )

    # ---------------- HYBRID SEARCH & DASHBOARD ----------------
    def hybrid_search(
        self,
        query: str,
        *,
        scope: str = "all",
        domain: str | None = None,
        limit: int = 8,
    ) -> list[dict[str, Any]]:
        """Kết hợp FTS5 (tiếng Việt có dấu + không dấu) và Vector Similarity bằng RRF."""
        norm_q = strip_vietnamese_accents(query.lower())
        tokens = [t for t in norm_q.replace("-", " ").split() if len(t) >= 2][:12]
        scores: dict[str, float] = {}
        best_snippet: dict[str, str] = {}

        with self.connect() as conn:
            # 1. FTS5 search
            if tokens:
                fts_query = " OR ".join(f'"{t}"*' for t in tokens)
                try:
                    fts_rows = conn.execute(
                        """
                        SELECT f.doc_id, bm25(documents_fts) AS rank, d.summary, d.content
                        FROM documents_fts f
                        JOIN documents d ON d.id = f.doc_id
                        WHERE documents_fts MATCH ? AND d.status NOT IN ('trash', 'pending_purge')
                        ORDER BY rank ASC LIMIT 25
                        """,
                        (fts_query,),
                    ).fetchall()
                    for idx, r in enumerate(fts_rows):
                        did = r["doc_id"]
                        scores[did] = scores.get(did, 0.0) + 1.0 / (30.0 + idx + 1)
                        best_snippet[did] = (r["summary"] or r["content"] or "")[:280]
                except sqlite3.OperationalError:
                    pass

            # 2. Vector similarity search
            q_vec, q_model = embedder.embed(
                query,
                ollama_base_url=self.cfg.settings.ollama_base_url,
                embed_model=self.cfg.settings.ollama_embed_model,
            )
            conds = ["d.status NOT IN ('trash', 'pending_purge')"]
            params: list[Any] = []
            if scope in ("normal", "private"):
                conds.append("d.sensitivity = ?")
                params.append(scope)
            if domain:
                conds.append("(d.primary_domain = ? OR d.secondary_domains_json LIKE ?)")
                params.extend([domain, f'%"{domain}"%'])
            where_sql = " AND ".join(conds)

            chunk_rows = conn.execute(
                f"""
                SELECT c.doc_id, c.content, c.embed_model, c.embedding
                FROM chunks c
                JOIN documents d ON d.id = c.doc_id
                WHERE {where_sql}
                """,
                params,
            ).fetchall()

            vec_hits: dict[str, tuple[float, str]] = {}
            for r in chunk_rows:
                if r["embed_model"] != q_model:
                    # Fallback compare on-the-fly if model mismatched
                    c_vec = unpack_vector(r["embedding"])
                    if len(c_vec) != len(q_vec):
                        continue
                else:
                    c_vec = unpack_vector(r["embedding"])
                sim = cosine_similarity(q_vec, c_vec)
                did = r["doc_id"]
                if sim > 0.05 and (did not in vec_hits or sim > vec_hits[did][0]):
                    vec_hits[did] = (sim, r["content"][:280])

            ranked_vec = sorted(vec_hits.items(), key=lambda x: x[1][0], reverse=True)[:25]
            for idx, (did, (_sim, snip)) in enumerate(ranked_vec):
                scores[did] = scores.get(did, 0.0) + 1.0 / (30.0 + idx + 1)
                if did not in best_snippet:
                    best_snippet[did] = snip

            # Filter scope/domain on final doc_ids
            if not scores:
                return []

            ordered_ids = [k for k, _ in sorted(scores.items(), key=lambda x: x[1], reverse=True)]
            results: list[dict[str, Any]] = []
            for did in ordered_ids:
                row = conn.execute("SELECT * FROM documents WHERE id=?", (did,)).fetchone()
                if not row or row["status"] in ("trash", "pending_purge"):
                    continue
                if scope in ("normal", "private") and row["sensitivity"] != scope:
                    continue
                if domain and row["primary_domain"] != domain and f'"{domain}"' not in row["secondary_domains_json"]:
                    continue
                doc = self._hydrate_document(conn, row, include_history=False)
                doc["search_score"] = round(scores[did], 4)
                doc["snippet"] = best_snippet.get(did) or doc["summary"] or doc["content"][:280]
                results.append(doc)
                if len(results) >= limit:
                    break
            return results

    def get_dashboard_data(self, scope: str = "all", days_ahead: int = 60) -> dict[str, Any]:
        today = today_local(self.cfg.settings.timezone)
        horizon = today + timedelta(days=days_ahead)

        scope_clause = ""
        scope_params: list[Any] = []
        if scope in ("normal", "private"):
            scope_clause = " AND d.sensitivity = ?"
            scope_params.append(scope)

        with self.connect() as conn:
            counts = conn.execute(
                """
                SELECT
                    SUM(CASE WHEN status NOT IN ('trash', 'pending_purge') THEN 1 ELSE 0 END) AS total_active,
                    SUM(CASE WHEN status NOT IN ('trash', 'pending_purge') AND sensitivity = 'private' THEN 1 ELSE 0 END) AS total_private,
                    SUM(CASE WHEN status NOT IN ('trash', 'pending_purge') AND sensitivity = 'normal' THEN 1 ELSE 0 END) AS total_normal,
                    SUM(CASE WHEN status = 'review' THEN 1 ELSE 0 END) AS total_review,
                    SUM(CASE WHEN status = 'trash' THEN 1 ELSE 0 END) AS total_trash,
                    SUM(CASE WHEN status = 'pending_purge' THEN 1 ELSE 0 END) AS total_pending_purge
                FROM documents
                """
            ).fetchone()

            # Upcoming events (Solar + Lunar VN UTC+7 + leap month)
            ev_rows = conn.execute(
                f"""
                SELECT e.*, d.title AS doc_title, d.sensitivity, d.primary_domain
                FROM date_events e
                JOIN documents d ON d.id = e.doc_id
                WHERE d.status NOT IN ('trash', 'pending_purge') {scope_clause}
                """,
                scope_params,
            ).fetchall()

            upcoming_events: list[dict[str, Any]] = []
            for r in ev_rows:
                is_leap = bool(r["is_leap_month"]) if "is_leap_month" in r.keys() else False
                nxt = next_occurrence_for_event(
                    r["event_date"],
                    r["calendar_type"],
                    r["recurrence"],
                    today,
                    is_leap_month=is_leap,
                )
                if not nxt:
                    continue
                days_left = (nxt - today).days
                if -7 <= days_left <= days_ahead:
                    upcoming_events.append(
                        {
                            "id": r["id"],
                            "doc_id": r["doc_id"],
                            "title": r["title"],
                            "event_type": r["event_type"],
                            "calendar_type": r["calendar_type"],
                            "original_date": r["event_date"],
                            "is_leap_month": is_leap,
                            "next_solar_date": nxt.isoformat(),
                            "days_left": days_left,
                            "recurrence": r["recurrence"],
                            "sensitivity": r["sensitivity"],
                            "doc_title": r["doc_title"],
                        }
                    )
            upcoming_events.sort(key=lambda x: x["days_left"])

            # Warranties & expirations
            aw_rows = conn.execute(
                f"""
                SELECT w.*, d.title AS doc_title, d.sensitivity, d.raw_file_path
                FROM asset_warranties w
                JOIN documents d ON d.id = w.doc_id
                WHERE d.status NOT IN ('trash', 'pending_purge') {scope_clause}
                ORDER BY w.expiry_date ASC
                """,
                scope_params,
            ).fetchall()

            warranties_list: list[dict[str, Any]] = []
            for r in aw_rows:
                exp = parse_date_flexible(r["expiry_date"])
                days_left = (exp - today).days if exp else None
                owned_elapsed = compute_elapsed_duration(r["purchase_date"], today) if r["purchase_date"] else None
                warranties_list.append(
                    {
                        "id": r["id"],
                        "doc_id": r["doc_id"],
                        "item_name": r["item_name"],
                        "brand": r["brand"],
                        "serial_no": r["serial_no"],
                        "vendor": r["vendor"],
                        "purchase_date": r["purchase_date"],
                        "warranty_months": r["warranty_months"],
                        "expiry_date": r["expiry_date"],
                        "days_left": days_left,
                        "is_expiring_soon": days_left is not None and 0 <= days_left <= days_ahead,
                        "is_expired": days_left is not None and days_left < 0,
                        "owned_duration": owned_elapsed["human_vi"] if owned_elapsed else None,
                        "price_vnd": r["price_vnd"],
                        "sensitivity": r["sensitivity"],
                        "has_file": bool(r["raw_file_path"]),
                    }
                )

            # Yearly tasks & goals
            cur_year = today.year
            task_rows = conn.execute(
                f"""
                SELECT t.*, d.sensitivity, d.primary_domain
                FROM tasks_goals t
                JOIN documents d ON d.id = t.doc_id
                WHERE d.status NOT IN ('trash', 'pending_purge') {scope_clause}
                ORDER BY CASE t.status WHEN 'doing' THEN 0 WHEN 'todo' THEN 1 WHEN 'blocked' THEN 2 ELSE 3 END, t.due_date ASC
                """,
                scope_params,
            ).fetchall()

            tasks_list = [
                {
                    "id": r["id"],
                    "doc_id": r["doc_id"],
                    "title": r["title"],
                    "target_year": r["target_year"],
                    "quarter": r["quarter"],
                    "due_date": r["due_date"],
                    "status": r["status"],
                    "priority": r["priority"],
                    "project": r["project"],
                    "sensitivity": r["sensitivity"],
                }
                for r in task_rows
            ]

            # Preferences
            pref_rows = conn.execute(
                f"""
                SELECT p.*, d.sensitivity
                FROM preferences p
                JOIN documents d ON d.id = p.doc_id
                WHERE d.status NOT IN ('trash', 'pending_purge') {scope_clause}
                ORDER BY p.created_at DESC LIMIT 30
                """,
                scope_params,
            ).fetchall()

            prefs_list = [
                {
                    "id": r["id"],
                    "doc_id": r["doc_id"],
                    "person_name": r["person_name"],
                    "category": r["category"],
                    "sentiment": r["sentiment"],
                    "detail": r["detail"],
                    "effective_date": r["effective_date"],
                    "elapsed": compute_elapsed_duration(r["effective_date"], today)["human_vi"] if r["effective_date"] else None,
                    "sensitivity": r["sensitivity"],
                }
                for r in pref_rows
            ]

        year_tasks = [t for t in tasks_list if t["target_year"] == cur_year]
        done_year = sum(1 for t in year_tasks if t["status"] == "done")

        return {
            "today": today.isoformat(),
            "horizon_date": horizon.isoformat(),
            "counts": {
                "total_active": int(counts["total_active"] or 0),
                "total_private": int(counts["total_private"] or 0),
                "total_normal": int(counts["total_normal"] or 0),
                "total_review": int(counts["total_review"] or 0),
                "total_trash": int(counts["total_trash"] or 0),
            },
            "upcoming_events": upcoming_events[:20],
            "warranties": warranties_list[:30],
            "expiring_warranties_count": sum(1 for w in warranties_list if w["is_expiring_soon"]),
            "tasks": tasks_list[:40],
            "yearly_progress": {
                "year": cur_year,
                "total": len(year_tasks),
                "done": done_year,
                "percent": round((done_year / len(year_tasks)) * 100) if year_tasks else 0,
            },
            "preferences": prefs_list,
        }
