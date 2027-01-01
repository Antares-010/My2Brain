import React, { useState } from "react";
import {
  Calendar,
  CheckCircle2,
  Clock,
  Heart,
  Lock,
  RefreshCw,
  ShieldAlert,
  Target,
} from "lucide-react";
import { api } from "../api";
import type { DashboardData, DomainItem } from "../types";

interface DashboardViewProps {
  dashboard: DashboardData | null;
  domains: DomainItem[];
  scope: "all" | "normal" | "private";
  onScopeChange: (s: "all" | "normal" | "private") => void;
  onOpenDoc: (docId: string) => void;
  onRefresh: () => void;
  onToast: (msg: string, isError?: boolean) => void;
}

export const DashboardView: React.FC<DashboardViewProps> = ({
  dashboard,
  scope,
  onScopeChange,
  onOpenDoc,
  onRefresh,
  onToast,
}) => {
  const [updatingTask, setUpdatingTask] = useState<string | null>(null);

  const cycleTaskStatus = async (taskId: string, current: "todo" | "doing" | "done" | "blocked") => {
    const nextMap: Record<string, "todo" | "doing" | "done" | "blocked"> = {
      todo: "doing",
      doing: "done",
      done: "todo",
      blocked: "doing",
    };
    const next = nextMap[current] || "done";
    setUpdatingTask(taskId);
    try {
      await api.updateTaskStatus(taskId, next);
      onRefresh();
      onToast(`Đã chuyển công việc sang trạng thái "${next}".`);
    } catch (e: unknown) {
      onToast((e as Error).message, true);
    } finally {
      setUpdatingTask(null);
    }
  };

  if (!dashboard) {
    return <div className="empty-state">Đang tải bảng tổng quan...</div>;
  }

  return (
    <div className="stack-lg">
      <div className="page-header">
        <div>
          <h1 className="page-title">Tổng quan Bộ não</h1>
          <p className="page-desc">
            Hôm nay: <span className="mono">{dashboard.today}</span> — theo dõi hạn bảo hành, ngày cần nhớ (Dương &amp; Âm lịch) và kế hoạch năm {dashboard.yearly_progress.year}.
          </p>
        </div>

        <div className="row">
          <div className="segmented" role="group" aria-label="Lọc theo vùng dữ liệu">
            <button
              className={`seg-btn ${scope === "all" ? "active" : ""}`}
              onClick={() => onScopeChange("all")}
            >
              Tất cả
            </button>
            <button
              className={`seg-btn ${scope === "normal" ? "active" : ""}`}
              onClick={() => onScopeChange("normal")}
            >
              Normal
            </button>
            <button
              className={`seg-btn ${scope === "private" ? "active private-seg" : ""}`}
              onClick={() => onScopeChange("private")}
            >
              <Lock size={13} /> Private
            </button>
          </div>
          <button className="btn btn-sm" onClick={onRefresh}>
            <RefreshCw size={14} /> Làm mới
          </button>
        </div>
      </div>

      {/* Summary strip */}
      <div className="grid-4">
        <div className="stat-tile">
          <div className="stat-label">Tổng mục đang lưu</div>
          <div className="stat-value">{dashboard.counts.total_active}</div>
          <div className="mono" style={{ color: "var(--ink-muted)" }}>
            Normal: {dashboard.counts.total_normal}
          </div>
        </div>

        <div className="stat-tile private-tile">
          <div className="stat-label" style={{ color: "var(--private-ink)" }}>
            Mục Private 🔒 (100% Local)
          </div>
          <div className="stat-value" style={{ color: "var(--private-ink)" }}>
            {dashboard.counts.total_private}
          </div>
          <div className="mono" style={{ color: "var(--private-ink)" }}>
            Không bao giờ gửi Cloud
          </div>
        </div>

        <div className="stat-tile">
          <div className="stat-label">Bảo hành sắp hết (60 ngày)</div>
          <div className="stat-value">{dashboard.expiring_warranties_count}</div>
          <div className="mono" style={{ color: "var(--ink-muted)" }}>
            Tổng {dashboard.warranties.length} tài sản
          </div>
        </div>

        <div className="stat-tile">
          <div className="stat-label">Tiến độ năm {dashboard.yearly_progress.year}</div>
          <div className="stat-value">{dashboard.yearly_progress.percent}%</div>
          <div className="mono" style={{ color: "var(--ink-muted)" }}>
            {dashboard.yearly_progress.done}/{dashboard.yearly_progress.total} mục tiêu xong
          </div>
        </div>
      </div>

      {/* Main 2-column operational panels */}
      <div className="grid-2">
        {/* Upcoming Solar + Lunar Dates */}
        <section className="panel">
          <div className="panel-header">
            <h2 className="panel-title">
              <Calendar size={17} color="var(--accent)" />
              Ngày cần nhớ &amp; Hết hạn sắp tới
            </h2>
            <span className="badge badge-neutral">60 ngày tới</span>
          </div>

          {dashboard.upcoming_events.length === 0 ? (
            <div className="empty-state">
              Chưa có sự kiện hoặc ngày hết hạn nào trong 60 ngày tới.
            </div>
          ) : (
            <div className="stack-sm">
              {dashboard.upcoming_events.map((ev) => (
                <div
                  key={ev.id}
                  className={`item-row clickable ${ev.sensitivity === "private" ? "private-row" : ""}`}
                  onClick={() => onOpenDoc(ev.doc_id)}
                >
                  <div>
                    <div style={{ fontWeight: 600 }}>
                      {ev.title}{" "}
                      {ev.sensitivity === "private" && <span className="badge badge-private">🔒 Private</span>}
                    </div>
                    <div style={{ fontSize: 12.5, color: "var(--ink-secondary)", marginTop: 3 }}>
                      {ev.calendar_type === "lunar"
                        ? `Âm lịch VN${ev.is_leap_month ? " (nhuận)" : ""} ${ev.original_date} → `
                        : ""}
                      Dương lịch <span className="mono">{ev.next_solar_date}</span>
                    </div>
                  </div>
                  <span
                    className={`badge ${
                      ev.days_left <= 0
                        ? "badge-danger"
                        : ev.days_left <= 7
                        ? "badge-warn"
                        : "badge-normal"
                    }`}
                  >
                    {ev.days_left === 0
                      ? "Hôm nay"
                      : ev.days_left < 0
                      ? `Quá ${-ev.days_left} ngày`
                      : `Còn ${ev.days_left} ngày`}
                  </span>
                </div>
              ))}
            </div>
          )}
        </section>

        {/* Warranties & Assets */}
        <section className="panel">
          <div className="panel-header">
            <h2 className="panel-title">
              <ShieldAlert size={17} color="var(--accent)" />
              Tài sản &amp; Bảo hành
            </h2>
            <span className="badge badge-neutral">{dashboard.warranties.length} thiết bị</span>
          </div>

          {dashboard.warranties.length === 0 ? (
            <div className="empty-state">
              Chưa có hóa đơn bảo hành nào. Kéo thả ảnh hóa đơn hoặc ghi chú mua hàng ở mục Nạp &amp; Duyệt.
            </div>
          ) : (
            <div className="stack-sm">
              {dashboard.warranties.map((w) => (
                <div
                  key={w.id}
                  className={`item-row clickable ${w.sensitivity === "private" ? "private-row" : ""}`}
                  onClick={() => onOpenDoc(w.doc_id)}
                >
                  <div>
                    <div style={{ fontWeight: 600 }}>
                      {w.item_name}{" "}
                      {w.sensitivity === "private" && <span className="badge badge-private">🔒</span>}
                    </div>
                    <div style={{ fontSize: 12.5, color: "var(--ink-secondary)", marginTop: 3 }}>
                      Mua: <span className="mono">{w.purchase_date || "—"}</span>
                      {w.owned_duration ? ` · ${w.owned_duration}` : ""}
                    </div>
                    <div style={{ fontSize: 12.5, color: "var(--ink-muted)" }}>
                      Hạn BH: <span className="mono">{w.expiry_date || "Chưa rõ"}</span>
                      {w.serial_no ? ` · SN: ${w.serial_no}` : ""}
                    </div>
                  </div>
                  {w.days_left !== null && (
                    <span
                      className={`badge ${
                        w.is_expired ? "badge-danger" : w.is_expiring_soon ? "badge-warn" : "badge-ok"
                      }`}
                    >
                      {w.is_expired ? `Hết ${-w.days_left} ngày` : `Còn ${w.days_left} ngày`}
                    </span>
                  )}
                </div>
              ))}
            </div>
          )}
        </section>

        {/* Yearly Work & Goals */}
        <section className="panel">
          <div className="panel-header">
            <h2 className="panel-title">
              <Target size={17} color="var(--accent)" />
              Công việc &amp; Kế hoạch năm {dashboard.yearly_progress.year}
            </h2>
            <span className="badge badge-normal">Bấm trạng thái để đổi nhanh</span>
          </div>

          {dashboard.tasks.length === 0 ? (
            <div className="empty-state">
              Chưa có mục tiêu hoặc công việc năm nào.
            </div>
          ) : (
            <div className="stack-sm">
              {dashboard.tasks.map((t) => (
                <div
                  key={t.id}
                  className={`item-row ${t.sensitivity === "private" ? "private-row" : ""}`}
                >
                  <div style={{ cursor: "pointer", flex: 1 }} onClick={() => onOpenDoc(t.doc_id)}>
                    <div
                      style={{
                        fontWeight: 600,
                        textDecoration: t.status === "done" ? "line-through" : "none",
                        color: t.status === "done" ? "var(--ink-muted)" : "var(--ink-primary)",
                      }}
                    >
                      {t.title}
                    </div>
                    <div style={{ fontSize: 12, color: "var(--ink-secondary)", marginTop: 3 }}>
                      {t.target_year ? `Năm ${t.target_year}` : ""}
                      {t.quarter ? ` · ${t.quarter}` : ""}
                      {t.due_date ? ` · Hạn ${t.due_date}` : ""}
                    </div>
                  </div>

                  <button
                    className={`btn btn-sm ${t.status === "done" ? "btn-primary" : ""}`}
                    disabled={updatingTask === t.id}
                    onClick={() => cycleTaskStatus(t.id, t.status)}
                    title="Bấm để chuyển trạng thái (todo → doing → done)"
                  >
                    <CheckCircle2 size={13} />
                    {t.status}
                  </button>
                </div>
              ))}
            </div>
          )}
        </section>

        {/* Preferences & Habits with elapsed duration */}
        <section className="panel">
          <div className="panel-header">
            <h2 className="panel-title">
              <Heart size={17} color="var(--accent)" />
              Sở thích, Thói quen &amp; Thời gian gắn bó
            </h2>
          </div>

          {dashboard.preferences.length === 0 ? (
            <div className="empty-state">
              Chưa có ghi nhận sở thích hay thói quen nào.
            </div>
          ) : (
            <div className="stack-sm">
              {dashboard.preferences.map((p) => (
                <div
                  key={p.id}
                  className={`item-row clickable ${p.sensitivity === "private" ? "private-row" : ""}`}
                  onClick={() => onOpenDoc(p.doc_id)}
                >
                  <div>
                    <div style={{ fontWeight: 600 }}>
                      {p.person_name} ·{" "}
                      <span style={{ fontWeight: 400 }}>{p.detail}</span>
                    </div>
                    {p.elapsed && (
                      <div className="row" style={{ fontSize: 12, color: "var(--ink-muted)", marginTop: 4 }}>
                        <Clock size={12} />
                        <span>
                          Mốc <span className="mono">{p.effective_date}</span> — {p.elapsed}
                        </span>
                      </div>
                    )}
                  </div>
                  <span
                    className={`badge ${
                      p.sentiment === "dislike"
                        ? "badge-danger"
                        : p.sentiment === "like"
                        ? "badge-normal"
                        : "badge-neutral"
                    }`}
                  >
                    {p.sentiment === "like" ? "Thích" : p.sentiment === "dislike" ? "Tránh/Bỏ" : "Ghi nhận"}
                  </span>
                </div>
              ))}
            </div>
          )}
        </section>
      </div>
    </div>
  );
};
