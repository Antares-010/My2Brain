export type Sensitivity = "normal" | "private";
export type DocStatus = "active" | "review" | "trash";

export interface DomainItem {
  slug: string;
  name: string;
  ai_description: string;
  examples: string[];
  default_sensitivity: Sensitivity;
  preferred_entities: string[];
  icon: string;
  color: string;
  is_system: boolean;
  doc_count: number;
  created_at: string;
  updated_at: string;
}

export interface ElapsedDuration {
  anchor_date: string | null;
  total_days: number | null;
  years: number;
  months: number;
  days: number;
  is_future: boolean;
  human_vi: string;
}

export interface DateEvent {
  id?: string;
  title: string;
  event_type: string;
  calendar_type: "solar" | "lunar";
  event_date: string;
  is_leap_month?: boolean;
  recurrence: "none" | "yearly" | "monthly" | "weekly";
  remind_before_days: number[];
  notes: string;
}

export interface AssetWarranty {
  id?: string;
  item_name: string;
  brand: string;
  serial_no: string;
  vendor: string;
  purchase_date: string | null;
  warranty_months: number | null;
  expiry_date: string | null;
  price_vnd: number | null;
  notes: string;
}

export interface TaskGoal {
  id?: string;
  title: string;
  target_year: number | null;
  quarter: string | null;
  due_date: string | null;
  status: "todo" | "doing" | "done" | "blocked";
  priority: "low" | "medium" | "high";
  project: string;
  notes: string;
}

export interface PreferenceFact {
  id?: string;
  person_name: string;
  category: string;
  sentiment: "like" | "dislike" | "neutral";
  detail: string;
  effective_date: string | null;
  valid_to?: string | null;
}

export interface HistoryEntry {
  id: number;
  action: string;
  change_note: string;
  snapshot: Record<string, unknown>;
  created_at: string;
}

export interface BrainDocument {
  id: string;
  sha256: string | null;
  title: string;
  summary: string;
  content: string;
  primary_domain: string;
  secondary_domains: string[];
  tags: string[];
  sensitivity: Sensitivity;
  status: DocStatus;
  confidence: number;
  source_channel: string;
  mime_type: string;
  original_filename: string | null;
  raw_file_path: string | null;
  markdown_path: string | null;
  ingested_at: string;
  source_created_at: string | null;
  effective_date: string | null;
  updated_at: string;
  deleted_at: string | null;
  elapsed_effective: ElapsedDuration;
  elapsed_ingested: ElapsedDuration;
  date_events: DateEvent[];
  asset_warranties: AssetWarranty[];
  tasks_goals: TaskGoal[];
  preferences: PreferenceFact[];
  history?: HistoryEntry[];
  ai_provider_used?: string;
  duplicate_detected?: boolean;
}

export interface DashboardData {
  today: string;
  horizon_date: string;
  counts: {
    total_active: number;
    total_private: number;
    total_normal: number;
    total_review: number;
    total_trash: number;
  };
  upcoming_events: Array<{
    id: string;
    doc_id: string;
    title: string;
    event_type: string;
    calendar_type: "solar" | "lunar";
    original_date: string;
    is_leap_month?: boolean;
    next_solar_date: string;
    days_left: number;
    recurrence: string;
    sensitivity: Sensitivity;
    doc_title: string;
  }>;
  warranties: Array<{
    id: string;
    doc_id: string;
    item_name: string;
    brand: string;
    serial_no: string;
    vendor: string;
    purchase_date: string | null;
    warranty_months: number | null;
    expiry_date: string | null;
    days_left: number | null;
    is_expiring_soon: boolean;
    is_expired: boolean;
    owned_duration: string | null;
    price_vnd: number | null;
    sensitivity: Sensitivity;
    has_file: boolean;
  }>;
  expiring_warranties_count: number;
  tasks: Array<{
    id: string;
    doc_id: string;
    title: string;
    target_year: number | null;
    quarter: string | null;
    due_date: string | null;
    status: "todo" | "doing" | "done" | "blocked";
    priority: "low" | "medium" | "high";
    project: string;
    sensitivity: Sensitivity;
  }>;
  yearly_progress: {
    year: number;
    total: number;
    done: number;
    percent: number;
  };
  preferences: Array<{
    id: string;
    doc_id: string;
    person_name: string;
    category: string;
    sentiment: "like" | "dislike" | "neutral";
    detail: string;
    effective_date: string | null;
    elapsed: string | null;
    sensitivity: Sensitivity;
  }>;
}

export interface AskCitation {
  doc_id: string;
  title: string;
  primary_domain: string;
  sensitivity: Sensitivity;
  ingested_at: string;
  effective_date: string | null;
  elapsed_human: string;
  snippet: string;
  raw_file_name: string | null;
}

export interface AskResponse {
  answer: string;
  route_used: string;
  ai_provider_used: string;
  privacy_enforced_local: boolean;
  citations: AskCitation[];
  structured_results: Record<string, unknown>;
}

export interface SystemStatus {
  ai: {
    ai_mode: "hybrid" | "local_only";
    gemini_ready: boolean;
    gemini_model: string;
    ollama_online: boolean;
    ollama_base_url: string;
    ollama_model: string;
    ollama_models_installed: string[];
    private_lane_engine: string;
    normal_lane_engine: string;
  };
  telegram: {
    configured: boolean;
    running: boolean;
    allowed_user_configured: boolean;
    last_error: string | null;
  };
  watcher_running: boolean;
  inbox_dir: string;
  vault_dir: string;
}

export interface SettingsViewData {
  ai_mode: "hybrid" | "local_only";
  gemini_model: string;
  ollama_base_url: string;
  ollama_model: string;
  ollama_vision_model: string;
  ollama_embed_model: string;
  allowed_telegram_user_id: string;
  daily_digest_hour: number;
  daily_digest_minute: number;
  enable_desktop_notifications: boolean;
  enable_inbox_watcher: boolean;
  auto_approve_confidence: number;
  timezone: string;
  has_gemini_api_key: boolean;
  has_telegram_bot_token: boolean;
  gemini_api_key_preview: string;
  telegram_bot_token_preview: string;
  data_dir: string;
  vault_dir: string;
  inbox_dir: string;
}

export interface ReclassifySuggestion {
  doc_id: string;
  title: string;
  current_domain: string;
  suggested_domain: string;
  sensitivity: Sensitivity;
  confidence: number;
  reason?: string;
  summary: string;
}
