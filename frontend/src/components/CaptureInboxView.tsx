import React, { useEffect, useRef, useState } from "react";
import { Check, FileText, FileUp, Lock, PlusCircle, Shield, Trash2, Upload, X } from "lucide-react";
import { api } from "../api";
import type { BrainDocument, DomainItem, Sensitivity } from "../types";

interface CaptureInboxViewProps {
  domains: DomainItem[];
  reviewDocs: BrainDocument[];
  inboxDir: string;
  presetDomain?: string | null;
  presetSensitivity?: Sensitivity | null;
  onClearPreset?: () => void;
  onCreated: (doc: BrainDocument) => void;
  onOpenDoc: (docId: string) => void;
  onRefresh: () => void;
  onToast: (msg: string, isError?: boolean) => void;
}

interface StagedFile {
  id: string;
  file: File;
  previewUrl: string | null;
}

export const CaptureInboxView: React.FC<CaptureInboxViewProps> = ({
  domains,
  reviewDocs,
  inboxDir,
  presetDomain,
  presetSensitivity,
  onClearPreset,
  onCreated,
  onOpenDoc,
  onRefresh,
  onToast,
}) => {
  const [sensitivity, setSensitivity] = useState<Sensitivity>("normal");
  const [selectedDomain, setSelectedDomain] = useState("");
  const [autoUploadWhenAI, setAutoUploadWhenAI] = useState(true);

  const [title, setTitle] = useState("");
  const [content, setContent] = useState("");
  const [effectiveDate, setEffectiveDate] = useState("");
  const [tags, setTags] = useState("");
  const [saving, setSaving] = useState(false);

  // Staged files chờ người dùng điền đủ thông tin trước khi bấm Tải lên
  const [stagedFiles, setStagedFiles] = useState<StagedFile[]>([]);
  const [fileTitle, setFileTitle] = useState("");
  const [fileNote, setFileNote] = useState("");
  const [dragging, setDragging] = useState(false);
  const [uploading, setUploading] = useState(false);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    if (presetDomain) {
      setSelectedDomain(presetDomain);
      const found = domains.find((d) => d.slug === presetDomain);
      if (found) setSensitivity(found.default_sensitivity);
      else if (presetSensitivity) setSensitivity(presetSensitivity);
      onClearPreset?.();
    } else if (presetSensitivity) {
      setSensitivity(presetSensitivity);
      onClearPreset?.();
    }
  }, [presetDomain, presetSensitivity, domains, onClearPreset]);

  // Cleanup object URLs
  useEffect(() => {
    return () => {
      for (const sf of stagedFiles) {
        if (sf.previewUrl) URL.revokeObjectURL(sf.previewUrl);
      }
    };
  }, [stagedFiles]);

  const isAiAutoMode = selectedDomain === "";
  const shouldAutoUploadNow = isAiAutoMode && autoUploadWhenAI;

  const filteredDomains = domains.filter((d) =>
    sensitivity === "private" ? true : d.default_sensitivity === "normal" || selectedDomain === d.slug
  );

  const selectedDomainObj = domains.find((d) => d.slug === selectedDomain);

  const handleDomainPick = (slug: string) => {
    setSelectedDomain(slug);
    const found = domains.find((d) => d.slug === slug);
    if (found && found.default_sensitivity === "private") {
      setSensitivity("private");
    }
  };

  const handleSaveText = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!content.trim() || saving) return;
    setSaving(true);
    try {
      const doc = await api.ingestText({
        content: content.trim(),
        title: title.trim() || undefined,
        primary_domain: selectedDomain || undefined,
        sensitivity,
        effective_date: effectiveDate || undefined,
        tags: tags
          .split(",")
          .map((t) => t.trim())
          .filter(Boolean),
      });
      setTitle("");
      setContent("");
      setEffectiveDate("");
      setTags("");
      onCreated(doc);
      onToast(
        `Đã lưu "${doc.title}" vào miền ${doc.primary_domain} (${doc.sensitivity === "private" ? "Private 🔒" : "Normal"}).`
      );
    } catch (err: unknown) {
      onToast((err as Error).message, true);
    } finally {
      setSaving(false);
    }
  };

  const uploadFiles = async (files: File[]) => {
    if (!files.length) return;
    setUploading(true);
    try {
      let lastDoc: BrainDocument | null = null;
      for (const f of files) {
        const fd = new FormData();
        fd.append("file", f);
        if (files.length === 1 && fileTitle.trim()) fd.append("title", fileTitle.trim());
        if (fileNote.trim()) fd.append("note", fileNote.trim());
        if (selectedDomain) fd.append("primary_domain", selectedDomain);
        fd.append("sensitivity", sensitivity);
        if (tags.trim()) fd.append("tags", tags.trim());
        if (effectiveDate) fd.append("effective_date", effectiveDate);
        lastDoc = await api.ingestFile(fd);
      }
      // Clear staged queue & fields
      for (const sf of stagedFiles) {
        if (sf.previewUrl) URL.revokeObjectURL(sf.previewUrl);
      }
      setStagedFiles([]);
      setFileTitle("");
      setFileNote("");
      if (lastDoc) onCreated(lastDoc);
      onToast(`Đã nạp xong ${files.length} tệp vào My2Brain.`);
    } catch (err: unknown) {
      onToast((err as Error).message, true);
    } finally {
      setUploading(false);
    }
  };

  const handleFilesSelected = (fileList: FileList | File[]) => {
    const incoming = Array.from(fileList);
    if (!incoming.length) return;
    if (shouldAutoUploadNow) {
      // Chỉ tự động nạp ngay khi đang chọn "✨ Để AI tự phân loại" và bật tự động nạp
      uploadFiles(incoming);
      return;
    }
    // Khi đã chọn miền cụ thể (hoặc tắt auto-upload): xếp vào hàng chờ để người dùng điền đủ ghi chú/tiêu đề/thẻ rồi mới bấm Tải lên!
    const nextStaged: StagedFile[] = incoming.map((f) => ({
      id: `${f.name}-${f.size}-${Date.now()}-${Math.random()}`,
      file: f,
      previewUrl: f.type.startsWith("image/") ? URL.createObjectURL(f) : null,
    }));
    setStagedFiles((prev) => [...prev, ...nextStaged]);
    if (!fileTitle && incoming.length === 1) {
      setFileTitle(incoming[0].name.replace(/\.[^.]+$/, ""));
    }
  };

  const removeStagedFile = (id: string) => {
    setStagedFiles((prev) => {
      const target = prev.find((x) => x.id === id);
      if (target?.previewUrl) URL.revokeObjectURL(target.previewUrl);
      return prev.filter((x) => x.id !== id);
    });
  };

  const approveReview = async (docId: string, newDomain?: string) => {
    try {
      await api.updateDocument(docId, {
        status: "active",
        ...(newDomain ? { primary_domain: newDomain } : {}),
        change_note: "Duyệt phân loại từ Inbox Review",
      });
      onRefresh();
      onToast("Đã duyệt mục lưu trữ.");
    } catch (e: unknown) {
      onToast((e as Error).message, true);
    }
  };

  const trashReview = async (docId: string) => {
    try {
      await api.softDeleteDocument(docId);
      onRefresh();
      onToast("Đã chuyển vào Thùng rác.");
    } catch (e: unknown) {
      onToast((e as Error).message, true);
    }
  };

  return (
    <div className="stack-lg">
      <div className="page-header">
        <div>
          <h1 className="page-title">Nạp thông tin &amp; Duyệt phân loại</h1>
          <p className="page-desc">
            Khi để <strong>✨ AI tự phân loại</strong>, bạn có thể thả tệp để nạp ngay. Khi chọn <strong>miền cụ thể</strong>, tệp sẽ nằm ở hàng chờ để bạn điền đủ tiêu đề, ghi chú và thẻ rồi mới bấm tải lên.
          </p>
        </div>

        <div className="segmented">
          <button
            className={`seg-btn ${sensitivity === "normal" ? "active" : ""}`}
            onClick={() => setSensitivity("normal")}
          >
            <Shield size={13} /> Vùng Normal
          </button>
          <button
            className={`seg-btn ${sensitivity === "private" ? "active private-seg" : ""}`}
            onClick={() => setSensitivity("private")}
          >
            <Lock size={13} /> Vùng Private 🔒 (100% Local)
          </button>
        </div>
      </div>

      {/* Common metadata bar */}
      <div className={`panel ${sensitivity === "private" ? "private-panel" : ""}`}>
        <div className="grid-3">
          <div className="field">
            <label>Miền phân loại</label>
            <select
              className="select"
              value={selectedDomain}
              onChange={(e) => handleDomainPick(e.target.value)}
            >
              <option value="">✨ Để AI tự phân loại</option>
              {filteredDomains.map((d) => (
                <option key={d.slug} value={d.slug}>
                  {d.default_sensitivity === "private" ? "🔒 " : ""}
                  {d.name}
                </option>
              ))}
            </select>
          </div>

          <div className="field">
            <label>Ngày bắt đầu thực tế (tùy chọn — để tính "đã bao lâu")</label>
            <input
              type="date"
              className="input"
              value={effectiveDate}
              onChange={(e) => setEffectiveDate(e.target.value)}
            />
          </div>

          <div className="field">
            <label>Thẻ gắn thêm (cách nhau dấu phẩy)</label>
            <input
              className="input"
              placeholder="VD: thoi-khoa-bieu, bao-hanh, quan-trong"
              value={tags}
              onChange={(e) => setTags(e.target.value)}
            />
          </div>
        </div>
      </div>

      <div className="grid-2">
        {/* Dropzone any file */}
        <section className={`panel ${sensitivity === "private" ? "private-panel" : ""}`}>
          <div className="panel-header">
            <h2 className="panel-title">
              <FileUp size={17} /> Tải lên bất kỳ định dạng tệp nào
            </h2>
            <span className={`badge ${shouldAutoUploadNow ? "badge-normal" : "badge-warn"}`}>
              {shouldAutoUploadNow ? "Tự nạp ngay (AI)" : "Chờ điền đủ rồi tải lên"}
            </span>
          </div>

          <div className="stack-md">
            {isAiAutoMode && (
              <label className="row" style={{ fontSize: 12.5, cursor: "pointer", color: "var(--ink-secondary)" }}>
                <input
                  type="checkbox"
                  checked={autoUploadWhenAI}
                  onChange={(e) => setAutoUploadWhenAI(e.target.checked)}
                />
                <span>Tự động tải lên &amp; phân loại ngay khi thả tệp (chỉ áp dụng khi để AI tự phân loại)</span>
              </label>
            )}

            <div
              className={`dropzone ${dragging ? "dragging" : ""} ${sensitivity === "private" ? "private-drop" : ""}`}
              onDragOver={(e) => {
                e.preventDefault();
                setDragging(true);
              }}
              onDragLeave={() => setDragging(false)}
              onDrop={(e) => {
                e.preventDefault();
                setDragging(false);
                if (e.dataTransfer.files?.length) handleFilesSelected(e.dataTransfer.files);
              }}
              onClick={() => fileInputRef.current?.click()}
            >
              <Upload size={26} style={{ marginBottom: 8, color: "var(--accent)" }} />
              <div style={{ fontWeight: 600 }}>
                {uploading
                  ? "Đang đọc OCR, phân tích & lưu trữ tệp..."
                  : shouldAutoUploadNow
                  ? "Kéo thả tệp vào đây để AI tự phân loại & nạp ngay"
                  : "Kéo thả hoặc chọn tệp (sẽ giữ ở danh sách chờ để bạn điền ghi chú)"}
              </div>
              <div style={{ fontSize: 12.5, color: "var(--ink-muted)", marginTop: 6 }}>
                Hỗ trợ ảnh thời khóa biểu/hóa đơn (OCR cục bộ), PDF, Word, Excel, CSV, Ghi âm, Markdown, ICS và mọi tệp khác.
              </div>
              <input
                ref={fileInputRef}
                type="file"
                multiple
                style={{ display: "none" }}
                onChange={(e) => {
                  if (e.target.files?.length) handleFilesSelected(e.target.files);
                  e.target.value = "";
                }}
              />
            </div>

            {/* Staged files queue */}
            {stagedFiles.length > 0 && (
              <div className="stack-sm" style={{ padding: 12, background: "var(--bg-canvas)", borderRadius: 8, border: "1px solid var(--border)" }}>
                <div className="row-between">
                  <strong style={{ fontSize: 13 }}>
                    Tệp đang chờ tải lên ({stagedFiles.length})
                  </strong>
                  <button
                    type="button"
                    className="btn btn-sm"
                    onClick={() => setStagedFiles([])}
                  >
                    Bỏ chọn hết
                  </button>
                </div>

                {stagedFiles.map((sf) => (
                  <div key={sf.id} className="item-row" style={{ padding: "8px 10px", alignItems: "center" }}>
                    <div className="row" style={{ flex: 1 }}>
                      {sf.previewUrl ? (
                        <img
                          src={sf.previewUrl}
                          alt={sf.file.name}
                          style={{ width: 42, height: 42, objectFit: "cover", borderRadius: 5, border: "1px solid var(--border)" }}
                        />
                      ) : (
                        <FileText size={22} color="var(--accent)" />
                      )}
                      <div>
                        <div style={{ fontWeight: 600, fontSize: 13 }}>{sf.file.name}</div>
                        <div className="mono" style={{ fontSize: 11.5, color: "var(--ink-muted)" }}>
                          {(sf.file.size / 1024).toFixed(1)} KB
                        </div>
                      </div>
                    </div>
                    <button
                      type="button"
                      className="btn btn-sm btn-danger"
                      onClick={() => removeStagedFile(sf.id)}
                      aria-label="Xóa tệp khỏi hàng chờ"
                    >
                      <X size={13} />
                    </button>
                  </div>
                ))}
              </div>
            )}

            <div className="field">
              <label>Tiêu đề cho tệp (tùy chọn — dùng khi tải 1 tệp)</label>
              <input
                className="input"
                placeholder="VD: Thời khóa biểu học kỳ 2 năm 2027"
                value={fileTitle}
                onChange={(e) => setFileTitle(e.target.value)}
              />
            </div>

            <div className="field">
              <label>Ghi chú đi kèm tệp (tùy chọn — giúp tìm kiếm &amp; hỏi đáp chuẩn hơn)</label>
              <textarea
                className="textarea"
                rows={2}
                placeholder="VD: Thời khóa biểu học từ 01/2027 đến 06/2027, có lịch học các ngày thứ 2 đến thứ 7..."
                value={fileNote}
                onChange={(e) => setFileNote(e.target.value)}
              />
            </div>

            {stagedFiles.length > 0 && (
              <div className="row-between">
                <span style={{ fontSize: 12.5, color: "var(--ink-secondary)" }}>
                  Đích đến:{" "}
                  <strong>
                    {selectedDomainObj ? selectedDomainObj.name : "✨ AI tự phân loại"}
                  </strong>{" "}
                  ({sensitivity === "private" ? "Private 🔒" : "Normal"})
                </span>
                <button
                  type="button"
                  className={`btn ${sensitivity === "private" ? "btn-private" : "btn-primary"}`}
                  disabled={uploading}
                  onClick={() => uploadFiles(stagedFiles.map((s) => s.file))}
                >
                  <Upload size={14} />
                  {uploading ? "Đang tải lên..." : `Tải lên & Lưu (${stagedFiles.length} tệp)`}
                </button>
              </div>
            )}

            <div style={{ fontSize: 12, color: "var(--ink-muted)" }}>
              Mẹo: Bạn cũng có thể copy thẳng file vào thư mục{" "}
              <span className="mono">{inboxDir}</span> (hoặc <span className="mono">private/</span> cho tài liệu mật) để nạp ngầm tự động.
            </div>
          </div>
        </section>

        {/* Quick Text Note */}
        <section className={`panel ${sensitivity === "private" ? "private-panel" : ""}`}>
          <div className="panel-header">
            <h2 className="panel-title">
              <PlusCircle size={17} /> Ghi chú nhanh
            </h2>
          </div>

          <form className="stack-md" onSubmit={handleSaveText}>
            <div className="field">
              <label>Tiêu đề (tùy chọn — AI tự đặt nếu để trống)</label>
              <input
                className="input"
                placeholder="VD: Sinh nhật mẹ, Mục tiêu Q2/2027, Mua máy lọc không khí..."
                value={title}
                onChange={(e) => setTitle(e.target.value)}
              />
            </div>

            <div className="field">
              <label>Nội dung cần nhớ *</label>
              <textarea
                className="textarea"
                rows={7}
                required
                placeholder="Gõ tự nhiên như nhắn cho trợ lý... VD: Mua máy lọc không khí Sharp ngày 01/01/2027 giá 3.5 triệu bảo hành 12 tháng, serial SH88421."
                value={content}
                onChange={(e) => setContent(e.target.value)}
              />
            </div>

            <div className="row-between">
              <span style={{ fontSize: 12, color: "var(--ink-muted)" }}>
                Tự động ghi nhận đủ 4 mốc thời gian &amp; xuất Markdown.
              </span>
              <button
                type="submit"
                className={`btn ${sensitivity === "private" ? "btn-private" : "btn-primary"}`}
                disabled={saving || !content.trim()}
              >
                {saving ? "Đang phân loại..." : sensitivity === "private" ? "Lưu Private 🔒" : "Lưu vào Bộ não"}
              </button>
            </div>
          </form>
        </section>
      </div>

      {/* Review Queue */}
      <section className="panel">
        <div className="panel-header">
          <h2 className="panel-title">Hàng đợi duyệt phân loại (Inbox Review)</h2>
          <span className="badge badge-warn">{reviewDocs.length} mục chờ duyệt</span>
        </div>

        {reviewDocs.length === 0 ? (
          <div className="empty-state">
            Không có mục nào cần duyệt. Các mục có độ tin cậy cao đã tự động được xếp gọn vào Kho lưu trữ.
          </div>
        ) : (
          <div className="stack-sm">
            {reviewDocs.map((doc) => (
              <div
                key={doc.id}
                className={`item-row ${doc.sensitivity === "private" ? "private-row" : ""}`}
              >
                <div style={{ flex: 1, cursor: "pointer" }} onClick={() => onOpenDoc(doc.id)}>
                  <div style={{ fontWeight: 600 }}>
                    {doc.title}{" "}
                    <span className="badge badge-neutral mono">tin cậy {Math.round(doc.confidence * 100)}%</span>
                  </div>
                  <div style={{ fontSize: 12.5, color: "var(--ink-secondary)", marginTop: 4 }}>
                    {doc.summary}
                  </div>
                </div>

                <div className="row">
                  <select
                    className="select"
                    style={{ width: 175 }}
                    defaultValue={doc.primary_domain}
                    onChange={(e) => approveReview(doc.id, e.target.value)}
                  >
                    {domains.map((d) => (
                      <option key={d.slug} value={d.slug}>
                        {d.default_sensitivity === "private" ? "🔒 " : ""}
                        {d.name}
                      </option>
                    ))}
                  </select>
                  <button className="btn btn-sm btn-primary" onClick={() => approveReview(doc.id)}>
                    <Check size={14} /> Duyệt
                  </button>
                  <button className="btn btn-sm btn-danger" onClick={() => trashReview(doc.id)}>
                    <Trash2 size={14} />
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  );
};
