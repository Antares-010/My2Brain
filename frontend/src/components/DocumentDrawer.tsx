import React, { useEffect, useState } from "react";
import {
  Clock,
  Download,
  History,
  Lock,
  Plus,
  RotateCcw,
  Save,
  Trash2,
  X,
} from "lucide-react";
import { api } from "../api";
import type {
  AssetWarranty,
  BrainDocument,
  DateEvent,
  DomainItem,
  PreferenceFact,
  Sensitivity,
  TaskGoal,
} from "../types";

interface DocumentDrawerProps {
  docId: string | null;
  domains: DomainItem[];
  onClose: () => void;
  onChanged: () => void;
  onToast: (msg: string, isError?: boolean) => void;
}

export const DocumentDrawer: React.FC<DocumentDrawerProps> = ({
  docId,
  domains,
  onClose,
  onChanged,
  onToast,
}) => {
  const [doc, setDoc] = useState<BrainDocument | null>(null);
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [reanalyzing, setReanalyzing] = useState(false);

  // Editable form state
  const [title, setTitle] = useState("");
  const [summary, setSummary] = useState("");
  const [content, setContent] = useState("");
  const [primaryDomain, setPrimaryDomain] = useState("");
  const [sensitivity, setSensitivity] = useState<Sensitivity>("normal");
  const [effectiveDate, setEffectiveDate] = useState("");
  const [tagsStr, setTagsStr] = useState("");
  const [changeNote, setChangeNote] = useState("");

  const [dateEvents, setDateEvents] = useState<DateEvent[]>([]);
  const [warranties, setWarranties] = useState<AssetWarranty[]>([]);
  const [tasks, setTasks] = useState<TaskGoal[]>([]);
  const [prefs, setPrefs] = useState<PreferenceFact[]>([]);

  useEffect(() => {
    if (!docId) {
      setDoc(null);
      return;
    }
    let active = true;
    setLoading(true);
    api
      .getDocument(docId)
      .then((d) => {
        if (!active) return;
        setDoc(d);
        setTitle(d.title);
        setSummary(d.summary);
        setContent(d.content);
        setPrimaryDomain(d.primary_domain);
        setSensitivity(d.sensitivity);
        setEffectiveDate(d.effective_date || "");
        setTagsStr((d.tags || []).join(", "));
        setChangeNote("");
        setDateEvents(d.date_events || []);
        setWarranties(d.asset_warranties || []);
        setTasks(d.tasks_goals || []);
        setPrefs(d.preferences || []);
      })
      .catch((e: unknown) => onToast((e as Error).message, true))
      .finally(() => active && setLoading(false));
    return () => {
      active = false;
    };
  }, [docId, onToast]);

  if (!docId) return null;

  const handleSave = async () => {
    if (!doc) return;
    setSaving(true);
    try {
      const updated = await api.updateDocument(doc.id, {
        title,
        summary,
        content,
        primary_domain: primaryDomain,
        sensitivity,
        effective_date: effectiveDate || null,
        tags: tagsStr
          .split(",")
          .map((t) => t.trim())
          .filter(Boolean),
        change_note: changeNote.trim() || undefined,
        date_events: dateEvents,
        asset_warranties: warranties,
        tasks_goals: tasks,
        preferences: prefs,
      });
      setDoc(updated);
      setChangeNote("");
      onChanged();
      onToast("Đã lưu thay đổi & đồng bộ lại Vault + tìm kiếm.");
    } catch (e: unknown) {
      onToast((e as Error).message, true);
    } finally {
      setSaving(false);
    }
  };

  const handleSoftDelete = async () => {
    if (!doc) return;
    try {
      await api.softDeleteDocument(doc.id);
      onChanged();
      onToast("Đã chuyển vào Thùng rác (có thể khôi phục).");
      onClose();
    } catch (e: unknown) {
      onToast((e as Error).message, true);
    }
  };

  const handleRestore = async () => {
    if (!doc) return;
    try {
      await api.restoreDocument(doc.id);
      onChanged();
      onToast("Đã khôi phục mục lưu trữ.");
      onClose();
    } catch (e: unknown) {
      onToast((e as Error).message, true);
    }
  };

  const handlePurge = async () => {
    if (!doc) return;
    if (!window.confirm("Xóa vĩnh viễn mục này khỏi SQLite, Markdown Vault và cả tệp gốc? Hành động này không thể hoàn tác.")) {
      return;
    }
    try {
      await api.purgeDocument(doc.id, true);
      onChanged();
      onToast("Đã xóa vĩnh viễn hoàn toàn.");
      onClose();
    } catch (e: unknown) {
      onToast((e as Error).message, true);
    }
  };

  const handleReanalyze = async () => {
    if (!doc || reanalyzing) return;
    setReanalyzing(true);
    try {
      const updated = await api.reanalyzeDocument(doc.id);
      setDoc(updated);
      setSummary(updated.summary);
      setContent(updated.content);
      onChanged();
      onToast("Đã quét OCR & phân tích lại nội dung tệp thành công!");
    } catch (e: unknown) {
      onToast((e as Error).message, true);
    } finally {
      setReanalyzing(false);
    }
  };

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="drawer-sheet" onClick={(e) => e.stopPropagation()}>
        <div className="drawer-head">
          <div className="row">
            <h2 style={{ margin: 0, fontSize: 17, fontFamily: "var(--font-display)" }}>
              Chi tiết &amp; Chỉnh sửa lưu trữ
            </h2>
            {doc && (
              <span className={`badge ${sensitivity === "private" ? "badge-private" : "badge-normal"}`}>
                {sensitivity === "private" ? "🔒 Private (100% Local)" : "Normal"}
              </span>
            )}
          </div>
          <button className="btn btn-sm" onClick={onClose} aria-label="Đóng">
            <X size={16} />
          </button>
        </div>

        <div className="drawer-body">
          {loading || !doc ? (
            <div className="empty-state">Đang tải dữ liệu...</div>
          ) : (
            <div className="stack-md">
              {/* 4 Timestamps + Elapsed duration card */}
              <div className="time-grid">
                <div>
                  <div style={{ fontSize: 11.5, color: "var(--ink-muted)" }}>1. Lưu vào My2Brain lúc</div>
                  <div className="mono">{doc.ingested_at.slice(0, 19).replace("T", " ")}</div>
                  <div style={{ fontSize: 12, color: "var(--ink-secondary)" }}>{doc.elapsed_ingested.human_vi}</div>
                </div>
                <div>
                  <div style={{ fontSize: 11.5, color: "var(--ink-muted)" }}>2. Mốc bắt đầu thực tế ("đã bao lâu")</div>
                  <div className="mono">{doc.effective_date || "Theo ngày lưu"}</div>
                  <div style={{ fontSize: 12, color: "var(--accent)", fontWeight: 600 }}>
                    <Clock size={11} style={{ verticalAlign: "middle", marginRight: 4 }} />
                    {doc.elapsed_effective.human_vi}
                  </div>
                </div>
                <div>
                  <div style={{ fontSize: 11.5, color: "var(--ink-muted)" }}>3. Thời điểm tạo file gốc (EXIF/Meta)</div>
                  <div className="mono">{doc.source_created_at ? doc.source_created_at.slice(0, 19).replace("T", " ") : "Không có"}</div>
                </div>
                <div>
                  <div style={{ fontSize: 11.5, color: "var(--ink-muted)" }}>4. Cập nhật gần nhất</div>
                  <div className="mono">{doc.updated_at.slice(0, 19).replace("T", " ")}</div>
                </div>
              </div>

              {/* Raw File Preview / Download */}
              {doc.raw_file_path && (
                <div className="item-row">
                  <div>
                    <div style={{ fontWeight: 600, fontSize: 13 }}>Tệp gốc đính kèm: {doc.original_filename}</div>
                    <div className="mono" style={{ color: "var(--ink-muted)" }}>{doc.mime_type}</div>
                  </div>
                  <div className="row">
                    <button
                      className="btn btn-sm"
                      disabled={reanalyzing}
                      onClick={handleReanalyze}
                      title="Chạy lại OCR cục bộ / AI Vision để trích xuất chữ trong ảnh hoặc tệp"
                    >
                      {reanalyzing ? "Đang quét..." : "🔍 Quét đọc lại tệp"}
                    </button>
                    <a
                      className="btn btn-sm btn-primary"
                      href={`/api/documents/${encodeURIComponent(doc.id)}/raw`}
                      target="_blank"
                      rel="noreferrer"
                    >
                      <Download size={14} /> Mở / Tải
                    </a>
                  </div>
                </div>
              )}

              {/* Image inline preview */}
              {doc.raw_file_path && doc.mime_type.startsWith("image/") && (
                <div style={{ border: "1px solid var(--border)", borderRadius: 8, padding: 8, textAlign: "center" }}>
                  <img
                    src={`/api/documents/${encodeURIComponent(doc.id)}/raw`}
                    alt={doc.title}
                    style={{ maxWidth: "100%", maxHeight: 280, borderRadius: 6 }}
                  />
                </div>
              )}

              {/* Core Editable Fields */}
              <div className="field">
                <label>Tiêu đề</label>
                <input className="input" value={title} onChange={(e) => setTitle(e.target.value)} />
              </div>

              <div className="grid-3">
                <div className="field">
                  <label>Miền chính</label>
                  <select className="select" value={primaryDomain} onChange={(e) => setPrimaryDomain(e.target.value)}>
                    {domains.map((d) => (
                      <option key={d.slug} value={d.slug}>
                        {d.default_sensitivity === "private" ? "🔒 " : ""}
                        {d.name}
                      </option>
                    ))}
                  </select>
                </div>

                <div className="field">
                  <label>Vùng bảo mật</label>
                  <select
                    className="select"
                    value={sensitivity}
                    onChange={(e) => setSensitivity(e.target.value as Sensitivity)}
                  >
                    <option value="normal">Normal (Hybrid-Smart)</option>
                    <option value="private">🔒 Private (Khóa 100% Local)</option>
                  </select>
                </div>

                <div className="field">
                  <label>Mốc ngày thực tế</label>
                  <input
                    type="date"
                    className="input"
                    value={effectiveDate}
                    onChange={(e) => setEffectiveDate(e.target.value)}
                  />
                </div>
              </div>

              <div className="field">
                <label>Tóm tắt</label>
                <textarea className="textarea" rows={2} value={summary} onChange={(e) => setSummary(e.target.value)} />
              </div>

              <div className="field">
                <label>Nội dung đầy đủ</label>
                <textarea className="textarea" rows={5} value={content} onChange={(e) => setContent(e.target.value)} />
              </div>

              <div className="field">
                <label>Thẻ (cách nhau dấu phẩy)</label>
                <input className="input" value={tagsStr} onChange={(e) => setTagsStr(e.target.value)} />
              </div>

              {/* Structured Entities Editors */}
              <div className="panel" style={{ padding: 14 }}>
                <div className="row-between" style={{ marginBottom: 8 }}>
                  <strong style={{ fontSize: 13 }}>Ngày cần nhớ / Hết hạn ({dateEvents.length})</strong>
                  <button
                    className="btn btn-sm"
                    onClick={() =>
                      setDateEvents((prev) => [
                        ...prev,
                        {
                          title: title || "Sự kiện mới",
                          event_type: "reminder",
                          calendar_type: "solar",
                          event_date: effectiveDate || new Date().toISOString().slice(0, 10),
                          is_leap_month: false,
                          recurrence: "none",
                          remind_before_days: [7, 1],
                          notes: "",
                        },
                      ])
                    }
                  >
                    <Plus size={13} /> Thêm ngày
                  </button>
                </div>
                <div className="stack-sm">
                  {dateEvents.map((ev, i) => (
                    <div key={i} className="row" style={{ gap: 6 }}>
                      <input
                        className="input"
                        style={{ flex: 2 }}
                        value={ev.title}
                        onChange={(e) =>
                          setDateEvents((arr) => arr.map((x, idx) => (idx === i ? { ...x, title: e.target.value } : x)))
                        }
                      />
                      <input
                        type="date"
                        className="input"
                        style={{ width: 145 }}
                        value={ev.event_date}
                        onChange={(e) =>
                          setDateEvents((arr) =>
                            arr.map((x, idx) => (idx === i ? { ...x, event_date: e.target.value } : x))
                          )
                        }
                      />
                      <select
                        className="select"
                        style={{ width: 105 }}
                        value={ev.calendar_type}
                        onChange={(e) =>
                          setDateEvents((arr) =>
                            arr.map((x, idx) =>
                              idx === i
                                ? {
                                    ...x,
                                    calendar_type: e.target.value as "solar" | "lunar",
                                    is_leap_month: e.target.value === "lunar" ? !!x.is_leap_month : false,
                                  }
                                : x
                            )
                          )
                        }
                      >
                        <option value="solar">Dương</option>
                        <option value="lunar">Âm lịch (VN)</option>
                      </select>
                      {ev.calendar_type === "lunar" && (
                        <label className="row" style={{ gap: 4, fontSize: 12, whiteSpace: "nowrap" }}>
                          <input
                            type="checkbox"
                            checked={!!ev.is_leap_month}
                            onChange={(e) =>
                              setDateEvents((arr) =>
                                arr.map((x, idx) => (idx === i ? { ...x, is_leap_month: e.target.checked } : x))
                              )
                            }
                          />
                          <span>Nhuận</span>
                        </label>
                      )}
                      <select
                        className="select"
                        style={{ width: 105 }}
                        value={ev.recurrence}
                        onChange={(e) =>
                          setDateEvents((arr) =>
                            arr.map((x, idx) =>
                              idx === i
                                ? { ...x, recurrence: e.target.value as "none" | "yearly" | "monthly" | "weekly" }
                                : x
                            )
                          )
                        }
                      >
                        <option value="none">1 lần</option>
                        <option value="yearly">Hàng năm</option>
                        <option value="monthly">Hàng tháng</option>
                      </select>
                      <button
                        className="btn btn-sm btn-danger"
                        onClick={() => setDateEvents((arr) => arr.filter((_, idx) => idx !== i))}
                      >
                        <X size={13} />
                      </button>
                    </div>
                  ))}
                </div>
              </div>

              <div className="panel" style={{ padding: 14 }}>
                <div className="row-between" style={{ marginBottom: 8 }}>
                  <strong style={{ fontSize: 13 }}>Tài sản &amp; Bảo hành ({warranties.length})</strong>
                  <button
                    className="btn btn-sm"
                    onClick={() =>
                      setWarranties((prev) => [
                        ...prev,
                        {
                          item_name: title || "Thiết bị mới",
                          brand: "",
                          serial_no: "",
                          vendor: "",
                          purchase_date: effectiveDate || new Date().toISOString().slice(0, 10),
                          warranty_months: 12,
                          expiry_date: null,
                          price_vnd: null,
                          notes: "",
                        },
                      ])
                    }
                  >
                    <Plus size={13} /> Thêm bảo hành
                  </button>
                </div>
                <div className="stack-sm">
                  {warranties.map((w, i) => (
                    <div key={i} className="stack-sm" style={{ padding: 8, background: "var(--bg-canvas)", borderRadius: 6 }}>
                      <div className="row">
                        <input
                          className="input"
                          style={{ flex: 2 }}
                          placeholder="Tên sản phẩm"
                          value={w.item_name}
                          onChange={(e) =>
                            setWarranties((arr) => arr.map((x, idx) => (idx === i ? { ...x, item_name: e.target.value } : x)))
                          }
                        />
                        <input
                          className="input"
                          style={{ flex: 1 }}
                          placeholder="Serial"
                          value={w.serial_no}
                          onChange={(e) =>
                            setWarranties((arr) => arr.map((x, idx) => (idx === i ? { ...x, serial_no: e.target.value } : x)))
                          }
                        />
                        <button
                          className="btn btn-sm btn-danger"
                          onClick={() => setWarranties((arr) => arr.filter((_, idx) => idx !== i))}
                        >
                          <X size={13} />
                        </button>
                      </div>
                      <div className="row">
                        <input
                          type="date"
                          className="input"
                          style={{ flex: 1 }}
                          value={w.purchase_date || ""}
                          onChange={(e) =>
                            setWarranties((arr) =>
                              arr.map((x, idx) => (idx === i ? { ...x, purchase_date: e.target.value || null } : x))
                            )
                          }
                        />
                        <input
                          type="date"
                          className="input"
                          style={{ flex: 1 }}
                          value={w.expiry_date || ""}
                          onChange={(e) =>
                            setWarranties((arr) =>
                              arr.map((x, idx) => (idx === i ? { ...x, expiry_date: e.target.value || null } : x))
                            )
                          }
                        />
                        <input
                          className="input"
                          style={{ flex: 1 }}
                          placeholder="Nơi mua"
                          value={w.vendor}
                          onChange={(e) =>
                            setWarranties((arr) => arr.map((x, idx) => (idx === i ? { ...x, vendor: e.target.value } : x)))
                          }
                        />
                      </div>
                    </div>
                  ))}
                </div>
              </div>

              <div className="panel" style={{ padding: 14 }}>
                <div className="row-between" style={{ marginBottom: 8 }}>
                  <strong style={{ fontSize: 13 }}>Công việc &amp; Mục tiêu năm ({tasks.length})</strong>
                  <button
                    className="btn btn-sm"
                    onClick={() =>
                      setTasks((prev) => [
                        ...prev,
                        {
                          title: title || "Công việc mới",
                          target_year: new Date().getFullYear(),
                          quarter: "Q1",
                          due_date: null,
                          status: "todo",
                          priority: "medium",
                          project: "",
                          notes: "",
                        },
                      ])
                    }
                  >
                    <Plus size={13} /> Thêm việc
                  </button>
                </div>
                <div className="stack-sm">
                  {tasks.map((t, i) => (
                    <div key={i} className="row" style={{ gap: 6 }}>
                      <input
                        className="input"
                        style={{ flex: 2 }}
                        value={t.title}
                        onChange={(e) =>
                          setTasks((arr) => arr.map((x, idx) => (idx === i ? { ...x, title: e.target.value } : x)))
                        }
                      />
                      <select
                        className="select"
                        style={{ width: 95 }}
                        value={t.status}
                        onChange={(e) =>
                          setTasks((arr) =>
                            arr.map((x, idx) =>
                              idx === i ? { ...x, status: e.target.value as TaskGoal["status"] } : x
                            )
                          )
                        }
                      >
                        <option value="todo">todo</option>
                        <option value="doing">doing</option>
                        <option value="done">done</option>
                        <option value="blocked">blocked</option>
                      </select>
                      <input
                        type="date"
                        className="input"
                        style={{ width: 140 }}
                        value={t.due_date || ""}
                        onChange={(e) =>
                          setTasks((arr) =>
                            arr.map((x, idx) => (idx === i ? { ...x, due_date: e.target.value || null } : x))
                          )
                        }
                      />
                      <button
                        className="btn btn-sm btn-danger"
                        onClick={() => setTasks((arr) => arr.filter((_, idx) => idx !== i))}
                      >
                        <X size={13} />
                      </button>
                    </div>
                  ))}
                </div>
              </div>

              <div className="field">
                <label>Ghi chú lịch sử chỉnh sửa (tùy chọn)</label>
                <input
                  className="input"
                  placeholder="VD: Gia hạn bảo hành thêm 12 tháng"
                  value={changeNote}
                  onChange={(e) => setChangeNote(e.target.value)}
                />
              </div>

              {/* Timeline History */}
              {doc.history && doc.history.length > 0 && (
                <div className="panel" style={{ padding: 14 }}>
                  <div className="row" style={{ marginBottom: 8 }}>
                    <History size={15} />
                    <strong style={{ fontSize: 13 }}>Lịch sử thay đổi ({doc.history.length})</strong>
                  </div>
                  <div className="stack-sm">
                    {doc.history.slice(0, 8).map((h) => (
                      <div key={h.id} style={{ fontSize: 12.5, color: "var(--ink-secondary)" }}>
                        <span className="mono">{h.created_at.slice(0, 16).replace("T", " ")}</span> — {h.change_note}
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}
        </div>

        {doc && (
          <div className="drawer-foot">
            <div className="row">
              {doc.status === "trash" ? (
                <>
                  <button className="btn btn-sm btn-primary" onClick={handleRestore}>
                    <RotateCcw size={14} /> Khôi phục
                  </button>
                  <button className="btn btn-sm btn-danger" onClick={handlePurge}>
                    <Trash2 size={14} /> Xóa vĩnh viễn
                  </button>
                </>
              ) : (
                <button className="btn btn-sm btn-danger" onClick={handleSoftDelete}>
                  <Trash2 size={14} /> Chuyển Thùng rác
                </button>
              )}
            </div>

            <button
              className={`btn ${sensitivity === "private" ? "btn-private" : "btn-primary"}`}
              disabled={saving}
              onClick={handleSave}
            >
              {sensitivity === "private" ? <Lock size={14} /> : <Save size={14} />}
              {saving ? "Đang lưu..." : "Lưu thay đổi"}
            </button>
          </div>
        )}
      </div>
    </div>
  );
};
