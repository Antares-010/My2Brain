import React from "react";
import {
  Brain,
  FolderKanban,
  Inbox,
  LayoutDashboard,
  Lock,
  MessageSquareText,
  Settings,
  ShieldCheck,
  WifiOff,
  Archive,
} from "lucide-react";
import type { DashboardData, SystemStatus } from "../types";

export type NavTab = "dashboard" | "ask" | "capture" | "vault" | "domains" | "settings";

interface SidebarProps {
  activeTab: NavTab;
  onSelect: (tab: NavTab) => void;
  status: SystemStatus | null;
  dashboard: DashboardData | null;
  onToggleOffline: () => void;
  togglingMode: boolean;
}

export const Sidebar: React.FC<SidebarProps> = ({
  activeTab,
  onSelect,
  status,
  dashboard,
  onToggleOffline,
  togglingMode,
}) => {
  const isLocalOnly = status?.ai.ai_mode === "local_only";
  const reviewCount = dashboard?.counts.total_review ?? 0;
  const expiringCount = dashboard?.expiring_warranties_count ?? 0;

  return (
    <aside className="sidebar">
      <div className="brand">
        <div className="brand-title">
          <Brain size={22} color="#6ee7b7" />
          My2Brain
        </div>
        <div className="brand-sub">Bộ não thứ 2 cục bộ · Hybrid-Smart</div>
      </div>

      <nav className="nav-list" aria-label="Điều hướng chính">
        <button
          className={`nav-btn ${activeTab === "dashboard" ? "active" : ""}`}
          onClick={() => onSelect("dashboard")}
        >
          <span className="nav-btn-left">
            <LayoutDashboard size={17} />
            Tổng quan
          </span>
          {expiringCount > 0 && <span className="nav-pill warn">{expiringCount} sắp hạn</span>}
        </button>

        <button
          className={`nav-btn ${activeTab === "ask" ? "active" : ""}`}
          onClick={() => onSelect("ask")}
        >
          <span className="nav-btn-left">
            <MessageSquareText size={17} />
            Hỏi Bộ não
          </span>
        </button>

        <button
          className={`nav-btn ${activeTab === "capture" ? "active" : ""}`}
          onClick={() => onSelect("capture")}
        >
          <span className="nav-btn-left">
            <Inbox size={17} />
            Nạp &amp; Duyệt
          </span>
          {reviewCount > 0 && <span className="nav-pill warn">{reviewCount}</span>}
        </button>

        <button
          className={`nav-btn ${activeTab === "vault" ? "active" : ""}`}
          onClick={() => onSelect("vault")}
        >
          <span className="nav-btn-left">
            <Archive size={17} />
            Kho lưu trữ
          </span>
          <span className="nav-pill">{dashboard?.counts.total_active ?? 0}</span>
        </button>

        <button
          className={`nav-btn ${activeTab === "domains" ? "active" : ""}`}
          onClick={() => onSelect("domains")}
        >
          <span className="nav-btn-left">
            <FolderKanban size={17} />
            Miền (Private &amp; Normal)
          </span>
        </button>

        <button
          className={`nav-btn ${activeTab === "settings" ? "active" : ""}`}
          onClick={() => onSelect("settings")}
        >
          <span className="nav-btn-left">
            <Settings size={17} />
            Cài đặt &amp; Telegram
          </span>
        </button>
      </nav>

      <div className="rail-status-box">
        <div className="rail-status-row">
          <span>
            <span className="status-dot priv" />
            Vùng Private 🔒
          </span>
          <span className="mono">{dashboard?.counts.total_private ?? 0} mục</span>
        </div>
        <div className="rail-status-row">
          <span>
            <span className={`status-dot ${status?.ai.ollama_online ? "ok" : "off"}`} />
            Ollama cục bộ
          </span>
          <span className="mono">{status?.ai.ollama_online ? "Sẵn sàng" : "Chưa bật"}</span>
        </div>
        <div className="rail-status-row">
          <span>
            <span className={`status-dot ${status?.telegram.running ? "ok" : "off"}`} />
            Telegram Bot
          </span>
          <span className="mono">{status?.telegram.running ? "Đang chạy" : "Chưa cấu hình"}</span>
        </div>

        <button
          className={`mode-toggle-btn ${isLocalOnly ? "local-active" : ""}`}
          onClick={onToggleOffline}
          disabled={togglingMode}
          title="Chuyển nhanh giữa Hybrid-Smart và 100% Offline cục bộ"
        >
          {isLocalOnly ? (
            <>
              <WifiOff size={15} />
              Đang bật: 100% Offline
            </>
          ) : (
            <>
              <ShieldCheck size={15} />
              Hybrid-Smart (Private 🔒 Local)
            </>
          )}
        </button>
      </div>
    </aside>
  );
};
