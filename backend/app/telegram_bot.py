from __future__ import annotations

import asyncio
import logging
from typing import Any

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from .config import AppConfig
from .database import BrainDatabase
from .ingestion import IngestionService
from .query_engine import QueryEngine
from .scheduler import build_daily_digest_text
from .utils import strip_vietnamese_accents

logger = logging.getLogger("my2brain.telegram")


def _looks_like_question(text: str) -> bool:
    t = text.strip()
    if t.endswith("?"):
        return True
    norm = strip_vietnamese_accents(t.lower())
    q_starters = (
        "bao lau", "khi nao", "ngay nao", "o dau", "co gi", "cai nao", "may thang",
        "may nam", "may ngay", "con bao hanh", "sap het han", "tong hop", "liet ke",
        "cho biet", "kiem tra", "tim ", "tra cuu", "so thich cua", "ke hoach nam",
        "tien do", "con viec gi", "luu tu bao gio",
    )
    return any(norm.startswith(s) or f" {s}" in norm for s in q_starters)


class TelegramBotService:
    """
    Telegram Bot chạy Long-Polling ngay trên máy cá nhân (không cần mở port / IP tĩnh).
    - Khóa cứng ALLOWED_TELEGRAM_USER_ID (chỉ 1 chủ nhân duy nhất được phép dùng).
    - Hỗ trợ: Lưu nhanh (text, ảnh, file, voice) + Hỏi đáp + Nút bấm Duyệt/Đổi miền/Xóa + Nhắc lịch tự động.
    """

    def __init__(
        self,
        cfg: AppConfig,
        db: BrainDatabase,
        ingest: IngestionService,
        query: QueryEngine,
    ) -> None:
        self.cfg = cfg
        self.db = db
        self.ingest = ingest
        self.query = query
        self.app: Application | None = None
        self.running: bool = False
        self.last_error: str | None = None
        self._loop: asyncio.AbstractEventLoop | None = None

    def status(self) -> dict[str, Any]:
        s = self.cfg.settings
        return {
            "configured": bool(s.telegram_bot_token and s.allowed_telegram_user_id),
            "running": self.running,
            "allowed_user_configured": bool(s.allowed_telegram_user_id),
            "last_error": self.last_error,
        }

    def _is_authorized(self, update: Update) -> bool:
        allowed = self.cfg.settings.allowed_telegram_user_id.strip()
        if not allowed or not update.effective_user:
            return False
        allowed_ids = {x.strip() for x in allowed.split(",") if x.strip()}
        return str(update.effective_user.id) in allowed_ids

    async def start(self) -> None:
        s = self.cfg.settings
        if not s.telegram_bot_token:
            self.running = False
            self.last_error = None
            return
        if not s.allowed_telegram_user_id:
            self.running = False
            self.last_error = "Chưa cấu hình ALLOWED_TELEGRAM_USER_ID (bắt buộc để khóa bảo mật bot)."
            return

        await self.stop()
        try:
            self._loop = asyncio.get_running_loop()
            app = Application.builder().token(s.telegram_bot_token).build()
            app.add_handler(CommandHandler("start", self._cmd_start))
            app.add_handler(CommandHandler("help", self._cmd_start))
            app.add_handler(CommandHandler("today", self._cmd_today))
            app.add_handler(CommandHandler("due", self._cmd_due))
            app.add_handler(CommandHandler("domains", self._cmd_domains))
            app.add_handler(CommandHandler("ask", self._cmd_ask))
            app.add_handler(CommandHandler("save", self._cmd_save))
            app.add_handler(CallbackQueryHandler(self._handle_callback))
            app.add_handler(MessageHandler(filters.PHOTO, self._handle_photo))
            app.add_handler(MessageHandler(filters.Document.ALL, self._handle_document))
            app.add_handler(MessageHandler(filters.VOICE | filters.AUDIO, self._handle_audio))
            app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, self._handle_text))

            await app.initialize()
            await app.start()
            assert app.updater is not None
            await app.updater.start_polling(drop_pending_updates=False)
            self.app = app
            self.running = True
            self.last_error = None
            logger.info("Telegram Bot Long-Polling started.")
        except Exception as exc:
            self.running = False
            self.last_error = str(exc)
            logger.warning("Telegram Bot failed to start: %s", exc)

    async def stop(self) -> None:
        if self.app is not None:
            try:
                if self.app.updater:
                    await self.app.updater.stop()
                await self.app.stop()
                await self.app.shutdown()
            except Exception:
                pass
            self.app = None
        self.running = False

    def push_message_sync(self, text: str) -> None:
        """Gọi từ APScheduler (thread khác) để đẩy bản tin sáng về Telegram."""
        if not self.running or not self.app or not self._loop:
            return
        allowed = self.cfg.settings.allowed_telegram_user_id.strip()
        if not allowed:
            return
        chat_id = allowed.split(",")[0].strip()
        try:
            asyncio.run_coroutine_threadsafe(
                self.app.bot.send_message(chat_id=int(chat_id), text=text[:4000]),
                self._loop,
            )
        except Exception as exc:
            logger.warning("Failed to push Telegram message: %s", exc)

    # ---------------- COMMANDS ----------------
    async def _cmd_start(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self._is_authorized(update) or not update.message:
            return
        await update.message.reply_text(
            "🧠 *My2Brain đã kết nối!*\n\n"
            "• Nhắn bất kỳ ghi chú, gửi ảnh hóa đơn, file PDF/DOCX/XLSX hoặc ghi âm để lưu tự động.\n"
            "• Đặt câu hỏi trực tiếp (có dấu `?` hoặc dùng `/ask ...`) để tra cứu.\n"
            "• `/save <nội dung>` — Ép lưu thành ghi chú mới\n"
            "• `/today` — Xem bản tin lịch & hạn sắp tới\n"
            "• `/due` — Xem bảo hành & giấy tờ sắp hết hạn\n"
            "• `/domains` — Danh sách các miền hiện có\n\n"
            "🔒 _Lưu ý bảo mật: Tài liệu Private tối mật (CCCD, mật khẩu, hợp đồng) nên tải trực tiếp trên Web App cục bộ._",
            parse_mode="Markdown",
        )

    async def _cmd_today(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self._is_authorized(update) or not update.message:
            return
        # KHÓA BẢO MẬT: Bản tin gửi ra Telegram luôn include_private=False (không lộ nội dung Private 🔒)
        await update.message.reply_text(build_daily_digest_text(self.db, include_private=False)[:4000])

    async def _cmd_due(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self._is_authorized(update) or not update.message:
            return
        dash = self.db.get_dashboard_data(scope="normal", days_ahead=60)
        lines = ["🛡️ *Bảo hành & Hết hạn (60 ngày tới — vùng Normal):*"]
        for w in dash["warranties"][:10]:
            if w["days_left"] is not None:
                st = f"còn {w['days_left']} ngày" if w["days_left"] >= 0 else f"đã hết hạn {-w['days_left']} ngày"
                lines.append(f"• {w['item_name']}: `{w['expiry_date']}` ({st})")
        for e in dash["upcoming_events"][:10]:
            lines.append(f"• {e['title']}: `{e['next_solar_date']}` (còn {e['days_left']} ngày)")
        if len(lines) == 1:
            lines.append("Không có mục nào sắp hết hạn trong 60 ngày tới.")
        await update.message.reply_text("\n".join(lines)[:4000], parse_mode="Markdown")

    async def _cmd_domains(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self._is_authorized(update) or not update.message:
            return
        domains = self.db.list_domains()
        lines = ["📂 *Danh sách miền trong My2Brain:*"]
        for d in domains:
            badge = "🔒 Private" if d["default_sensitivity"] == "private" else "Normal"
            lines.append(f"• `{d['slug']}` — *{d['name']}* [{badge}] ({d['doc_count']} mục)")
        await update.message.reply_text("\n".join(lines)[:4000], parse_mode="Markdown")

    async def _cmd_ask(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self._is_authorized(update) or not update.message:
            return
        q = " ".join(context.args or []).strip()
        if not q:
            await update.message.reply_text("Nhập câu hỏi sau lệnh, ví dụ: `/ask máy lọc không khí còn bảo hành bao lâu?`", parse_mode="Markdown")
            return
        res = await asyncio.to_thread(self.query.ask, question=q, scope="normal")
        await update.message.reply_text(res.answer[:4000])

    async def _cmd_save(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self._is_authorized(update) or not update.message:
            return
        content = " ".join(context.args or []).strip()
        if not content:
            await update.message.reply_text("Nhập nội dung sau `/save`.")
            return
        doc = await asyncio.to_thread(
            self.ingest.ingest_text,
            content=content,
            sensitivity="normal",
            source_channel="telegram",
        )
        await self._reply_saved_card(update, doc)

    # ---------------- MESSAGES ----------------
    async def _handle_text(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self._is_authorized(update) or not update.message or not update.message.text:
            return
        text = update.message.text.strip()
        if _looks_like_question(text):
            res = await asyncio.to_thread(self.query.ask, question=text, scope="normal")
            await update.message.reply_text(res.answer[:4000])
        else:
            doc = await asyncio.to_thread(
                self.ingest.ingest_text,
                content=text,
                sensitivity="normal",
                source_channel="telegram",
            )
            await self._reply_saved_card(update, doc)

    async def _handle_photo(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self._is_authorized(update) or not update.message or not update.message.photo:
            return
        photo = update.message.photo[-1]
        tg_file = await context.bot.get_file(photo.file_id)
        data = bytes(await tg_file.download_as_bytearray())
        caption = update.message.caption or ""
        doc = await asyncio.to_thread(
            self.ingest.ingest_file,
            data=data,
            filename=f"telegram_photo_{photo.file_unique_id}.jpg",
            mime_type="image/jpeg",
            note=caption,
            sensitivity="normal",
            source_channel="telegram",
        )
        await self._reply_saved_card(update, doc)

    async def _handle_document(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self._is_authorized(update) or not update.message or not update.message.document:
            return
        doc_file = update.message.document
        tg_file = await context.bot.get_file(doc_file.file_id)
        data = bytes(await tg_file.download_as_bytearray())
        doc = await asyncio.to_thread(
            self.ingest.ingest_file,
            data=data,
            filename=doc_file.file_name or f"file_{doc_file.file_unique_id}",
            mime_type=doc_file.mime_type,
            note=update.message.caption or "",
            sensitivity="normal",
            source_channel="telegram",
        )
        await self._reply_saved_card(update, doc)

    async def _handle_audio(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self._is_authorized(update) or not update.message:
            return
        media = update.message.voice or update.message.audio
        if not media:
            return
        tg_file = await context.bot.get_file(media.file_id)
        data = bytes(await tg_file.download_as_bytearray())
        fname = getattr(media, "file_name", None) or f"voice_{media.file_unique_id}.ogg"
        doc = await asyncio.to_thread(
            self.ingest.ingest_file,
            data=data,
            filename=fname,
            mime_type=media.mime_type or "audio/ogg",
            note=update.message.caption or "",
            sensitivity="normal",
            source_channel="telegram",
        )
        await self._reply_saved_card(update, doc)

    async def _reply_saved_card(self, update: Update, doc: dict[str, Any]) -> None:
        if not update.message:
            return
        dom = self.db.get_domain(doc["primary_domain"])
        dom_name = dom["name"] if dom else doc["primary_domain"]

        # Kiểm tra dấu hiệu dữ liệu nhạy cảm (CCCD, mật khẩu, sao kê, miền Private...) để cảnh báo vì Telegram không E2EE
        norm_txt = strip_vietnamese_accents(f"{doc.get('title', '')} {doc.get('content', '')[:600]}".lower())
        sensitive_signals = ("cccd", "cmnd", "ho chieu", "mat khau", "password", "ma pin", "sao ke", "so tai khoan", "hop dong")
        looks_sensitive = (
            (dom and dom.get("default_sensitivity") == "private")
            or any(sig in norm_txt for sig in sensitive_signals)
        )

        kb = InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton("✅ Đúng rồi", callback_data=f"ok:{doc['id']}"),
                    InlineKeyboardButton("✏️ Đổi miền", callback_data=f"pickdom:{doc['id']}"),
                    InlineKeyboardButton("🗑️ Xóa", callback_data=f"del:{doc['id']}"),
                ]
            ]
        )
        msg = (
            f"📥 Đã lưu vào My2Brain (vùng Normal)\n"
            f"• Tiêu đề: {doc['title']}\n"
            f"• Miền: {dom_name} ({doc['primary_domain']})\n"
            f"• Lưu lúc: {doc['ingested_at'][:16].replace('T', ' ')}\n"
            f"• Mốc bắt đầu: {doc.get('effective_date') or doc['ingested_at'][:10]}"
        )
        if looks_sensitive:
            msg += (
                "\n\n⚠️ CẢNH BÁO BẢO MẬT: Nội dung này có dấu hiệu nhạy cảm (CCCD/tài chính/mật khẩu). "
                "Telegram Bot không có mã hóa đầu cuối (E2EE) — bạn nên xóa tin nhắn trên Telegram và nạp trực tiếp qua Web App cục bộ (vùng Private 🔒)."
            )
        await update.message.reply_text(msg, reply_markup=kb)

    async def _handle_callback(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self._is_authorized(update) or not update.callback_query:
            return
        q = update.callback_query
        await q.answer()
        data = q.data or ""

        if data.startswith("ok:"):
            doc_id = data.split(":", 1)[1]
            self.db.update_document(doc_id, {"status": "active", "change_note": "Duyệt qua Telegram"})
            await q.edit_message_text((q.message.text if q.message else "") + "\n\n✅ Đã xác nhận lưu.")
        elif data.startswith("del:"):
            doc_id = data.split(":", 1)[1]
            self.db.soft_delete_document(doc_id)
            await q.edit_message_text("🗑️ Đã chuyển mục này vào Thùng rác trong My2Brain.")
        elif data.startswith("pickdom:"):
            doc_id = data.split(":", 1)[1]
            domains = [d for d in self.db.list_domains() if d["default_sensitivity"] == "normal"]
            rows = []
            for i in range(0, len(domains), 2):
                rows.append(
                    [
                        InlineKeyboardButton(d["name"][:22], callback_data=f"setdom:{doc_id}:{d['slug']}")
                        for d in domains[i : i + 2]
                    ]
                )
            await q.edit_message_reply_markup(reply_markup=InlineKeyboardMarkup(rows))
        elif data.startswith("setdom:"):
            _, doc_id, slug = data.split(":", 2)
            doc = self.db.update_document(doc_id, {"primary_domain": slug, "status": "active", "change_note": "Đổi miền qua Telegram"})
            dom = self.db.get_domain(slug)
            await q.edit_message_text(
                f"✅ Đã chuyển *{doc['title'] if doc else doc_id}* sang miền *{dom['name'] if dom else slug}*.",
                parse_mode="Markdown",
            )
