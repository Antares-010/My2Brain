import React, { useCallback, useEffect, useState } from "react";
import { api } from "./api";
import { AskView, type ChatTurn } from "./components/AskView";
import { CaptureInboxView } from "./components/CaptureInboxView";
import { DashboardView } from "./components/DashboardView";
import { DocumentDrawer } from "./components/DocumentDrawer";
import { DomainsView } from "./components/DomainsView";
import { SettingsView } from "./components/SettingsView";
import { Sidebar, type NavTab } from "./components/Sidebar";
import { VaultCrudView } from "./components/VaultCrudView";
import type { BrainDocument, DashboardData, DomainItem, Sensitivity, SystemStatus } from "./types";

const SESSION_CHAT_KEY = "my2brain_chat_session_v1";

function loadSessionTurns(): ChatTurn[] {
  try {
    const raw = window.sessionStorage.getItem(SESSION_CHAT_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed) ? parsed : [];
  } catch {
    return [];
  }
}

export default function App() {
  const [tab, setTab] = useState<NavTab>("dashboard");
  const [dashScope, setDashScope] = useState<"all" | "normal" | "private">("all");
  const [status, setStatus] = useState<SystemStatus | null>(null);
  const [dashboard, setDashboard] = useState<DashboardData | null>(null);
  const [domains, setDomains] = useState<DomainItem[]>([]);
  const [reviewDocs, setReviewDocs] = useState<BrainDocument[]>([]);
  const [openDocId, setOpenDocId] = useState<string | null>(null);
  const [refreshTick, setRefreshTick] = useState(0);
  const [togglingMode, setTogglingMode] = useState(false);
  const [toast, setToast] = useState<{ msg: string; isError: boolean } | null>(null);

  // Giữ lịch sử hỏi-đáp xuyên suốt 1 phiên (chuyển tab / F5 không mất, thoát trình duyệt/app mới xóa)
  const [chatTurns, setChatTurns] = useState<ChatTurn[]>(() => loadSessionTurns());

  // Preset khi bấm "Thêm vào miền này" từ Bộ sưu tập miền
  const [capturePresetDomain, setCapturePresetDomain] = useState<string | null>(null);
  const [capturePresetSensitivity, setCapturePresetSensitivity] = useState<Sensitivity | null>(null);

  useEffect(() => {
    try {
      window.sessionStorage.setItem(SESSION_CHAT_KEY, JSON.stringify(chatTurns.slice(0, 50)));
    } catch {
      // Ignore storage quota errors
    }
  }, [chatTurns]);

  const showToast = useCallback((msg: string, isError = false) => {
    setToast({ msg, isError });
    window.setTimeout(() => {
      setToast((prev) => (prev?.msg === msg ? null : prev));
    }, 3600);
  }, []);

  const refreshAll = useCallback(async () => {
    try {
      const [st, doms, dash, reviews] = await Promise.all([
        api.getStatus(),
        api.listDomains(),
        api.getDashboard(dashScope, 60),
        api.listDocuments({ status: "review" }),
      ]);
      setStatus(st);
      setDomains(doms);
      setDashboard(dash);
      setReviewDocs(reviews);
      setRefreshTick((n) => n + 1);
    } catch (e: unknown) {
      showToast(`Không kết nối được backend: ${(e as Error).message}`, true);
    }
  }, [dashScope, showToast]);

  useEffect(() => {
    refreshAll();
  }, [refreshAll]);

  const handleToggleOffline = async () => {
    if (!status || togglingMode) return;
    const nextMode = status.ai.ai_mode === "local_only" ? "hybrid" : "local_only";
    setTogglingMode(true);
    try {
      await api.updateSettings({ ai_mode: nextMode });
      await refreshAll();
      showToast(
        nextMode === "local_only"
          ? "Đã bật chế độ 100% Offline cục bộ cho toàn bộ dữ liệu."
          : "Đã bật lại chế độ Hybrid-Smart (Private 🔒 vẫn khóa 100% Local)."
      );
    } catch (e: unknown) {
      showToast((e as Error).message, true);
    } finally {
      setTogglingMode(false);
    }
  };

  const handleAddToDomain = (domainSlug: string, sens: Sensitivity) => {
    setCapturePresetDomain(domainSlug);
    setCapturePresetSensitivity(sens);
    setTab("capture");
  };

  return (
    <div className="app-shell">
      <Sidebar
        activeTab={tab}
        onSelect={setTab}
        status={status}
        dashboard={dashboard}
        onToggleOffline={handleToggleOffline}
        togglingMode={togglingMode}
      />

      <main className="main-content">
        {tab === "dashboard" && (
          <DashboardView
            dashboard={dashboard}
            domains={domains}
            scope={dashScope}
            onScopeChange={setDashScope}
            onOpenDoc={setOpenDocId}
            onRefresh={refreshAll}
            onToast={showToast}
          />
        )}

        {tab === "ask" && (
          <AskView
            domains={domains}
            turns={chatTurns}
            onAddTurn={(turn) => setChatTurns((prev) => [turn, ...prev])}
            onClearTurns={() => {
              setChatTurns([]);
              showToast("Đã xóa lịch sử hỏi đáp của phiên hiện tại.");
            }}
            onOpenDoc={setOpenDocId}
            onToast={showToast}
          />
        )}

        {tab === "capture" && (
          <CaptureInboxView
            domains={domains}
            reviewDocs={reviewDocs}
            inboxDir={status?.inbox_dir || "My2Brain_Data/00_Inbox"}
            presetDomain={capturePresetDomain}
            presetSensitivity={capturePresetSensitivity}
            onClearPreset={() => {
              setCapturePresetDomain(null);
              setCapturePresetSensitivity(null);
            }}
            onCreated={() => refreshAll()}
            onOpenDoc={setOpenDocId}
            onRefresh={refreshAll}
            onToast={showToast}
          />
        )}

        {tab === "vault" && (
          <VaultCrudView
            domains={domains}
            refreshTick={refreshTick}
            onOpenDoc={setOpenDocId}
            onRefreshGlobal={refreshAll}
            onToast={showToast}
          />
        )}

        {tab === "domains" && (
          <DomainsView
            domains={domains}
            refreshTick={refreshTick}
            onRefresh={refreshAll}
            onOpenDoc={setOpenDocId}
            onAddToDomain={handleAddToDomain}
            onToast={showToast}
          />
        )}

        {tab === "settings" && (
          <SettingsView status={status} onRefreshStatus={refreshAll} onToast={showToast} />
        )}
      </main>

      <DocumentDrawer
        docId={openDocId}
        domains={domains}
        onClose={() => setOpenDocId(null)}
        onChanged={refreshAll}
        onToast={showToast}
      />

      {toast && <div className={`toast ${toast.isError ? "error" : ""}`}>{toast.msg}</div>}
    </div>
  );
}
