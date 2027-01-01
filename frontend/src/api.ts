import type {
  AskResponse,
  BrainDocument,
  DashboardData,
  DomainItem,
  ReclassifySuggestion,
  Sensitivity,
  SettingsViewData,
  SystemStatus,
} from "./types";

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, init);
  if (!res.ok) {
    let msg = `Lỗi HTTP ${res.status}`;
    try {
      const data = await res.json();
      msg = data.detail || JSON.stringify(data);
    } catch {
      msg = await res.text();
    }
    throw new Error(msg);
  }
  return res.json() as Promise<T>;
}

export const api = {
  getStatus: () => request<SystemStatus>("/api/status"),

  getDashboard: (scope: "all" | "normal" | "private" = "all", daysAhead = 60) =>
    request<DashboardData>(`/api/dashboard?scope=${scope}&days_ahead=${daysAhead}`),

  getDigest: () => request<{ digest: string }>("/api/digest"),

  sendDigestTest: () => request<{ sent: boolean; digest: string }>("/api/digest/send-test", { method: "POST" }),

  // Domains CRUD
  listDomains: () => request<DomainItem[]>("/api/domains"),

  createDomain: (payload: {
    name: string;
    slug?: string;
    ai_description: string;
    examples: string[];
    default_sensitivity: Sensitivity;
    preferred_entities: string[];
    color?: string;
  }) =>
    request<DomainItem>("/api/domains", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),

  updateDomain: (
    slug: string,
    payload: Partial<{
      name: string;
      ai_description: string;
      examples: string[];
      default_sensitivity: Sensitivity;
      preferred_entities: string[];
      color: string;
      cascade_documents_sensitivity: boolean;
    }>
  ) =>
    request<DomainItem>(`/api/domains/${encodeURIComponent(slug)}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),

  deleteDomain: (slug: string, fallback = "05_knowledge") =>
    request<{ deleted: boolean }>(`/api/domains/${encodeURIComponent(slug)}?fallback_domain=${encodeURIComponent(fallback)}`, {
      method: "DELETE",
    }),

  previewReclassify: (slug: string) =>
    request<{
      domain: DomainItem;
      total_docs_in_db: number;
      stage1_candidates_scanned: number;
      stage2_engine: string;
      suggestions: ReclassifySuggestion[];
    }>(
      `/api/domains/${encodeURIComponent(slug)}/reclassify-preview`,
      { method: "POST" }
    ),

  applyReclassify: (moves: Array<{ doc_id: string; target_domain: string }>) =>
    request<{ moved: number }>("/api/domains/reclassify-apply", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ moves }),
    }),

  // Documents CRUD & Ingestion
  listDocuments: (params?: {
    domain?: string;
    sensitivity?: Sensitivity | "";
    status?: "active" | "review" | "trash" | "";
    search?: string;
  }) => {
    const qs = new URLSearchParams();
    if (params?.domain) qs.set("domain", params.domain);
    if (params?.sensitivity) qs.set("sensitivity", params.sensitivity);
    if (params?.status) qs.set("status", params.status);
    if (params?.search) qs.set("search", params.search);
    const query = qs.toString();
    return request<BrainDocument[]>(`/api/documents${query ? `?${query}` : ""}`);
  },

  getDocument: (id: string) => request<BrainDocument>(`/api/documents/${encodeURIComponent(id)}`),

  ingestText: (payload: {
    content: string;
    title?: string;
    primary_domain?: string;
    sensitivity?: Sensitivity;
    tags?: string[];
    effective_date?: string;
  }) =>
    request<BrainDocument>("/api/ingest/text", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),

  ingestFile: (formData: FormData) =>
    request<BrainDocument>("/api/ingest/file", {
      method: "POST",
      body: formData,
    }),

  updateDocument: (id: string, payload: Record<string, unknown>) =>
    request<BrainDocument>(`/api/documents/${encodeURIComponent(id)}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),

  softDeleteDocument: (id: string) =>
    request<{ trashed: boolean }>(`/api/documents/${encodeURIComponent(id)}`, { method: "DELETE" }),

  restoreDocument: (id: string) =>
    request<{ restored: boolean; doc: BrainDocument }>(`/api/documents/${encodeURIComponent(id)}/restore`, {
      method: "POST",
    }),

  purgeDocument: (id: string, deleteRawFile = true) =>
    request<{ purged: boolean }>(
      `/api/documents/${encodeURIComponent(id)}/purge?delete_raw_file=${deleteRawFile}`,
      { method: "DELETE" }
    ),

  reanalyzeDocument: (id: string) =>
    request<BrainDocument>(`/api/documents/${encodeURIComponent(id)}/reanalyze`, {
      method: "POST",
    }),

  updateTaskStatus: (taskId: string, status: "todo" | "doing" | "done" | "blocked") =>
    request<{ updated: boolean }>(`/api/tasks/${encodeURIComponent(taskId)}/status?status=${status}`, {
      method: "PATCH",
    }),

  // Ask
  ask: (payload: {
    question: string;
    scope: "all" | "normal" | "private";
    domain?: string;
    force_local?: boolean;
  }) =>
    request<AskResponse>("/api/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),

  // Settings
  getSettings: () => request<SettingsViewData>("/api/settings"),

  updateSettings: (payload: Record<string, unknown>) =>
    request<{ settings: SettingsViewData; status: Pick<SystemStatus, "ai" | "telegram"> }>("/api/settings", {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),

  restartTelegram: () =>
    request<SystemStatus["telegram"]>("/api/telegram/restart", { method: "POST" }),

  rebuildVault: () =>
    request<{ rebuilt_count: number; removed_stale: number }>("/api/vault/rebuild", { method: "POST" }),
};
