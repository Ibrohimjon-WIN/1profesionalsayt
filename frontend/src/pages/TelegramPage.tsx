import React, { useEffect, useState } from "react";
import { Play, Save, Send, Shield, Square } from "lucide-react";
import { t, type LangCode } from "../i18n/translations";
import { api } from "../services/api";

export const TelegramPage: React.FC<{ lang: LangCode }> = ({ lang }) => {
  const [status, setStatus] = useState<any>(null);
  const [logs, setLogs] = useState<any[]>([]);
  const [token, setToken] = useState("");
  const [chatId, setChatId] = useState("");
  const [allowedUsers, setAllowedUsers] = useState("");
  const [testMsg, setTestMsg] = useState("ARGON AGENT desktop assistant is connected.");
  const [feedback, setFeedback] = useState("");

  const load = async () => {
    const [tg, cfg] = await Promise.all([api.getTelegram(), api.getSettings()]);
    setStatus(tg.status);
    setLogs(tg.logs);
    setChatId(cfg.secrets_status.telegram_chat_id || "");
    setAllowedUsers(cfg.secrets_status.telegram_allowed_user_ids || "");
  };

  useEffect(() => {
    load().catch(() => {});
  }, []);

  const handleSaveConfig = async () => {
    const envUpdates: Record<string, string> = {
      TELEGRAM_CHAT_ID: chatId.trim(),
      TELEGRAM_ALLOWED_USER_IDS: allowedUsers.trim(),
    };
    if (token.trim()) {
      envUpdates.TELEGRAM_BOT_TOKEN = token.trim();
    }
    await api.updateSettings({}, envUpdates);
    setToken("");
    setFeedback("Telegram configuration saved to .env.");
    await load();
  };

  const handleStart = async () => {
    const res = await api.startTelegram();
    setStatus(res.status);
    setFeedback("Telegram bot polling started.");
  };

  const handleStop = async () => {
    const res = await api.stopTelegram();
    setStatus(res.status);
    setFeedback("Telegram bot stopped.");
  };

  const handleTest = async () => {
    const res = await api.testTelegram(testMsg);
    setFeedback(res.ok ? "Test notification sent to Telegram chat!" : `Failed: ${res.error}`);
  };

  return (
    <div className="page-container">
      <div>
        <h2 className="page-title">{t(lang, "telegramTitle")}</h2>
        <p className="page-subtitle">{t(lang, "telegramSubtitle")}</p>
      </div>

      <div className="card">
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 10 }}>
          <div>
            <strong>Bot Runtime Status</strong>
            <div style={{ fontSize: 12.5, color: "var(--text-muted)" }}>
              {status?.running
                ? `Running (@${status.bot_username || "connected"})`
                : "Stopped"}{" "}
              · Token: <code>{status?.configured ? status.token_masked : "Not configured"}</code>
            </div>
            {status?.last_error && (
              <div style={{ fontSize: 12, color: "var(--warning)", marginTop: 4 }}>{status.last_error}</div>
            )}
          </div>
          <div style={{ display: "flex", gap: 8 }}>
            {status?.running ? (
              <button className="btn btn-danger" onClick={handleStop}>
                <Square size={14} /> Stop Bot
              </button>
            ) : (
              <button className="btn btn-primary" onClick={handleStart}>
                <Play size={14} /> Start Bot
              </button>
            )}
          </div>
        </div>
      </div>

      <div className="card">
        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
          <Shield size={16} color="var(--accent-green)" />
          <strong>Secure Credentials & Authorization (.env)</strong>
        </div>

        <div className="field-group">
          <label className="field-label">TELEGRAM_BOT_TOKEN (leave blank to keep existing)</label>
          <input
            className="input-field"
            type="password"
            value={token}
            onChange={(e) => setToken(e.target.value)}
            placeholder={status?.configured ? `Configured (${status.token_masked})` : "Paste bot token from @BotFather"}
          />
        </div>

        <div className="field-group">
          <label className="field-label">TELEGRAM_CHAT_ID (Allowed Chat / Group ID)</label>
          <input
            className="input-field"
            value={chatId}
            onChange={(e) => setChatId(e.target.value)}
            placeholder="-1004398922536"
          />
        </div>

        <div className="field-group">
          <label className="field-label">TELEGRAM_ALLOWED_USER_IDS (Optional comma-separated user IDs)</label>
          <input
            className="input-field"
            value={allowedUsers}
            onChange={(e) => setAllowedUsers(e.target.value)}
            placeholder="e.g. 123456789"
          />
        </div>

        <div style={{ display: "flex", gap: 10, alignItems: "center" }}>
          <button className="btn btn-primary" onClick={handleSaveConfig}>
            <Save size={14} /> Save Telegram Config
          </button>
          {feedback && <span style={{ fontSize: 12.5, color: "var(--accent-green)" }}>{feedback}</span>}
        </div>
      </div>

      <div className="card">
        <strong>Send Test Notification</strong>
        <div style={{ display: "flex", gap: 8 }}>
          <input
            className="input-field"
            value={testMsg}
            onChange={(e) => setTestMsg(e.target.value)}
          />
          <button className="btn" onClick={handleTest}>
            <Send size={14} /> Send Test
          </button>
        </div>
      </div>

      <div className="card">
        <strong>Telegram Audit Logs</strong>
        {logs.length === 0 ? (
          <div style={{ fontSize: 13, color: "var(--text-muted)" }}>No Telegram messages logged yet.</div>
        ) : (
          logs.map((log) => (
            <div key={log.id} className="tool-card">
              <div style={{ display: "flex", justifyContent: "space-between" }}>
                <span>
                  Chat <code>{log.chat_id}</code> · @{log.username}
                </span>
                <span className={`badge ${log.authorized ? "badge-green" : "badge-warn"}`}>
                  {log.authorized ? "Authorized" : "Rejected"}
                </span>
              </div>
              <div style={{ fontSize: 12, color: "var(--text-muted)", marginTop: 4 }}>
                In: {log.message_text}
              </div>
            </div>
          ))
        )}
      </div>
    </div>
  );
};
