from __future__ import annotations

from typing import Any, Literal
from pydantic import BaseModel, Field

SensitivityLevel = Literal["normal", "private"]
DocStatus = Literal["active", "review", "trash", "pending_purge"]
CalendarType = Literal["solar", "lunar"]
RecurrenceType = Literal["none", "yearly", "monthly", "weekly"]
TaskStatus = Literal["todo", "doing", "done", "blocked"]
PriorityLevel = Literal["low", "medium", "high"]
SentimentType = Literal["like", "dislike", "neutral"]


# --- Domain Models ---
class DomainCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=80)
    slug: str | None = Field(default=None, max_length=64)
    ai_description: str = Field(..., min_length=3, max_length=1000)
    examples: list[str] = Field(default_factory=list)
    default_sensitivity: SensitivityLevel = Field(default="normal")
    preferred_entities: list[str] = Field(default_factory=lambda: ["notes"])
    icon: str = Field(default="folder")
    color: str = Field(default="#1B5E4A")


class DomainUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    ai_description: str | None = Field(default=None, min_length=3, max_length=1000)
    examples: list[str] | None = None
    default_sensitivity: SensitivityLevel | None = None
    preferred_entities: list[str] | None = None
    icon: str | None = None
    color: str | None = None
    cascade_documents_sensitivity: bool = Field(
        default=False,
        description="Nếu True, cập nhật luôn sensitivity cho các tài liệu hiện có thuộc miền này",
    )


class DomainOut(BaseModel):
    slug: str
    name: str
    ai_description: str
    examples: list[str]
    default_sensitivity: SensitivityLevel
    preferred_entities: list[str]
    icon: str
    color: str
    is_system: bool
    doc_count: int = 0
    created_at: str
    updated_at: str


# --- Extracted Entity Models ---
class DateEventIn(BaseModel):
    title: str
    event_type: str = Field(default="reminder")  # birthday, anniversary, memorial, expiry, appointment, reminder
    calendar_type: CalendarType = Field(default="solar")
    event_date: str  # YYYY-MM-DD (với Âm lịch: lưu ngày/tháng Âm lịch gốc)
    is_leap_month: bool = Field(default=False)
    recurrence: RecurrenceType = Field(default="none")
    remind_before_days: list[int] = Field(default_factory=lambda: [7, 1])
    notes: str = ""


class AssetWarrantyIn(BaseModel):
    item_name: str
    brand: str = ""
    serial_no: str = ""
    vendor: str = ""
    purchase_date: str | None = None  # YYYY-MM-DD
    warranty_months: int | None = None
    expiry_date: str | None = None  # YYYY-MM-DD
    price_vnd: float | None = None
    notes: str = ""


class TaskGoalIn(BaseModel):
    title: str
    target_year: int | None = None
    quarter: str | None = None  # Q1, Q2, Q3, Q4
    due_date: str | None = None  # YYYY-MM-DD
    status: TaskStatus = Field(default="todo")
    priority: PriorityLevel = Field(default="medium")
    project: str = ""
    notes: str = ""


class PreferenceFactIn(BaseModel):
    person_name: str = Field(default="Bản thân")
    category: str = Field(default="chung")
    sentiment: SentimentType = Field(default="like")
    detail: str
    effective_date: str | None = None


class ExtractedEntitiesBundle(BaseModel):
    date_events: list[DateEventIn] = Field(default_factory=list)
    asset_warranties: list[AssetWarrantyIn] = Field(default_factory=list)
    tasks_goals: list[TaskGoalIn] = Field(default_factory=list)
    preferences: list[PreferenceFactIn] = Field(default_factory=list)


# --- Document CRUD & Ingest Models ---
class TextIngestRequest(BaseModel):
    content: str = Field(..., min_length=1)
    title: str | None = None
    primary_domain: str | None = None
    sensitivity: SensitivityLevel | None = None
    tags: list[str] = Field(default_factory=list)
    effective_date: str | None = None
    source_channel: str = Field(default="web")


class DocumentUpdate(BaseModel):
    title: str | None = None
    summary: str | None = None
    content: str | None = None
    primary_domain: str | None = None
    secondary_domains: list[str] | None = None
    tags: list[str] | None = None
    sensitivity: SensitivityLevel | None = None
    effective_date: str | None = None
    status: DocStatus | None = None
    change_note: str | None = None
    date_events: list[DateEventIn] | None = None
    asset_warranties: list[AssetWarrantyIn] | None = None
    tasks_goals: list[TaskGoalIn] | None = None
    preferences: list[PreferenceFactIn] | None = None


class AskRequest(BaseModel):
    question: str = Field(..., min_length=1)
    scope: Literal["all", "normal", "private"] = Field(default="all")
    domain: str | None = None
    force_local: bool = Field(default=False)


class AskCitation(BaseModel):
    doc_id: str
    title: str
    primary_domain: str
    sensitivity: SensitivityLevel
    ingested_at: str
    effective_date: str | None
    elapsed_human: str
    snippet: str
    raw_file_name: str | None = None


class AskResponse(BaseModel):
    answer: str
    route_used: str
    ai_provider_used: str
    privacy_enforced_local: bool
    citations: list[AskCitation] = Field(default_factory=list)
    structured_results: dict[str, Any] = Field(default_factory=dict)


class SettingsPatch(BaseModel):
    ai_mode: Literal["hybrid", "local_only"] | None = None
    gemini_api_key: str | None = None
    gemini_model: str | None = None
    ollama_base_url: str | None = None
    ollama_model: str | None = None
    ollama_vision_model: str | None = None
    ollama_embed_model: str | None = None
    telegram_bot_token: str | None = None
    allowed_telegram_user_id: str | None = None
    daily_digest_hour: int | None = None
    daily_digest_minute: int | None = None
    enable_desktop_notifications: bool | None = None
    enable_inbox_watcher: bool | None = None
    auto_approve_confidence: float | None = None


class ReclassifyApplyRequest(BaseModel):
    moves: list[dict[str, str]]  # [{"doc_id": "...", "target_domain": "..."}]
