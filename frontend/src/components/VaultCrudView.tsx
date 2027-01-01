import React, { useEffect, useState } from "react";
import { Clock, FileText, Lock, RotateCcw, Search, Trash2 } from "lucide-react";
import { api } from "../api";
import type { BrainDocument, DomainItem } from "../types";

interface VaultCrudViewProps {
  domains: DomainItem[];
  refreshTick: number;
  onOpenDoc: (docId: string) => void;
  onRefreshGlobal: () => void;
  onToast: (msg: string, isError?: boolean) => void;
}

type VaultFilterMode = "all" | "private" | "normal" | "review" | "trash";

export const VaultCrudView: React.FC<VaultCrudViewProps> = ({
  domains,
  refreshTick,
  onOpenDoc,
  onRefreshGlobal,
  onToast,
}) => {
  const [mode, setMode] = useState<VaultFilterMode>("all");
  const [domainFilter, setDomainFilter] = useState("");
  const [search, setSearch] = useState("");
  const [docs, setDocs] = useState<BrainDocument[]>([]);
  const [loading, setLoading] = useState(false);

  const loadDocs = async () => {
    setLoading(true);
    try {
      const list = await api.listDocuments({
        domain: domainFilter || undefined,
        sensitivity: mode === "private" ? "private" : mode === "normal" ? "normal" : "",
        status: mode === "trash" ? "trash" : mode === "review" ? "review" : "",
        search: search.trim() || undefined,
      });
      setDocs(list);
    } catch (e: unknown) {
      onToast((e as Error).message, true);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    const t = setTimeout(loadDocs, 150);
    return () => clearTimeout(t);
  }, [mode, domainFilter, search, refreshTick]);

  const domainNameMap = Object.fromEntries(domains.map((d) => [d.slug, d.name]));

  const quickTrash = async (e: React.MouseEvent, docId: string) => {
    e.stopPropagation();
    try {
      await api.softDeleteDocument(docId);
      onRefreshGlobal();
      onToast("Đã chuyển vào Thùng rác.");
    } catch (err: unknown) {
      onToast((err as Error).message, true);
    }
  };

  const quickRestore = async (e: React.MouseEvent, docId: string) => {
    e.stopPropagation();
    try {
      await api.restoreDocument(docId);
      onRefreshGlobal();
      onToast("Đã khôi phục mục lưu trữ.");
    } catch (err: unknown) {
      onToast((err as Error).message, true);
    }
  };

  const quickPurge = async (e: React.MouseEvent, docId: string) => {
    e.stopPropagation();
    if (!window.confirm("Xóa vĩnh viễn mục này cùng tệp gốc?")) return;
    try {
      await api.purgeDocument(docId, true);
      onRefreshGlobal();
      onToast("Đã xóa vĩnh viễn.");
    } catch (err: unknown) {
      onToast((err as Error).message, true);
    }
  };

  return (
    <div className="stack-lg">
      <div className="page-header">
        <div>
          <h1 className="page-title">Kho lưu trữ (Thêm · Sửa · Xóa)</h1>
          <p className="page-desc">
            Bấm vào bất kỳ mục nào để xem đủ 4 mốc thời gian, mở tệp gốc, chỉnh sửa nội dung/miền/vùng Private 🔒 hoặc khôi phục từ Thùng rác.
          </p>
        </div>

        <div className="segmented">
          <button className={`seg-btn ${mode === "all" ? "active" : ""}`} onClick={() => setMode("all")}>
            Tất cả
          </button>
          <button
            className={`seg-btn ${mode === "private" ? "active private-seg" : ""}`}
            onClick={() => setMode("private")}
          >
            <Lock size={13} /> Private 🔒
          </button>
          <button className={`seg-btn ${mode === "normal" ? "active" : ""}`} onClick={() => setMode("normal")}>
            Normal
          </button>
          <button className={`seg-btn ${mode === "review" ? "active" : ""}`} onClick={() => setMode("review")}>
            Chờ duyệt
          </button>
          <button className={`seg-btn ${mode === "trash" ? "active" : ""}`} onClick={() => setMode("trash")}>
            <Trash2 size={13} /> Thùng rác
          </button>
        </div>
      </div>

      {/* Filter toolbar */}
      <div className="panel" style={{ padding: 14 }}>
        <div className="row">
          <div style={{ position: "relative", flex: 1, minWidth: 220 }}>
            <Search
              size={15}
              style={{ position: "absolute", left: 10, top: 11, color: "var(--ink-muted)" }}
            />
            <input
              className="input"
              style={{ paddingLeft: 34 }}
              placeholder="Tìm theo tiêu đề, nội dung, thẻ (hỗ trợ cả tiếng Việt không dấu)..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
          </div>

          <select
            className="select"
            style={{ width: 230 }}
            value={domainFilter}
            onChange={(e) => setDomainFilter(e.target.value)}
          >
            <option value="">Tất cả các miền</option>
            {domains.map((d) => (
              <option key={d.slug} value={d.slug}>
                {d.default_sensitivity === "private" ? "🔒 " : ""}
                {d.name} ({d.doc_count})
              </option>
            ))}
          </select>
        </div>
      </div>

      {/* Document List */}
      {loading ? (
        <div className="empty-state">Đang tải danh sách...</div>
      ) : docs.length === 0 ? (
        <div className="empty-state">
          {mode === "trash" ? "Thùng rác đang trống." : "Chưa có mục lưu trữ nào khớp bộ lọc."}
        </div>
      ) : (
        <div className="stack-sm">
          {docs.map((doc) => (
            <div
              key={doc.id}
              className={`item-row clickable ${doc.sensitivity === "private" ? "private-row" : ""}`}
              onClick={() => onOpenDoc(doc.id)}
            >
              <div style={{ flex: 1 }}>
                <div className="row" style={{ gap: 8 }}>
                  <strong style={{ fontSize: 14.5 }}>{doc.title}</strong>
                  {doc.sensitivity === "private" ? (
                    <span className="badge badge-private">🔒 Private</span>
                  ) : (
                    <span className="badge badge-normal">Normal</span>
                  )}
                  <span className="badge badge-neutral">
                    {domainNameMap[doc.primary_domain] || doc.primary_domain}
                  </span>
                  {doc.original_filename && (
                    <span className="badge badge-neutral">
                      <FileText size={11} /> {doc.original_filename}
                    </span>
                  )}
                </div>

                <div style={{ fontSize: 13, color: "var(--ink-secondary)", marginTop: 5 }}>
                  {doc.summary || doc.content.slice(0, 180)}
                </div>

                <div className="row" style={{ fontSize: 12, color: "var(--ink-muted)", marginTop: 6 }}>
                  <Clock size={12} />
                  <span>
                    Lưu: <span className="mono">{doc.ingested_at.slice(0, 16).replace("T", " ")}</span>
                  </span>
                  <span>|</span>
                  <span>
                    Mốc: <span className="mono">{doc.effective_date || doc.ingested_at.slice(0, 10)}</span> (
                    <strong>{doc.elapsed_effective.human_vi}</strong>)
                  </span>
                  {doc.tags.map((tag) => (
                    <span key={tag} className="mono" style={{ color: "var(--accent)" }}>
                      #{tag}
                    </span>
                  ))}
                </div>
              </div>

              <div className="row">
                {mode === "trash" ? (
                  <>
                    <button className="btn btn-sm btn-primary" onClick={(e) => quickRestore(e, doc.id)}>
                      <RotateCcw size={13} /> Khôi phục
                    </button>
                    <button className="btn btn-sm btn-danger" onClick={(e) => quickPurge(e, doc.id)}>
                      <Trash2 size={13} /> Xóa hẳn
                    </button>
                  </>
                ) : (
                  <button className="btn btn-sm btn-danger" onClick={(e) => quickTrash(e, doc.id)} title="Đưa vào Thùng rác">
                    <Trash2 size={13} />
                  </button>
                )}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
};
