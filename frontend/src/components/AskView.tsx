import React, { useState } from "react";
import { Clock, FileText, Lock, Send, ShieldCheck, Sparkles, Trash2 } from "lucide-react";
import { api } from "../api";
import type { AskResponse, DomainItem } from "../types";

export interface ChatTurn {
  id: string;
  asked_at: string;
  question: string;
  response: AskResponse;
}

interface AskViewProps {
  domains: DomainItem[];
  turns: ChatTurn[];
  onAddTurn: (turn: ChatTurn) => void;
  onClearTurns: () => void;
  onOpenDoc: (docId: string) => void;
  onToast: (msg: string, isError?: boolean) => void;
}

const SUGGESTED_QUESTIONS = [
  "Thứ 3 tuần sau tôi học gì?",
  "Tháng tới có bảo hành hay giấy tờ nào sắp hết hạn không?",
  "Mình đã lưu những thói quen hay sở thích gì và đã được bao lâu rồi?",
  "Tổng hợp công việc và mục tiêu năm nay của mình",
];

export const AskView: React.FC<AskViewProps> = ({
  domains,
  turns,
  onAddTurn,
  onClearTurns,
  onOpenDoc,
  onToast,
}) => {
  const [question, setQuestion] = useState("");
  const [scope, setScope] = useState<"all" | "normal" | "private">("all");
  const [domain, setDomain] = useState("");
  const [forceLocal, setForceLocal] = useState(false);
  const [loading, setLoading] = useState(false);

  const submitQuestion = async (qText?: string) => {
    const q = (qText ?? question).trim();
    if (!q || loading) return;
    setLoading(true);
    try {
      const res = await api.ask({
        question: q,
        scope,
        domain: domain || undefined,
        force_local: forceLocal,
      });
      onAddTurn({
        id: String(Date.now()),
        asked_at: new Date().toLocaleTimeString("vi-VN", { hour: "2-digit", minute: "2-digit" }),
        question: q,
        response: res,
      });
      if (!qText) setQuestion("");
    } catch (e: unknown) {
      onToast((e as Error).message, true);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="stack-lg">
      <div className="page-header">
        <div>
          <h1 className="page-title">Hỏi Bộ não thứ 2</h1>
          <p className="page-desc">
            Tra cứu thời khóa biểu, ngày tháng, bảo hành, công việc, sở thích và tính *"đã bao lâu rồi?"*. Lịch sử câu hỏi được giữ trọn trong phiên làm việc kể cả khi chuyển tab.
          </p>
        </div>

        {turns.length > 0 && (
          <button className="btn btn-sm" onClick={onClearTurns}>
            <Trash2 size={14} /> Xóa lịch sử phiên ({turns.length})
          </button>
        )}
      </div>

      {/* Query composer */}
      <div className={`panel ${scope === "private" ? "private-panel" : ""}`}>
        <div className="stack-md">
          <div className="row-between">
            <div className="row">
              <div className="segmented">
                <button
                  className={`seg-btn ${scope === "all" ? "active" : ""}`}
                  onClick={() => setScope("all")}
                >
                  Tất cả
                </button>
                <button
                  className={`seg-btn ${scope === "normal" ? "active" : ""}`}
                  onClick={() => setScope("normal")}
                >
                  Normal
                </button>
                <button
                  className={`seg-btn ${scope === "private" ? "active private-seg" : ""}`}
                  onClick={() => setScope("private")}
                >
                  <Lock size={13} /> Private 🔒
                </button>
              </div>

              <select
                className="select"
                style={{ width: 220 }}
                value={domain}
                onChange={(e) => setDomain(e.target.value)}
              >
                <option value="">Tất cả các miền</option>
                {domains.map((d) => (
                  <option key={d.slug} value={d.slug}>
                    {d.default_sensitivity === "private" ? "🔒 " : ""}
                    {d.name}
                  </option>
                ))}
              </select>
            </div>

            <label className="row" style={{ fontSize: 12.5, cursor: "pointer" }}>
              <input
                type="checkbox"
                checked={forceLocal || scope === "private"}
                disabled={scope === "private"}
                onChange={(e) => setForceLocal(e.target.checked)}
              />
              <span>Ép trả lời 100% cục bộ</span>
            </label>
          </div>

          <div className="row" style={{ alignItems: "stretch" }}>
            <input
              className="input"
              style={{ flex: 1 }}
              placeholder="Ví dụ: Thứ 3 tuần sau tôi học gì? / Máy lọc không khí còn bảo hành bao lâu?..."
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey) {
                  e.preventDefault();
                  submitQuestion();
                }
              }}
            />
            <button
              className={`btn ${scope === "private" ? "btn-private" : "btn-primary"}`}
              disabled={loading || !question.trim()}
              onClick={() => submitQuestion()}
            >
              <Send size={15} />
              {loading ? "Đang tra cứu..." : "Hỏi ngay"}
            </button>
          </div>

          <div className="row">
            {SUGGESTED_QUESTIONS.map((sq) => (
              <button
                key={sq}
                className="btn btn-sm"
                style={{ fontSize: 12 }}
                onClick={() => submitQuestion(sq)}
                disabled={loading}
              >
                <Sparkles size={12} /> {sq}
              </button>
            ))}
          </div>
        </div>
      </div>

      {/* Results feed (persisted across tab switches & reloads during session) */}
      {turns.length === 0 ? (
        <div className="empty-state">
          Mọi câu hỏi chạm tới dữ liệu <strong>Private 🔒</strong> sẽ tự động khóa xử lý 100% cục bộ trên máy của bạn.
        </div>
      ) : (
        <div className="stack-md">
          {turns.map((t) => (
            <article
              key={t.id}
              className={`panel ${t.response.privacy_enforced_local ? "private-panel" : ""}`}
            >
              <div className="row-between" style={{ marginBottom: 12 }}>
                <div>
                  <span className="mono" style={{ color: "var(--ink-muted)", marginRight: 8 }}>
                    [{t.asked_at}]
                  </span>
                  <span style={{ fontWeight: 600, fontSize: 15 }}>{t.question}</span>
                </div>
                <div className="row">
                  {t.response.privacy_enforced_local ? (
                    <span className="badge badge-private">
                      <Lock size={12} /> Khóa Local 100%
                    </span>
                  ) : (
                    <span className="badge badge-normal">
                      <ShieldCheck size={12} /> Hybrid-Smart
                    </span>
                  )}
                  <span className="badge badge-neutral mono">{t.response.ai_provider_used}</span>
                </div>
              </div>

              <div className="answer-prose">{t.response.answer}</div>

              {t.response.citations.length > 0 && (
                <div style={{ marginTop: 16, paddingTop: 12, borderTop: "1px solid var(--border)" }}>
                  <div style={{ fontSize: 12.5, fontWeight: 600, color: "var(--ink-secondary)", marginBottom: 8 }}>
                    Nguồn trích dẫn ({t.response.citations.length}) — bấm để xem chi tiết, đọc lại OCR hoặc chỉnh sửa:
                  </div>
                  <div className="grid-2">
                    {t.response.citations.map((c) => (
                      <div
                        key={c.doc_id}
                        className={`item-row clickable ${c.sensitivity === "private" ? "private-row" : ""}`}
                        onClick={() => onOpenDoc(c.doc_id)}
                      >
                        <div>
                          <div style={{ fontWeight: 600, fontSize: 13 }}>
                            {c.title}{" "}
                            {c.sensitivity === "private" && <span className="badge badge-private">🔒</span>}
                          </div>
                          <div className="row" style={{ fontSize: 12, color: "var(--ink-muted)", marginTop: 4 }}>
                            <Clock size={12} />
                            <span>
                              Lưu: <span className="mono">{c.ingested_at.slice(0, 10)}</span> · {c.elapsed_human}
                            </span>
                          </div>
                          {c.raw_file_name && (
                            <div className="row" style={{ fontSize: 12, color: "var(--accent)", marginTop: 3 }}>
                              <FileText size={12} /> {c.raw_file_name}
                            </div>
                          )}
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </article>
          ))}
        </div>
      )}
    </div>
  );
};
