from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import BackgroundTasks, FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .ai_router import HybridAIRouter
from .config import AppConfig, PROJECT_ROOT, config
from .database import BrainDatabase
from .embeddings import embedder
from .ingestion import IngestionService
from .models import (
    AskRequest,
    AskResponse,
    DocumentUpdate,
    DomainCreate,
    DomainUpdate,
    ReclassifyApplyRequest,
    SettingsPatch,
    SettingsPatch as SettingsPatchModel,
    TextIngestRequest,
)
from .query_engine import QueryEngine
from .scheduler import BackgroundServices, build_daily_digest_text
from .telegram_bot import TelegramBotService
from .vault import VaultManager

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")


def create_app(app_cfg: AppConfig | None = None, enable_background: bool = True) -> FastAPI:
    cfg = app_cfg or config
    vault = VaultManager(cfg)
    db = BrainDatabase(cfg, vault)
    ai = HybridAIRouter(cfg)
    ingest = IngestionService(cfg, db, vault, ai)
    query_engine = QueryEngine(cfg, db, ai, vault)
    tg_service = TelegramBotService(cfg, db, ingest, query_engine)
    bg_services = BackgroundServices(cfg, db, ingest, telegram_push_cb=tg_service.push_message_sync)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        if enable_background:
            bg_services.start()
            await tg_service.start()
        try:
            yield
        finally:
            if enable_background:
                await tg_service.stop()
                bg_services.stop()

    app = FastAPI(
        title="My2Brain — Local Second Brain API",
        version="1.0.0",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Expose services on app.state for tests & debugging
    app.state.cfg = cfg
    app.state.db = db
    app.state.vault = vault
    app.state.ai = ai
    app.state.ingest = ingest
    app.state.query_engine = query_engine
    app.state.tg_service = tg_service

    # ---------------- SYSTEM STATUS & DASHBOARD ----------------
    @app.get("/api/health")
    def health() -> dict[str, Any]:
        return {"status": "ok", "data_dir": str(cfg.data_dir)}

    @app.get("/api/status")
    def system_status() -> dict[str, Any]:
        return {
            "ai": ai.check_status(),
            "telegram": tg_service.status(),
            "watcher_running": bg_services.watcher_running,
            "inbox_dir": str(cfg.inbox_dir),
            "vault_dir": str(cfg.vault_dir),
        }

    @app.get("/api/dashboard")
    def get_dashboard(
        scope: str = Query(default="all", pattern="^(all|normal|private)$"),
        days_ahead: int = Query(default=60, ge=7, le=365),
    ) -> dict[str, Any]:
        return db.get_dashboard_data(scope=scope, days_ahead=days_ahead)

    @app.get("/api/digest")
    def get_digest() -> dict[str, str]:
        return {"digest": build_daily_digest_text(db)}

    @app.post("/api/digest/send-test")
    def send_digest_now() -> dict[str, Any]:
        msg = bg_services.run_daily_digest()
        return {"sent": True, "digest": msg}

    # ---------------- DOMAINS CRUD (PRIVATE 🔒 & NORMAL) ----------------
    @app.get("/api/domains")
    def list_domains() -> list[dict[str, Any]]:
        return db.list_domains()

    @app.post("/api/domains", status_code=201)
    def create_domain(body: DomainCreate) -> dict[str, Any]:
        return db.create_domain(body.model_dump())

    @app.patch("/api/domains/{slug}")
    def update_domain(slug: str, body: DomainUpdate) -> dict[str, Any]:
        updated = db.update_domain(slug, body.model_dump(exclude_unset=True))
        if not updated:
            raise HTTPException(status_code=404, detail="Không tìm thấy miền này.")
        return updated

    @app.delete("/api/domains/{slug}")
    def delete_domain(
        slug: str,
        fallback_domain: str = Query(default="05_knowledge"),
    ) -> dict[str, Any]:
        ok = db.delete_domain(slug, fallback_domain=fallback_domain)
        if not ok:
            raise HTTPException(status_code=404, detail="Không thể xóa miền này.")
        return {"deleted": True, "slug": slug, "moved_docs_to": fallback_domain}

    @app.post("/api/domains/{slug}/reclassify-preview")
    def reclassify_preview(slug: str) -> dict[str, Any]:
        dom = db.get_domain(slug)
        if not dom:
            raise HTTPException(status_code=404, detail="Không tìm thấy miền.")
        result = ingest.preview_reclassify_for_domain(slug)
        return {"domain": dom, **result}

    @app.post("/api/domains/reclassify-apply")
    def reclassify_apply(body: ReclassifyApplyRequest) -> dict[str, Any]:
        moved = 0
        for item in body.moves:
            doc_id = item.get("doc_id")
            target = item.get("target_domain")
            if doc_id and target and db.get_domain(target):
                dom = db.get_domain(target)
                patch: dict[str, Any] = {
                    "primary_domain": target,
                    "change_note": f"Phân loại lại sang miền {dom['name'] if dom else target}",
                }
                if dom and dom["default_sensitivity"] == "private":
                    patch["sensitivity"] = "private"
                if db.update_document(doc_id, patch):
                    moved += 1
        return {"moved": moved}

    # ---------------- INGESTION (TEXT + ANY FILE FORMAT) ----------------
    @app.post("/api/ingest/text", status_code=201)
    def ingest_text_endpoint(body: TextIngestRequest) -> dict[str, Any]:
        return ingest.ingest_text(
            content=body.content,
            title=body.title,
            primary_domain=body.primary_domain,
            sensitivity=body.sensitivity,
            tags=body.tags,
            effective_date=body.effective_date,
            source_channel=body.source_channel,
        )

    @app.post("/api/ingest/file", status_code=201)
    async def ingest_file_endpoint(
        file: UploadFile = File(...),
        title: str = Form(default=""),
        note: str = Form(default=""),
        primary_domain: str = Form(default=""),
        sensitivity: str = Form(default=""),
        tags: str = Form(default=""),
        effective_date: str = Form(default=""),
    ) -> dict[str, Any]:
        data = await file.read()
        if not data:
            raise HTTPException(status_code=400, detail="Tệp tải lên đang trống.")
        tag_list = [t.strip() for t in tags.split(",") if t.strip()] if tags else []
        return ingest.ingest_file(
            data=data,
            filename=file.filename or "upload.bin",
            mime_type=file.content_type,
            title=title or None,
            note=note,
            primary_domain=primary_domain or None,
            sensitivity=sensitivity if sensitivity in ("normal", "private") else None,
            tags=tag_list,
            effective_date=effective_date or None,
            source_channel="web",
        )

    @app.post("/api/documents/{doc_id}/reanalyze")
    def reanalyze_document_endpoint(doc_id: str) -> dict[str, Any]:
        updated = ingest.reanalyze_document(doc_id)
        if not updated:
            raise HTTPException(status_code=404, detail="Không tìm thấy mục lưu trữ này.")
        return updated

    # ---------------- DOCUMENTS FULL CRUD + TRASH + FILE PREVIEW ----------------
    @app.get("/api/documents")
    def list_documents(
        domain: str | None = None,
        sensitivity: str | None = Query(default=None, pattern="^(normal|private)$"),
        status: str | None = Query(default=None, pattern="^(active|review|trash)$"),
        tag: str | None = None,
        search: str | None = None,
        limit: int = Query(default=100, ge=1, le=500),
        offset: int = Query(default=0, ge=0),
    ) -> list[dict[str, Any]]:
        return db.list_documents(
            domain=domain,
            sensitivity=sensitivity,
            status=status,
            tag=tag,
            search=search,
            limit=limit,
            offset=offset,
        )

    @app.get("/api/documents/{doc_id}")
    def get_document(doc_id: str) -> dict[str, Any]:
        doc = db.get_document(doc_id)
        if not doc:
            raise HTTPException(status_code=404, detail="Không tìm thấy mục lưu trữ này.")
        return doc

    @app.patch("/api/documents/{doc_id}")
    def update_document(doc_id: str, body: DocumentUpdate) -> dict[str, Any]:
        payload = body.model_dump(exclude_unset=True)
        updated = db.update_document(doc_id, payload)
        if not updated:
            raise HTTPException(status_code=404, detail="Không tìm thấy mục lưu trữ này.")
        return updated

    @app.delete("/api/documents/{doc_id}")
    def soft_delete_document(doc_id: str) -> dict[str, Any]:
        doc = db.soft_delete_document(doc_id)
        if not doc:
            raise HTTPException(status_code=404, detail="Không tìm thấy mục lưu trữ này.")
        return {"trashed": True, "doc": doc}

    @app.post("/api/documents/{doc_id}/restore")
    def restore_document(doc_id: str) -> dict[str, Any]:
        doc = db.restore_document(doc_id)
        if not doc:
            raise HTTPException(status_code=404, detail="Không tìm thấy mục lưu trữ này.")
        return {"restored": True, "doc": doc}

    @app.delete("/api/documents/{doc_id}/purge")
    def purge_document(
        doc_id: str,
        background_tasks: BackgroundTasks,
        delete_raw_file: bool = Query(default=True),
    ) -> dict[str, Any]:
        ok = db.request_purge_document(doc_id, delete_raw_file=delete_raw_file)
        if not ok:
            raise HTTPException(status_code=404, detail="Không tìm thấy mục lưu trữ này.")
        # Đẩy việc xóa file đĩa sang background worker (nếu file bị lock, APScheduler sẽ tự retry sau 60s)
        background_tasks.add_task(db.process_pending_purges)
        return {"purged": True, "status": "pending_purge", "doc_id": doc_id}

    @app.post("/api/system/purge-now")
    def run_purge_worker_now() -> dict[str, int]:
        return db.process_pending_purges()

    @app.post("/api/vault/rebuild")
    def rebuild_vault_endpoint() -> dict[str, Any]:
        return db.rebuild_readonly_vault()

    @app.get("/api/documents/{doc_id}/raw")
    def download_raw_file(doc_id: str) -> FileResponse:
        doc = db.get_document(doc_id)
        if not doc or not doc.get("raw_file_path"):
            raise HTTPException(status_code=404, detail="Mục này không có tệp gốc đính kèm.")
        full = vault.resolve_data_path(doc["raw_file_path"])
        if not full or not full.exists():
            raise HTTPException(status_code=404, detail="Tệp gốc không tồn tại trên ổ đĩa.")
        return FileResponse(
            path=str(full),
            media_type=doc.get("mime_type") or "application/octet-stream",
            filename=doc.get("original_filename") or full.name,
        )

    @app.patch("/api/tasks/{task_id}/status")
    def update_task_status(task_id: str, status: str = Query(..., pattern="^(todo|doing|done|blocked)$")) -> dict[str, Any]:
        doc = db.update_task_status(task_id, status)
        if not doc:
            raise HTTPException(status_code=404, detail="Không tìm thấy công việc.")
        return {"updated": True, "task_id": task_id, "status": status}

    # ---------------- ASK / Q&A ----------------
    @app.post("/api/ask", response_model=AskResponse)
    def ask_brain(body: AskRequest) -> AskResponse:
        return query_engine.ask(
            question=body.question,
            scope=body.scope,
            domain=body.domain,
            force_local=body.force_local,
        )

    # ---------------- SETTINGS ----------------
    @app.get("/api/settings")
    def get_settings() -> dict[str, Any]:
        return cfg.masked_settings()

    @app.patch("/api/settings")
    async def patch_settings(body: SettingsPatchModel) -> dict[str, Any]:
        patch_data = body.model_dump(exclude_unset=True)
        # Không ghi đè secret bằng chuỗi rỗng nếu user không nhập mới (trừ khi gửi rõ ràng)
        for secret_k in ("gemini_api_key", "telegram_bot_token"):
            if secret_k in patch_data and patch_data[secret_k] == "":
                patch_data.pop(secret_k)
        cfg.update_settings(patch_data)
        embedder.reset_probe()
        if enable_background:
            bg_services.refresh_schedule()
            if "telegram_bot_token" in patch_data or "allowed_telegram_user_id" in patch_data:
                await tg_service.start()
        return {
            "settings": cfg.masked_settings(),
            "status": {
                "ai": ai.check_status(),
                "telegram": tg_service.status(),
            },
        }

    @app.post("/api/telegram/restart")
    async def restart_telegram() -> dict[str, Any]:
        await tg_service.start()
        return tg_service.status()

    # Serve frontend build in production mode
    dist_dir = PROJECT_ROOT / "frontend" / "dist"
    if dist_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(dist_dir / "assets")), name="assets")

        @app.get("/{full_path:path}")
        def serve_spa(full_path: str) -> FileResponse:
            if full_path.startswith("api/"):
                raise HTTPException(status_code=404, detail="API endpoint not found")
            candidate = dist_dir / full_path
            if candidate.is_file():
                return FileResponse(str(candidate))
            return FileResponse(str(dist_dir / "index.html"))

    return app


app = create_app()
