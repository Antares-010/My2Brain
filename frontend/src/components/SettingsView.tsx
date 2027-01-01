import React, { useEffect, useState } from "react";
import { Bell, Bot, Cpu, Lock, RefreshCw, Save, ShieldCheck } from "lucide-react";
import { api } from "../api";
import type { SettingsViewData, SystemStatus } from "../types";

interface SettingsViewProps {
  status: SystemStatus | null;
  onRefreshStatus: () => void;
  onToast: (msg: string, isError?: boolean) => void;
}

export const SettingsView: React.FC<SettingsViewProps> = ({
  status,
  onRefreshStatus,
  onToast,
}) => {
  const [settings, setSettings] = useState<SettingsViewData | null>(null);
  const [aiMode, setAiMode] = useState<"hybrid" | "local_only">("hybrid");
  const [geminiKey, setGeminiKey] = useState("");
  const [geminiModel, setGeminiModel] = useState("gemini-2.5-flash");
  const [ollamaUrl, setOllamaUrl] = useState("http://127.0.0.1:11434");
  const [ollamaModel, setOllamaModel] = useState("qwen2.5:7b");
  const [ollamaVision, setOllamaVision] = useState("qwen2.5vl:7b");
  const [ollamaEmbed, setOllamaEmbed] = useState("bge-m3");
  const [tgToken, setTgToken] = useState("");
  const [tgUserId, setTgUserId] = useState("");
  const [digestHour, setDigestHour] = useState(8);
  const [digestMin, setDigestMin] = useState(0);
  const [desktopNotif, setDesktopNotif] = useState(true);
  const [saving, setSaving] = useState(false);
  const [rebuildingVault, setRebuildingVault] = useState(false);

  const load = async () => {
    try {
      const s = await api.getSettings();
      setSettings(s);
      setAiMode(s.ai_mode);
      setGeminiModel(s.gemini_model);
      setOllamaUrl(s.ollama_base_url);
      setOllamaModel(s.ollama_model);
      setOllamaVision(s.ollama_vision_model);
      setOllamaEmbed(s.ollama_embed_model);
      setTgUserId(s.allowed_telegram_user_id);
      setDigestHour(s.daily_digest_hour);
      setDigestMin(s.daily_digest_minute);
      setDesktopNotif(s.enable_desktop_notifications);
    } catch (e: unknown) {
      onToast((e as Error).message, true);
    }
  };

  useEffect(() => {
    load();
  }, []);

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    try {
      await api.updateSettings({
        ai_mode: aiMode,
        ...(geminiKey.trim() ? { gemini_api_key: geminiKey.trim() } : {}),
        gemini_model: geminiModel.trim(),
        ollama_base_url: ollamaUrl.trim(),
        ollama_model: ollamaModel.trim(),
        ollama_vision_model: ollamaVision.trim(),
        ollama_embed_model: ollamaEmbed.trim(),
        ...(tgToken.trim() ? { telegram_bot_token: tgToken.trim() } : {}),
        allowed_telegram_user_id: tgUserId.trim(),
        daily_digest_hour: Number(digestHour),
        daily_digest_minute: Number(digestMin),
        enable_desktop_notifications: desktopNotif,
      });
      setGeminiKey("");
      setTgToken("");
      await load();
      onRefreshStatus();
      onToast("Đã lưu cấu hình My2Brain.");
    } catch (err: unknown) {
      onToast((err as Error).message, true);
    } finally {
      setSaving(false);
    }
  };

  const handleTestDigest = async () => {
    try {
      await api.sendDigestTest();
      onToast("Đã gửi bản tin nhắc việc thử (Desktop + Telegram nếu đang bật).");
    } catch (err: unknown) {
      onToast((err as Error).message, true);
    }
  };

  const handleRestartTelegram = async () => {
    try {
      const res = await api.restartTelegram();
      onRefreshStatus();
      if (res.running) onToast("Telegram Bot đã kết nối thành công!");
      else onToast(res.last_error || "Telegram Bot chưa chạy — hãy kiểm tra Token & User ID.", true);
    } catch (err: unknown) {
      onToast((err as Error).message, true);
    }
  };

  const handleRebuildVault = async () => {
    setRebuildingVault(true);
    try {
      const res = await api.rebuildVault();
      onToast(`Đã tái tạo ${res.rebuilt_count} file Read-Only trong 02_Vault/ từ SQLite SSOT.`);
    } catch (err: unknown) {
      onToast((err as Error).message, true);
    } finally {
      setRebuildingVault(false);
    }
  };

  return (
    <div className="stack-lg">
      <div className="page-header">
        <div>
          <h1 className="page-title">Cài đặt Hybrid-Smart &amp; Telegram Bot</h1>
          <p className="page-desc">
            Toàn bộ cấu hình được lưu cục bộ tại <span className="mono">{settings?.data_dir || "My2Brain_Data"}</span>.
          </p>
        </div>
      </div>

      <form className="stack-lg" onSubmit={handleSave}>
        {/* AI Router Panel */}
        <section className="panel stack-md">
          <div className="panel-header" style={{ marginBottom: 0 }}>
            <h2 className="panel-title">
              <Cpu size={17} color="var(--accent)" /> Chế độ AI Hybrid-Smart
            </h2>
            <div className="segmented">
              <button
                type="button"
                className={`seg-btn ${aiMode === "hybrid" ? "active" : ""}`}
                onClick={() => setAiMode("hybrid")}
              >
                <ShieldCheck size={13} /> Hybrid-Smart (Đề cử)
              </button>
              <button
                type="button"
                className={`seg-btn ${aiMode === "local_only" ? "active private-seg" : ""}`}
                onClick={() => setAiMode("local_only")}
              >
                <Lock size={13} /> 100% Offline Local
              </button>
            </div>
          </div>

          <div className="grid-2">
            <div className="panel" style={{ background: "var(--bg-canvas)", padding: 14 }}>
              <div style={{ fontWeight: 600, marginBottom: 8 }}>Làn Normal — Gemini API (Tùy chọn)</div>
              <div className="stack-sm">
                <div className="field">
                  <label>
                    Gemini API Key{" "}
                    {settings?.has_gemini_api_key && (
                      <span className="badge badge-ok mono">Đã lưu ({settings.gemini_api_key_preview})</span>
                    )}
                  </label>
                  <input
                    type="password"
                    className="input"
                    placeholder="Dán API Key mới để cập nhật (để trống nếu giữ nguyên)"
                    value={geminiKey}
                    onChange={(e) => setGeminiKey(e.target.value)}
                  />
                </div>
                <div className="field">
                  <label>Gemini Model</label>
                  <input className="input" value={geminiModel} onChange={(e) => setGeminiModel(e.target.value)} />
                </div>
              </div>
            </div>

            <div className="panel private-panel" style={{ padding: 14 }}>
              <div className="row-between" style={{ marginBottom: 8 }}>
                <span style={{ fontWeight: 600, color: "var(--private-ink)" }}>
                  🔒 Làn Private — Ollama cục bộ (100% Local)
                </span>
                <span className={`badge ${status?.ai.ollama_online ? "badge-ok" : "badge-neutral"}`}>
                  {status?.ai.ollama_online ? "Đang chạy" : "Chưa phát hiện Ollama"}
                </span>
              </div>
              <div className="stack-sm">
                <div className="field">
                  <label>Ollama URL</label>
                  <input className="input" value={ollamaUrl} onChange={(e) => setOllamaUrl(e.target.value)} />
                </div>
                <div className="grid-2">
                  <div className="field">
                    <label>Text Model</label>
                    <input className="input" value={ollamaModel} onChange={(e) => setOllamaModel(e.target.value)} />
                  </div>
                  <div className="field">
                    <label>Vision Model (OCR ảnh)</label>
                    <input className="input" value={ollamaVision} onChange={(e) => setOllamaVision(e.target.value)} />
                  </div>
                </div>
                <div className="field">
                  <label>Embedding Model</label>
                  <input className="input" value={ollamaEmbed} onChange={(e) => setOllamaEmbed(e.target.value)} />
                </div>
              </div>
            </div>
          </div>
        </section>

        {/* Telegram Bot Panel */}
        <section className="panel stack-md">
          <div className="panel-header" style={{ marginBottom: 0 }}>
            <h2 className="panel-title">
              <Bot size={17} color="var(--accent)" /> Telegram Bot (Long-Polling trên điện thoại)
            </h2>
            <div className="row">
              <span className={`badge ${status?.telegram.running ? "badge-ok" : "badge-neutral"}`}>
                {status?.telegram.running ? "Đang kết nối" : "Chưa chạy"}
              </span>
              <button type="button" className="btn btn-sm" onClick={handleRestartTelegram}>
                <RefreshCw size={13} /> Kết nối lại Bot
              </button>
            </div>
          </div>

          {status?.telegram.last_error && (
            <div className="badge badge-danger" style={{ alignSelf: "flex-start" }}>
              {status.telegram.last_error}
            </div>
          )}

          <div className="grid-2">
            <div className="field">
              <label>
                Telegram Bot Token (từ @BotFather){" "}
                {settings?.has_telegram_bot_token && (
                  <span className="badge badge-ok mono">Đã lưu ({settings.telegram_bot_token_preview})</span>
                )}
              </label>
              <input
                type="password"
                className="input"
                placeholder="123456789:ABCdef..."
                value={tgToken}
                onChange={(e) => setTgToken(e.target.value)}
              />
            </div>

            <div className="field">
              <label>Allowed Telegram User ID (Bắt buộc — khóa chặt chỉ 1 chủ nhân)</label>
              <input
                className="input"
                placeholder="VD: 987654321 (lấy ID từ @userinfobot)"
                value={tgUserId}
                onChange={(e) => setTgUserId(e.target.value)}
              />
            </div>
          </div>
          <p style={{ margin: 0, fontSize: 12.5, color: "var(--ink-muted)" }}>
            Không cần mở port mạng hay thuê server. Bản tin gửi ra Telegram tự động ẩn chi tiết vùng <strong>Private 🔒</strong> (chỉ báo số lượng mục sắp hạn). Giấy tờ tối mật (CCCD, mật khẩu, sao kê) chỉ nên nạp qua Web App cục bộ vì Telegram Bot không hỗ trợ E2EE.
          </p>
        </section>

        {/* Proactive Digest */}
        <section className="panel stack-md">
          <div className="panel-header" style={{ marginBottom: 0 }}>
            <h2 className="panel-title">
              <Bell size={17} color="var(--accent)" /> Nhắc việc &amp; Bản tin sáng chủ động
            </h2>
            <button type="button" className="btn btn-sm" onClick={handleTestDigest}>
              Gửi bản tin thử ngay
            </button>
          </div>

          <div className="row">
            <div className="field" style={{ width: 120 }}>
              <label>Giờ gửi (0–23)</label>
              <input
                type="number"
                min={0}
                max={23}
                className="input"
                value={digestHour}
                onChange={(e) => setDigestHour(Number(e.target.value))}
              />
            </div>
            <div className="field" style={{ width: 120 }}>
              <label>Phút (0–59)</label>
              <input
                type="number"
                min={0}
                max={59}
                className="input"
                value={digestMin}
                onChange={(e) => setDigestMin(Number(e.target.value))}
              />
            </div>
            <label className="row" style={{ marginTop: 18, cursor: "pointer" }}>
              <input
                type="checkbox"
                checked={desktopNotif}
                onChange={(e) => setDesktopNotif(e.target.checked)}
              />
              <span>Hiện thông báo Desktop Ubuntu (`notify-send`)</span>
            </label>
          </div>
        </section>

        <div className="row-between">
          <div className="row">
            <span style={{ fontSize: 12.5, color: "var(--ink-muted)" }}>
              Obsidian Vault (Read-Only Mirror từ SQLite SSOT): <span className="mono">{settings?.vault_dir}</span>
            </span>
            <button
              type="button"
              className="btn btn-sm"
              disabled={rebuildingVault}
              onClick={handleRebuildVault}
            >
              <RefreshCw size={13} /> {rebuildingVault ? "Đang đồng bộ..." : "Tái tạo lại Vault"}
            </button>
          </div>
          <button type="submit" className="btn btn-primary" disabled={saving}>
            <Save size={15} /> {saving ? "Đang lưu..." : "Lưu toàn bộ cài đặt"}
          </button>
        </div>
      </form>
    </div>
  );
};
