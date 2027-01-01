import React, { useEffect, useMemo, useState } from "react";
import {
  ArrowLeft,
  Calendar,
  ChevronRight,
  Clock,
  Edit3,
  FileText,
  FolderPlus,
  LayoutGrid,
  List,
  Lock,
  Plus,
  Search,
  Shield,
  Sparkles,
  Trash2,
  X,
} from "lucide-react";
import { api } from "../api";
import type { BrainDocument, DomainItem, ReclassifySuggestion, Sensitivity } from "../types";

interface DomainsViewProps {
  domains: DomainItem[];
  refreshTick: number;
  onRefresh: () => void;
  onOpenDoc: (docId: string) => void;
  onAddToDomain: (domainSlug: string, sensitivity: Sensitivity) => void;
  onToast: (msg: string, isError?: boolean) => void;
}

export const DomainsView: React.FC<DomainsViewProps> = ({
  domains,
  refreshTick,
  onRefresh,
  onOpenDoc,
  onAddToDomain,
  onToast,
}) => {
  const privateDomains = domains.filter((d) => d.default_sensitivity === "private");
  const normalDomains = domains.filter((d) => d.default_sensitivity === "normal");

  // Bộ sưu tập miền đang mở
  const [activeSlug, setActiveSlug] = useState<string | null>(null);
  const [collectionDocs, setCollectionDocs] = useState<BrainDocument[]>([]);
  const [loadingCollection, setLoadingCollection] = useState(false);
  const [colSearch, setColSearch] = useState("");
  const [colSort, setColSort] = useState<"newest" | "effective" | "title">("newest");
  const [colLayout, setColLayout] = useState<"grid" | "list">("grid");

  // Modal tạo / sửa miền
  const [modalOpen, setModalOpen] = useState(false);
  const [editingSlug, setEditingSlug] = useState<string | null>(null);
  const [name, setName] = useState("");
  const [aiDesc, setAiDesc] = useState("");
  const [examplesText, setExamplesText] = useState("");
  const [sensitivity, setSensitivity] = useState<Sensitivity>("normal");
  const [cascadeSens, setCascadeSens] = useState(true);
  const [saving, setSaving] = useState(false);

  // Reclassify preview modal (2-stage filtering)
  const [reclassDomain, setReclassDomain] = useState<DomainItem | null>(null);
  const [suggestions, setSuggestions] = useState<ReclassifySuggestion[]>([]);
  const [reclassStats, setReclassStats] = useState<{ total: number; scanned: number; engine: string } | null>(null);
  const [selectedDocIds, setSelectedDocIds] = useState<Record<string, boolean>>({});
  const [loadingReclass, setLoadingReclass] = useState(false);

  const activeDomain = useMemo(
    () => domains.find((d) => d.slug === activeSlug) || null,
    [domains, activeSlug]
  );

  useEffect(() => {
    if (!activeSlug) {
      setCollectionDocs([]);
      return;
    }
    let alive = true;
    setLoadingCollection(true);
    api
      .listDocuments({
        domain: activeSlug,
        search: colSearch.trim() || undefined,
      })
      .then((list) => {
        if (alive) setCollectionDocs(list);
      })
      .catch((e: unknown) => onToast((e as Error).message, true))
      .finally(() => alive && setLoadingCollection(false));
    return () => {
      alive = false;
    };
  }, [activeSlug, colSearch, refreshTick, onToast]);

  const sortedCollectionDocs = useMemo(() => {
    const copy = [...collectionDocs];
    if (colSort === "title") {
      copy.sort((a, b) => a.title.localeCompare(b.title, "vi"));
    } else if (colSort === "effective") {
      copy.sort((a, b) => (b.effective_date || b.ingested_at).localeCompare(a.effective_date || a.ingested_at));
    } else {
      copy.sort((a, b) => b.ingested_at.localeCompare(a.ingested_at));
    }
    return copy;
  }, [collectionDocs, colSort]);

  const openCreateModal = (defaultSens: Sensitivity) => {
    setEditingSlug(null);
    setName("");
    setAiDesc("");
    setExamplesText("");
    setSensitivity(defaultSens);
    setCascadeSens(true);
    setModalOpen(true);
  };

  const openEditModal = (d: DomainItem) => {
    setEditingSlug(d.slug);
    setName(d.name);
    setAiDesc(d.ai_description);
    setExamplesText((d.examples || []).join("\n"));
    setSensitivity(d.default_sensitivity);
    setCascadeSens(true);
    setModalOpen(true);
  };

  const handleSubmitDomain = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim() || !aiDesc.trim()) return;
    setSaving(true);
    const examples = examplesText
      .split("\n")
      .map((l) => l.trim())
      .filter(Boolean);
    try {
      if (editingSlug) {
        await api.updateDomain(editingSlug, {
          name: name.trim(),
          ai_description: aiDesc.trim(),
          examples,
          default_sensitivity: sensitivity,
          cascade_documents_sensitivity: cascadeSens,
        });
        onToast(`Đã cập nhật miền "${name}".`);
      } else {
        await api.createDomain({
          name: name.trim(),
          ai_description: aiDesc.trim(),
          examples,
          default_sensitivity: sensitivity,
          preferred_entities: ["notes", "date_events"],
          color: sensitivity === "private" ? "#9A3412" : "#1B5E4A",
        });
        onToast(`Đã tạo miền mới "${name}" trong vùng ${sensitivity === "private" ? "Private 🔒" : "Normal"}.`);
      }
      setModalOpen(false);
      onRefresh();
    } catch (err: unknown) {
      onToast((err as Error).message, true);
    } finally {
      setSaving(false);
    }
  };

  const handleDeleteDomain = async (d: DomainItem) => {
    if (
      !window.confirm(
        `Xóa miền "${d.name}"? Toàn bộ ${d.doc_count} tài liệu trong miền này sẽ được chuyển an toàn sang miền dự phòng (không bị mất dữ liệu).`
      )
    ) {
      return;
    }
    try {
      await api.deleteDomain(d.slug);
      if (activeSlug === d.slug) setActiveSlug(null);
      onRefresh();
      onToast(`Đã xóa miền "${d.name}".`);
    } catch (err: unknown) {
      onToast((err as Error).message, true);
    }
  };

  const handlePreviewReclassify = async (d: DomainItem) => {
    setReclassDomain(d);
    setLoadingReclass(true);
    setSuggestions([]);
    setReclassStats(null);
    try {
      const res = await api.previewReclassify(d.slug);
      setSuggestions(res.suggestions);
      setReclassStats({
        total: res.total_docs_in_db,
        scanned: res.stage1_candidates_scanned,
        engine: res.stage2_engine,
      });
      const initialSel: Record<string, boolean> = {};
      for (const s of res.suggestions) initialSel[s.doc_id] = true;
      setSelectedDocIds(initialSel);
    } catch (err: unknown) {
      onToast((err as Error).message, true);
    } finally {
      setLoadingReclass(false);
    }
  };

  const handleApplyReclassify = async () => {
    if (!reclassDomain) return;
    const moves = suggestions
      .filter((s) => selectedDocIds[s.doc_id])
      .map((s) => ({ doc_id: s.doc_id, target_domain: reclassDomain.slug }));
    if (!moves.length) {
      setReclassDomain(null);
      return;
    }
    try {
      const res = await api.applyReclassify(moves);
      onRefresh();
      setReclassDomain(null);
      onToast(`Đã chuyển ${res.moved} mục sang miền "${reclassDomain.name}".`);
    } catch (err: unknown) {
      onToast((err as Error).message, true);
    }
  };

  const quickTrashDoc = async (e: React.MouseEvent, docId: string) => {
    e.stopPropagation();
    try {
      await api.softDeleteDocument(docId);
      onRefresh();
      onToast("Đã chuyển mục vào Thùng rác.");
    } catch (err: unknown) {
      onToast((err as Error).message, true);
    }
  };

  const renderDomainCard = (d: DomainItem) => {
    const isPriv = d.default_sensitivity === "private";
    return (
      <div
        key={d.slug}
        className={`panel ${isPriv ? "private-panel" : ""}`}
        style={{ padding: 16, cursor: "pointer", transition: "border-color 0.14s ease" }}
        onClick={() => {
          setColSearch("");
          setActiveSlug(d.slug);
        }}
      >
        <div className="row-between" style={{ marginBottom: 8 }}>
          <div>
            <div className="row" style={{ gap: 6, fontWeight: 600, fontSize: 15.5 }}>
              <span>
                {isPriv ? "🔒 " : ""}
                {d.name}
              </span>
              <ChevronRight size={15} color="var(--ink-muted)" />
            </div>
            <div className="mono" style={{ color: "var(--ink-muted)", fontSize: 11.5, marginTop: 2 }}>
              {d.slug} · <strong>{d.doc_count} mục lưu trữ</strong>
            </div>
          </div>
          <span className={`badge ${isPriv ? "badge-private" : "badge-normal"}`}>
            {isPriv ? "Private 100% Local" : "Normal"}
          </span>
        </div>

        <p style={{ fontSize: 13, color: "var(--ink-secondary)", margin: "8px 0 10px" }}>
          {d.ai_description}
        </p>

        {d.examples.length > 0 && (
          <div style={{ fontSize: 12, color: "var(--ink-muted)", marginBottom: 12 }}>
            <strong>Ví dụ:</strong> {d.examples.slice(0, 2).join(" · ")}
          </div>
        )}

        <div className="row-between">
          <span style={{ fontSize: 12, fontWeight: 600, color: isPriv ? "var(--private-ink)" : "var(--accent)" }}>
            Mở bộ sưu tập →
          </span>
          <div className="row" onClick={(e) => e.stopPropagation()}>
            <button className="btn btn-sm" onClick={() => openEditModal(d)}>
              <Edit3 size={13} /> Sửa
            </button>
            <button className="btn btn-sm" onClick={() => handlePreviewReclassify(d)}>
              <Sparkles size={13} /> Quét cũ
            </button>
            <button className="btn btn-sm btn-danger" onClick={() => handleDeleteDomain(d)} title="Xóa miền">
              <Trash2 size={13} />
            </button>
          </div>
        </div>
      </div>
    );
  };

  return (
    <div className="stack-lg">
      {/* === VIEW B: BỘ SƯU TẬP CỦA 1 MIỀN CỤ THỂ === */}
      {activeDomain ? (
        <>
          <div className="page-header">
            <div>
              <button
                className="btn btn-sm"
                style={{ marginBottom: 10 }}
                onClick={() => setActiveSlug(null)}
              >
                <ArrowLeft size={14} /> Quay lại tất cả miền
              </button>
              <div className="row" style={{ gap: 10 }}>
                <h1 className="page-title">
                  {activeDomain.default_sensitivity === "private" ? "🔒 " : ""}
                  {activeDomain.name}
                </h1>
                <span
                  className={`badge ${
                    activeDomain.default_sensitivity === "private" ? "badge-private" : "badge-normal"
                  }`}
                >
                  {activeDomain.default_sensitivity === "private" ? "Private 100% Local" : "Normal"}
                </span>
                <span className="badge badge-neutral mono">{collectionDocs.length} mục</span>
              </div>
              <p className="page-desc">{activeDomain.ai_description}</p>
            </div>

            <div className="row">
              <button
                className={`btn ${activeDomain.default_sensitivity === "private" ? "btn-private" : "btn-primary"}`}
                onClick={() => onAddToDomain(activeDomain.slug, activeDomain.default_sensitivity)}
              >
                <Plus size={15} /> Thêm vào miền này
              </button>
              <button className="btn btn-sm" onClick={() => openEditModal(activeDomain)}>
                <Edit3 size={14} /> Sửa miền
              </button>
              <button className="btn btn-sm" onClick={() => handlePreviewReclassify(activeDomain)}>
                <Sparkles size={14} /> Quét dữ liệu cũ
              </button>
            </div>
          </div>

          {/* Collection toolbar */}
          <div className={`panel ${activeDomain.default_sensitivity === "private" ? "private-panel" : ""}`} style={{ padding: 14 }}>
            <div className="row-between">
              <div style={{ position: "relative", flex: 1, minWidth: 220 }}>
                <Search
                  size={15}
                  style={{ position: "absolute", left: 10, top: 11, color: "var(--ink-muted)" }}
                />
                <input
                  className="input"
                  style={{ paddingLeft: 34 }}
                  placeholder={`Tìm trong bộ sưu tập "${activeDomain.name}"...`}
                  value={colSearch}
                  onChange={(e) => setColSearch(e.target.value)}
                />
              </div>

              <div className="row">
                <select
                  className="select"
                  style={{ width: 170 }}
                  value={colSort}
                  onChange={(e) => setColSort(e.target.value as "newest" | "effective" | "title")}
                >
                  <option value="newest">Mới lưu nhất</option>
                  <option value="effective">Mốc thời gian mới nhất</option>
                  <option value="title">Tên A → Z</option>
                </select>

                <div className="segmented">
                  <button
                    className={`seg-btn ${colLayout === "grid" ? "active" : ""}`}
                    onClick={() => setColLayout("grid")}
                    title="Xem dạng bộ sưu tập (lưới thẻ)"
                  >
                    <LayoutGrid size={14} /> Lưới
                  </button>
                  <button
                    className={`seg-btn ${colLayout === "list" ? "active" : ""}`}
                    onClick={() => setColLayout("list")}
                    title="Xem dạng danh sách"
                  >
                    <List size={14} /> Danh sách
                  </button>
                </div>
              </div>
            </div>
          </div>

          {/* Collection Items */}
          {loadingCollection ? (
            <div className="empty-state">Đang tải bộ sưu tập...</div>
          ) : sortedCollectionDocs.length === 0 ? (
            <div className="empty-state">
              <div style={{ marginBottom: 12 }}>
                Chưa có mục lưu trữ nào trong bộ sưu tập <strong>{activeDomain.name}</strong>.
              </div>
              <button
                className={`btn ${activeDomain.default_sensitivity === "private" ? "btn-private" : "btn-primary"}`}
                onClick={() => onAddToDomain(activeDomain.slug, activeDomain.default_sensitivity)}
              >
                <Plus size={15} /> Thêm mục đầu tiên vào miền này
              </button>
            </div>
          ) : colLayout === "grid" ? (
            <div className="grid-3">
              {sortedCollectionDocs.map((doc) => {
                const isImg = doc.raw_file_path && doc.mime_type.startsWith("image/");
                return (
                  <article
                    key={doc.id}
                    className={`panel ${doc.sensitivity === "private" ? "private-panel" : ""}`}
                    style={{
                      padding: 14,
                      cursor: "pointer",
                      display: "flex",
                      flexDirection: "column",
                      gap: 10,
                    }}
                    onClick={() => onOpenDoc(doc.id)}
                  >
                    {isImg && (
                      <div
                        style={{
                          height: 140,
                          borderRadius: 6,
                          overflow: "hidden",
                          border: "1px solid var(--border)",
                          background: "var(--bg-canvas)",
                        }}
                      >
                        <img
                          src={`/api/documents/${encodeURIComponent(doc.id)}/raw`}
                          alt={doc.title}
                          style={{ width: "100%", height: "100%", objectFit: "cover" }}
                        />
                      </div>
                    )}

                    <div className="row-between" style={{ alignItems: "flex-start" }}>
                      <strong style={{ fontSize: 14, lineHeight: 1.35 }}>{doc.title}</strong>
                      <button
                        className="btn btn-sm btn-danger"
                        style={{ padding: "3px 6px" }}
                        onClick={(e) => quickTrashDoc(e, doc.id)}
                        title="Đưa vào Thùng rác"
                      >
                        <Trash2 size={12} />
                      </button>
                    </div>

                    <div style={{ fontSize: 12.5, color: "var(--ink-secondary)", flex: 1 }}>
                      {(doc.summary || doc.content).slice(0, 140)}
                      {(doc.summary || doc.content).length > 140 ? "..." : ""}
                    </div>

                    <div className="row" style={{ gap: 5 }}>
                      {doc.original_filename && (
                        <span className="badge badge-neutral" style={{ fontSize: 11 }}>
                          <FileText size={11} /> {doc.original_filename.slice(0, 18)}
                        </span>
                      )}
                      {doc.date_events.length > 0 && (
                        <span className="badge badge-warn" style={{ fontSize: 11 }}>
                          <Calendar size={11} /> {doc.date_events.length} ngày
                        </span>
                      )}
                      {doc.asset_warranties.length > 0 && (
                        <span className="badge badge-normal" style={{ fontSize: 11 }}>
                          🛡️ {doc.asset_warranties.length} BH
                        </span>
                      )}
                      {doc.tasks_goals.length > 0 && (
                        <span className="badge badge-ok" style={{ fontSize: 11 }}>
                          🎯 {doc.tasks_goals.length} việc
                        </span>
                      )}
                    </div>

                    <div
                      className="row"
                      style={{
                        fontSize: 11.5,
                        color: "var(--ink-muted)",
                        paddingTop: 8,
                        borderTop: "1px solid var(--border)",
                      }}
                    >
                      <Clock size={11} />
                      <span className="mono">{doc.effective_date || doc.ingested_at.slice(0, 10)}</span>
                      <span>· {doc.elapsed_effective.human_vi}</span>
                    </div>
                  </article>
                );
              })}
            </div>
          ) : (
            <div className="stack-sm">
              {sortedCollectionDocs.map((doc) => (
                <div
                  key={doc.id}
                  className={`item-row clickable ${doc.sensitivity === "private" ? "private-row" : ""}`}
                  onClick={() => onOpenDoc(doc.id)}
                >
                  <div style={{ flex: 1 }}>
                    <div className="row">
                      <strong>{doc.title}</strong>
                      {doc.original_filename && (
                        <span className="badge badge-neutral">
                          <FileText size={11} /> {doc.original_filename}
                        </span>
                      )}
                    </div>
                    <div style={{ fontSize: 13, color: "var(--ink-secondary)", marginTop: 4 }}>
                      {doc.summary || doc.content.slice(0, 180)}
                    </div>
                    <div className="row" style={{ fontSize: 12, color: "var(--ink-muted)", marginTop: 5 }}>
                      <Clock size={12} />
                      <span>
                        Lưu: <span className="mono">{doc.ingested_at.slice(0, 16).replace("T", " ")}</span> ·{" "}
                        <strong>{doc.elapsed_effective.human_vi}</strong>
                      </span>
                    </div>
                  </div>
                  <button className="btn btn-sm btn-danger" onClick={(e) => quickTrashDoc(e, doc.id)}>
                    <Trash2 size={13} />
                  </button>
                </div>
              ))}
            </div>
          )}
        </>
      ) : (
        /* === VIEW A: TỔNG QUAN TẤT CẢ CÁC MIỀN === */
        <>
          <div className="page-header">
            <div>
              <h1 className="page-title">Bộ sưu tập Miền (Private 🔒 &amp; Normal)</h1>
              <p className="page-desc">
                Bấm vào bất kỳ miền nào để mở toàn bộ kho lưu trữ thuộc miền đó như một bộ sưu tập riêng. Bạn có thể tự tạo thêm miền vào <strong>Private 🔒</strong> hoặc <strong>Normal</strong>.
              </p>
            </div>

            <div className="row">
              <button className="btn btn-private" onClick={() => openCreateModal("private")}>
                <Lock size={15} /> Thêm miền Private 🔒
              </button>
              <button className="btn btn-primary" onClick={() => openCreateModal("normal")}>
                <FolderPlus size={15} /> Thêm miền Normal
              </button>
            </div>
          </div>

          {/* Private Zone */}
          <section className="stack-md">
            <h2 className="panel-title" style={{ color: "var(--private-ink)", fontSize: 17 }}>
              <Lock size={18} /> Vùng Private 🔒 ({privateDomains.length} miền) — Khóa cứng 100% xử lý cục bộ
            </h2>
            <div className="grid-2">{privateDomains.map(renderDomainCard)}</div>
          </section>

          {/* Normal Zone */}
          <section className="stack-md">
            <h2 className="panel-title" style={{ color: "var(--accent)", fontSize: 17 }}>
              <Shield size={18} /> Vùng Normal ({normalDomains.length} miền) — Hybrid-Smart
            </h2>
            <div className="grid-2">{normalDomains.map(renderDomainCard)}</div>
          </section>
        </>
      )}

      {/* Create / Edit Domain Modal */}
      {modalOpen && (
        <div className="modal-center-backdrop" onClick={() => setModalOpen(false)}>
          <div className="modal-box" onClick={(e) => e.stopPropagation()}>
            <div className="drawer-head">
              <h3 style={{ margin: 0, fontFamily: "var(--font-display)", fontSize: 18 }}>
                {editingSlug ? "Chỉnh sửa miền" : "Tạo miền phân loại mới"}
              </h3>
              <button className="btn btn-sm" onClick={() => setModalOpen(false)}>
                <X size={15} />
              </button>
            </div>

            <form onSubmit={handleSubmitDomain}>
              <div className="drawer-body stack-md">
                <div className="field">
                  <label>Vùng bảo mật mặc định</label>
                  <div className="segmented">
                    <button
                      type="button"
                      className={`seg-btn ${sensitivity === "normal" ? "active" : ""}`}
                      onClick={() => setSensitivity("normal")}
                    >
                      <Shield size={13} /> Normal
                    </button>
                    <button
                      type="button"
                      className={`seg-btn ${sensitivity === "private" ? "active private-seg" : ""}`}
                      onClick={() => setSensitivity("private")}
                    >
                      <Lock size={13} /> Private 🔒 (100% Local)
                    </button>
                  </div>
                </div>

                <div className="field">
                  <label>Tên miền *</label>
                  <input
                    className="input"
                    required
                    placeholder="VD: Học tập & Thời khóa biểu, Sức khỏe, Xe cộ..."
                    value={name}
                    onChange={(e) => setName(e.target.value)}
                  />
                </div>

                <div className="field">
                  <label>Mô tả miền cho AI dễ hiểu *</label>
                  <textarea
                    className="textarea"
                    rows={3}
                    required
                    placeholder="Mô tả rõ những loại thông tin/file nào nên xếp vào miền này để AI phân loại chính xác..."
                    value={aiDesc}
                    onChange={(e) => setAiDesc(e.target.value)}
                  />
                </div>

                <div className="field">
                  <label>2–3 ví dụ mẫu (mỗi ví dụ 1 dòng — giúp AI phân loại chuẩn hơn)</label>
                  <textarea
                    className="textarea"
                    rows={3}
                    placeholder={"Thời khóa biểu học kỳ 2\nLịch thi cuối kỳ\nĐề cương ôn tập"}
                    value={examplesText}
                    onChange={(e) => setExamplesText(e.target.value)}
                  />
                </div>

                {editingSlug && (
                  <label className="row" style={{ fontSize: 13, cursor: "pointer" }}>
                    <input
                      type="checkbox"
                      checked={cascadeSens}
                      onChange={(e) => setCascadeSens(e.target.checked)}
                    />
                    <span>Áp dụng luôn vùng bảo mật ({sensitivity}) cho các mục hiện có trong miền này</span>
                  </label>
                )}
              </div>

              <div className="drawer-foot">
                <button type="button" className="btn" onClick={() => setModalOpen(false)}>
                  Hủy
                </button>
                <button
                  type="submit"
                  className={`btn ${sensitivity === "private" ? "btn-private" : "btn-primary"}`}
                  disabled={saving}
                >
                  {saving ? "Đang lưu..." : editingSlug ? "Lưu miền" : "Tạo miền mới"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Reclassify Preview Modal */}
      {reclassDomain && (
        <div className="modal-center-backdrop" onClick={() => setReclassDomain(null)}>
          <div className="modal-box" onClick={(e) => e.stopPropagation()}>
            <div className="drawer-head">
              <h3 style={{ margin: 0, fontFamily: "var(--font-display)", fontSize: 18 }}>
                Đề xuất chuyển dữ liệu cũ sang "{reclassDomain.name}"
              </h3>
              <button className="btn btn-sm" onClick={() => setReclassDomain(null)}>
                <X size={15} />
              </button>
            </div>

            <div className="drawer-body stack-sm">
              {reclassStats && (
                <div style={{ fontSize: 12, color: "var(--ink-secondary)", padding: "8px 10px", background: "var(--bg-canvas)", borderRadius: 6 }}>
                  Lọc 2 tầng: quét nhanh toàn kho <strong>{reclassStats.total}</strong> mục → rút gọn{" "}
                  <strong>{reclassStats.scanned}</strong> ứng viên (FTS5 + Vector) → thẩm định bằng{" "}
                  <span className="mono">{reclassStats.engine}</span>.
                </div>
              )}
              {loadingReclass ? (
                <div className="empty-state">Đang chạy lọc 2 tầng trên kho lưu trữ...</div>
              ) : suggestions.length === 0 ? (
                <div className="empty-state">Không tìm thấy mục cũ nào phù hợp hơn với miền này.</div>
              ) : (
                suggestions.map((s) => (
                  <label key={s.doc_id} className="item-row clickable">
                    <div className="row" style={{ alignItems: "flex-start" }}>
                      <input
                        type="checkbox"
                        checked={!!selectedDocIds[s.doc_id]}
                        onChange={(e) =>
                          setSelectedDocIds((prev) => ({ ...prev, [s.doc_id]: e.target.checked }))
                        }
                      />
                      <div>
                        <div style={{ fontWeight: 600 }}>{s.title}</div>
                        <div style={{ fontSize: 12, color: "var(--ink-muted)" }}>
                          Đang ở: <span className="mono">{s.current_domain}</span> → Đề xuất:{" "}
                          <span className="mono">{s.suggested_domain}</span>
                        </div>
                        {s.reason && (
                          <div style={{ fontSize: 12, color: "var(--accent)", marginTop: 3 }}>{s.reason}</div>
                        )}
                      </div>
                    </div>
                  </label>
                ))
              )}
            </div>

            <div className="drawer-foot">
              <button className="btn" onClick={() => setReclassDomain(null)}>
                Đóng
              </button>
              {suggestions.length > 0 && (
                <button className="btn btn-primary" onClick={handleApplyReclassify}>
                  Áp dụng chuyển đã chọn
                </button>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
