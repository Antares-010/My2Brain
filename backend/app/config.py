from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Literal
from dotenv import load_dotenv
from pydantic import BaseModel, Field

PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(PROJECT_ROOT / ".env")


class RuntimeSettings(BaseModel):
    """Cấu hình động có thể sửa trực tiếp trên Web UI và lưu xuống settings.json."""

    ai_mode: Literal["hybrid", "local_only"] = Field(
        default="hybrid",
        description="hybrid: Normal dùng Gemini/Ollama, Private khóa cứng 100% Local; local_only: toàn bộ 100% Offline",
    )
    gemini_api_key: str = Field(default="")
    gemini_model: str = Field(default="gemini-2.5-flash")
    ollama_base_url: str = Field(default="http://127.0.0.1:11434")
    ollama_model: str = Field(default="qwen2.5:7b")
    ollama_vision_model: str = Field(default="qwen2.5vl:7b")
    ollama_embed_model: str = Field(default="bge-m3")
    telegram_bot_token: str = Field(default="")
    allowed_telegram_user_id: str = Field(default="")
    daily_digest_hour: int = Field(default=8, ge=0, le=23)
    daily_digest_minute: int = Field(default=0, ge=0, le=59)
    enable_desktop_notifications: bool = Field(default=True)
    enable_inbox_watcher: bool = Field(default=True)
    auto_approve_confidence: float = Field(default=0.80, ge=0.0, le=1.0)
    timezone: str = Field(default="Asia/Ho_Chi_Minh")


class AppConfig:
    def __init__(self, data_dir: Path | None = None) -> None:
        raw_dir = data_dir or Path(os.getenv("MY2BRAIN_DATA_DIR", str(PROJECT_ROOT / "My2Brain_Data")))
        if not raw_dir.is_absolute():
            raw_dir = (PROJECT_ROOT / raw_dir).resolve()
        self.data_dir: Path = raw_dir
        self.inbox_dir: Path = self.data_dir / "00_Inbox"
        self.raw_archive_dir: Path = self.data_dir / "01_Raw_Archive"
        self.vault_dir: Path = self.data_dir / "02_Vault"
        self.trash_dir: Path = self.data_dir / "03_Trash"
        self.config_dir: Path = self.data_dir / "config"
        self.db_dir: Path = self.data_dir / "db"
        self.db_path: Path = self.db_dir / "brain.db"
        self.taxonomy_path: Path = self.config_dir / "taxonomy.yaml"
        self.settings_path: Path = self.config_dir / "settings.json"
        self.host: str = os.getenv("MY2BRAIN_HOST", "127.0.0.1")
        self.port: int = int(os.getenv("MY2BRAIN_PORT", "8000"))

        self.ensure_directories()
        self._settings = self._load_settings()

    def ensure_directories(self) -> None:
        for path in [
            self.data_dir,
            self.inbox_dir,
            self.raw_archive_dir,
            self.vault_dir,
            self.trash_dir,
            self.config_dir,
            self.db_dir,
        ]:
            path.mkdir(parents=True, exist_ok=True)

    def _defaults_from_env(self) -> RuntimeSettings:
        mode = os.getenv("MY2BRAIN_AI_MODE", "hybrid").strip().lower()
        if mode not in ("hybrid", "local_only"):
            mode = "hybrid"
        return RuntimeSettings(
            ai_mode=mode,  # type: ignore[arg-type]
            gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
            gemini_model=os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip(),
            ollama_base_url=os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434").strip(),
            ollama_model=os.getenv("OLLAMA_MODEL", "qwen2.5:7b").strip(),
            ollama_vision_model=os.getenv("OLLAMA_VISION_MODEL", "qwen2.5vl:7b").strip(),
            ollama_embed_model=os.getenv("OLLAMA_EMBED_MODEL", "bge-m3").strip(),
            telegram_bot_token=os.getenv("TELEGRAM_BOT_TOKEN", "").strip(),
            allowed_telegram_user_id=os.getenv("ALLOWED_TELEGRAM_USER_ID", "").strip(),
            daily_digest_hour=int(os.getenv("TELEGRAM_DAILY_DIGEST_HOUR", "8")),
            daily_digest_minute=int(os.getenv("TELEGRAM_DAILY_DIGEST_MINUTE", "0")),
            timezone=os.getenv("MY2BRAIN_TIMEZONE", "Asia/Ho_Chi_Minh").strip(),
        )

    def _load_settings(self) -> RuntimeSettings:
        defaults = self._defaults_from_env()
        if self.settings_path.exists():
            try:
                saved = json.loads(self.settings_path.read_text(encoding="utf-8"))
                merged = defaults.model_dump()
                merged.update({k: v for k, v in saved.items() if v is not None})
                return RuntimeSettings(**merged)
            except Exception:
                return defaults
        return defaults

    @property
    def settings(self) -> RuntimeSettings:
        return self._settings

    def update_settings(self, patch: dict) -> RuntimeSettings:
        current = self._settings.model_dump()
        for key, value in patch.items():
            if value is not None and key in current:
                current[key] = value
        self._settings = RuntimeSettings(**current)
        self.settings_path.write_text(
            json.dumps(self._settings.model_dump(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return self._settings

    def masked_settings(self) -> dict:
        data = self._settings.model_dump()
        data["has_gemini_api_key"] = bool(data["gemini_api_key"])
        data["has_telegram_bot_token"] = bool(data["telegram_bot_token"])
        data["gemini_api_key_preview"] = (
            f"{data['gemini_api_key'][:6]}...{data['gemini_api_key'][-4:]}"
            if len(data["gemini_api_key"]) > 12
            else ("***" if data["gemini_api_key"] else "")
        )
        data["telegram_bot_token_preview"] = (
            f"{data['telegram_bot_token'][:6]}...{data['telegram_bot_token'][-4:]}"
            if len(data["telegram_bot_token"]) > 12
            else ("***" if data["telegram_bot_token"] else "")
        )
        data.pop("gemini_api_key", None)
        data.pop("telegram_bot_token", None)
        data["data_dir"] = str(self.data_dir)
        data["vault_dir"] = str(self.vault_dir)
        data["inbox_dir"] = str(self.inbox_dir)
        return data


config = AppConfig()
