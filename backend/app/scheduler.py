from __future__ import annotations

import logging
import shutil
import subprocess
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Callable

from apscheduler.schedulers.background import BackgroundScheduler
from watchdog.events import FileSystemEventHandler
from watchdog.observers import Observer

from .config import AppConfig
from .database import BrainDatabase
from .ingestion import IngestionService

logger = logging.getLogger("my2brain.scheduler")


def build_daily_digest_text(db: BrainDatabase) -> str:
    dash = db.get_dashboard_data(scope="all", days_ahead=30)
    lines: list[str] = [f"🧠 My2Brain — Bản tin ngày {dash['today']}"]

    events = [e for e in dash["upcoming_events"] if 0 <= e["days_left"] <= 14]
    if events:
        lines.append("\n📅 Ngày cần nhớ sắp tới (14 ngày):")
        for e in events[:8]:
            cal = "Âm lịch" if e["calendar_type"] == "lunar" else "Dương"
            day_lbl = "Hôm nay!" if e["days_left"] == 0 else f"còn {e['days_left']} ngày"
            lines.append(f"• {e['title']} ({cal}) → {e['next_solar_date']} ({day_lbl})")

    expiring = [w for w in dash["warranties"] if w["is_expiring_soon"]]
    if expiring:
        lines.append("\n🛡️ Bảo hành / Tài sản sắp hết hạn (30 ngày):")
        for w in expiring[:8]:
            lines.append(f"• {w['item_name']} — hết hạn {w['expiry_date']} (còn {w['days_left']} ngày)")

    pending_tasks = [t for t in dash["tasks"] if t["status"] in ("doing", "todo")]
    if pending_tasks:
        prog = dash["yearly_progress"]
        lines.append(f"\n🎯 Kế hoạch năm {prog['year']} ({prog['done']}/{prog['total']} xong — {prog['percent']}%):")
        for t in pending_tasks[:5]:
            lines.append(f"• [{t['status']}] {t['title']}" + (f" (hạn {t['due_date']})" if t["due_date"] else ""))

    if dash["counts"]["total_review"] > 0:
        lines.append(f"\n📥 Có {dash['counts']['total_review']} mục đang chờ bạn duyệt phân loại trong Inbox Review.")

    if len(lines) == 1:
        lines.append("\n✨ Hôm nay không có mục nào sắp hết hạn hoặc đến lịch nhắc.")

    return "\n".join(lines)


def send_desktop_notification(title: str, body: str) -> bool:
    if not shutil.which("notify-send"):
        return False
    try:
        subprocess.run(["notify-send", "-a", "My2Brain", title, body[:450]], check=False, timeout=5)
        return True
    except Exception:
        return False


class _InboxHandler(FileSystemEventHandler):
    def __init__(self, cfg: AppConfig, ingest: IngestionService) -> None:
        self.cfg = cfg
        self.ingest = ingest
        self._lock = threading.Lock()

    def on_created(self, event) -> None:  # type: ignore[no-untyped-def]
        if event.is_directory:
            return
        self._process_file(Path(event.src_path))

    def on_moved(self, event) -> None:  # type: ignore[no-untyped-def]
        if event.is_directory:
            return
        self._process_file(Path(event.dest_path))

    def _process_file(self, path: Path) -> None:
        if not path.exists() or path.name.startswith(".") or path.suffix in (".part", ".tmp", ".crdownload"):
            return
        # Đợi file ghi xong hoàn toàn
        time.sleep(0.5)
        if not path.exists():
            return
        with self._lock:
            try:
                data = path.read_bytes()
                if not data:
                    return
                # Nếu thả vào thư mục con 00_Inbox/private/ -> tự động khóa Private 🔒
                is_private_drop = "private" in [p.lower() for p in path.relative_to(self.cfg.inbox_dir).parts[:-1]]
                mtime_iso = datetime.fromtimestamp(path.stat().st_mtime).isoformat(timespec="seconds")
                doc = self.ingest.ingest_file(
                    data=data,
                    filename=path.name,
                    sensitivity="private" if is_private_drop else None,
                    source_channel="inbox_watcher",
                    file_mtime_iso=mtime_iso,
                )
                # Bản gốc đã được lưu bất biến vào 01_Raw_Archive -> dọn khỏi 00_Inbox
                try:
                    path.unlink()
                except Exception:
                    pass
                if self.cfg.settings.enable_desktop_notifications:
                    lock = " 🔒" if doc["sensitivity"] == "private" else ""
                    send_desktop_notification(
                        "My2Brain đã tiếp nhận tệp mới",
                        f"{doc['title']}{lock} → Miền: {doc['primary_domain']}",
                    )
            except Exception as exc:
                logger.exception("Inbox watcher failed on %s: %s", path, exc)


class BackgroundServices:
    """Quản lý đồng thời Drop-Zone Folder Watcher + Lịch nhắc việc chủ động (APScheduler)."""

    def __init__(
        self,
        cfg: AppConfig,
        db: BrainDatabase,
        ingest: IngestionService,
        telegram_push_cb: Callable[[str], None] | None = None,
    ) -> None:
        self.cfg = cfg
        self.db = db
        self.ingest = ingest
        self.telegram_push_cb = telegram_push_cb
        self.observer: Observer | None = None
        self.scheduler = BackgroundScheduler()
        self.watcher_running = False

    def start(self) -> None:
        # Tạo sẵn thư mục 00_Inbox/private/ để thả file nhạy cảm trực tiếp
        (self.cfg.inbox_dir / "private").mkdir(parents=True, exist_ok=True)
        if self.cfg.settings.enable_inbox_watcher:
            self._start_watcher()
        self._configure_digest_job()
        if not self.scheduler.running:
            self.scheduler.start()

    def _start_watcher(self) -> None:
        if self.observer is not None:
            return
        try:
            handler = _InboxHandler(self.cfg, self.ingest)
            obs = Observer()
            obs.schedule(handler, str(self.cfg.inbox_dir), recursive=True)
            obs.start()
            self.observer = obs
            self.watcher_running = True
        except Exception as exc:
            logger.warning("Could not start inbox watcher: %s", exc)
            self.watcher_running = False

    def _configure_digest_job(self) -> None:
        s = self.cfg.settings
        try:
            if self.scheduler.get_job("daily_digest"):
                self.scheduler.remove_job("daily_digest")
            self.scheduler.add_job(
                self.run_daily_digest,
                "cron",
                id="daily_digest",
                hour=s.daily_digest_hour,
                minute=s.daily_digest_minute,
                replace_existing=True,
            )
        except Exception as exc:
            logger.warning("Could not schedule daily digest: %s", exc)

    def refresh_schedule(self) -> None:
        self._configure_digest_job()

    def run_daily_digest(self) -> str:
        msg = build_daily_digest_text(self.db)
        if self.cfg.settings.enable_desktop_notifications:
            send_desktop_notification("My2Brain — Bản tin nhắc việc", msg)
        if self.telegram_push_cb:
            try:
                self.telegram_push_cb(msg)
            except Exception as exc:
                logger.warning("Telegram digest push failed: %s", exc)
        return msg

    def stop(self) -> None:
        if self.observer:
            try:
                self.observer.stop()
                self.observer.join(timeout=3)
            except Exception:
                pass
            self.observer = None
            self.watcher_running = False
        if self.scheduler.running:
            try:
                self.scheduler.shutdown(wait=False)
            except Exception:
                pass
