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


def build_daily_digest_text(db: BrainDatabase, include_private: bool = True) -> str:
    """
    Tạo bản tin nhắc việc sáng.
    - include_private=True: Dùng cho thông báo Desktop cục bộ (hiện đầy đủ).
    - include_private=False: BẮT BUỘC dùng cho Telegram Bot (KHÔNG BAO GIỜ lộ tiêu đề/nội dung Private 🔒 ra server Telegram,
      chỉ báo tổng số mục Private đến hạn để bạn mở Web App cục bộ xem).
    """
    scope = "all" if include_private else "normal"
    dash = db.get_dashboard_data(scope=scope, days_ahead=30)
    lines: list[str] = [f"🧠 My2Brain — Bản tin ngày {dash['today']}"]

    events = [e for e in dash["upcoming_events"] if 0 <= e["days_left"] <= 14]
    if events:
        lines.append("\n📅 Ngày cần nhớ sắp tới (14 ngày):")
        for e in events[:8]:
            if e["calendar_type"] == "lunar":
                cal = "Âm lịch nhuận" if e.get("is_leap_month") else "Âm lịch"
            else:
                cal = "Dương"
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

    # Khi xuất bản tin ra Telegram (include_private=False): chỉ đếm số lượng mục Private sắp hạn, KHÔNG lộ chi tiết!
    if not include_private:
        priv_dash = db.get_dashboard_data(scope="private", days_ahead=30)
        priv_due = (
            len([e for e in priv_dash["upcoming_events"] if 0 <= e["days_left"] <= 14])
            + len([w for w in priv_dash["warranties"] if w["is_expiring_soon"]])
        )
        if priv_due > 0:
            lines.append(
                f"\n🔒 Bạn có {priv_due} mục thuộc vùng Private sắp đến hạn — vui lòng mở Web App cục bộ trên máy tính để xem chi tiết."
            )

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
        time.sleep(0.5)
        if not path.exists():
            return
        with self._lock:
            try:
                data = path.read_bytes()
                if not data:
                    return
                is_private_drop = "private" in [p.lower() for p in path.relative_to(self.cfg.inbox_dir).parts[:-1]]
                mtime_iso = datetime.fromtimestamp(path.stat().st_mtime).isoformat(timespec="seconds")
                doc = self.ingest.ingest_file(
                    data=data,
                    filename=path.name,
                    sensitivity="private" if is_private_drop else None,
                    source_channel="inbox_watcher",
                    file_mtime_iso=mtime_iso,
                )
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
    """Quản lý Drop-Zone Watcher + Lịch nhắc việc chủ động + Background Purge Worker (dọn PENDING_PURGE)."""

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
        (self.cfg.inbox_dir / "private").mkdir(parents=True, exist_ok=True)
        # Dọn ngay mọi mục PENDING_PURGE còn tồn từ phiên trước (nếu app từng crash giữa chừng)
        try:
            res = self.db.process_pending_purges()
            if res["purged"] or res["retrying"]:
                logger.info("Startup pending_purge cleanup: %s", res)
        except Exception as exc:
            logger.warning("Startup purge sweep failed: %s", exc)

        if self.cfg.settings.enable_inbox_watcher:
            self._start_watcher()
        self._configure_jobs()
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

    def _configure_jobs(self) -> None:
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
            self.scheduler.add_job(
                self.run_purge_worker,
                "interval",
                id="pending_purge_worker",
                seconds=60,
                replace_existing=True,
            )
        except Exception as exc:
            logger.warning("Could not schedule background jobs: %s", exc)

    def refresh_schedule(self) -> None:
        self._configure_jobs()

    def run_purge_worker(self) -> dict[str, int]:
        try:
            return self.db.process_pending_purges()
        except Exception as exc:
            logger.warning("Purge worker failed: %s", exc)
            return {"purged": 0, "retrying": 0}

    def run_daily_digest(self) -> str:
        desktop_msg = build_daily_digest_text(self.db, include_private=True)
        telegram_safe_msg = build_daily_digest_text(self.db, include_private=False)
        if self.cfg.settings.enable_desktop_notifications:
            send_desktop_notification("My2Brain — Bản tin nhắc việc", desktop_msg)
        if self.telegram_push_cb:
            try:
                self.telegram_push_cb(telegram_safe_msg)
            except Exception as exc:
                logger.warning("Telegram digest push failed: %s", exc)
        return desktop_msg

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
