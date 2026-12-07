import React, { useEffect, useState } from "react";
import {
  Ban,
  Check,
  LogOut,
  RefreshCw,
  Send,
  Shield,
  Terminal,
  Users,
  X,
} from "lucide-react";
import { api } from "../services/api";
import { TRANSLATIONS, type Lang } from "../i18n/translations";

interface AdminPanelPageProps {
  lang: Lang;
  onLogout: () => void;
}

export const AdminPanelPage: React.FC<AdminPanelPageProps> = ({ lang, onLogout }) => {
  const t = TRANSLATIONS[lang];
  const [data, setData] = useState<any>(null);
  const [broadcastText, setBroadcastText] = useState("");
  const [notice, setNotice] = useState("");
  const [loading, setLoading] = useState(true);

  const load = async () => {
    setLoading(true);
    try {
      const res = await api.adminOverview();
      setData(res);
    } catch (err: any) {
      setNotice(err.message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, []);

  const handleUserAction = async (userId: string, action: "approve" | "reject" | "block") => {
    await api.adminUserAction(userId, action);
    load();
  };

  const handleBroadcast = async () => {
    if (!broadcastText.trim()) return;
    const res = await api.adminBroadcast(broadcastText.trim());
    setBroadcastText("");
    setNotice(`Sent to ${res.sent_count} user(s).`);
    setTimeout(() => setNotice(""), 3000);
  };

  if (loading && !data) {
    return <div className="page-container">Loading Admin Panel...</div>;
  }

  return (
    <div className="page-container">
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 10 }}>
        <div>
          <h2 className="page-title">{t.adminPanelTitle}</h2>
          <p className="page-subtitle">{t.adminPanelSub}</p>
        </div>
        <div style={{ display: "flex", gap: 8 }}>
          <button className="btn" onClick={load}>
            <RefreshCw size={14} /> {t.refresh}
          </button>
          <button className="btn btn-danger" onClick={onLogout}>
            <LogOut size={14} /> {t.logoutBtn}
          </button>
        </div>
      </div>

      {/* Secrets & Bot Health */}
      {data && (
        <div className="card">
          <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <Shield size={16} color="var(--accent-green)" />
            <strong>Security & Runtime Overview</strong>
          </div>
          <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
            <span className={`badge ${data.secrets_configured?.cloud_api_key ? "badge-green" : "badge-warn"}`}>
              Cloud API Key: {data.secrets_configured?.cloud_api_key ? "Configured" : "Missing"}
            </span>
            <span className={`badge ${data.secrets_configured?.telegram_bot_token ? "badge-green" : "badge-warn"}`}>
              Telegram Bot: {data.telegram_status?.running ? `@${data.telegram_status.bot_username} (${data.telegram_status.mode})` : "Stopped"}
            </span>
            <span className={`badge ${data.secrets_configured?.admin_password ? "badge-green" : "badge-warn"}`}>
              Admin Auth: {data.secrets_configured?.admin_password ? "Protected" : "Unset"}
            </span>
          </div>
        </div>
      )}

      {/* Telegram Registered Users */}
      <div className="card">
        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
          <Users size={16} color="var(--accent-green)" />
          <strong>{t.tgUsersTitle} ({data?.telegram_users?.length || 0})</strong>
        </div>
        {!data?.telegram_users?.length ? (
          <div style={{ fontSize: 13, color: "var(--text-muted)" }}>No registered Telegram users yet.</div>
        ) : (
          <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
            {data.telegram_users.map((u: any) => (
              <div
                key={u.user_id}
                className="tool-card"
                style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 10 }}
              >
                <div>
                  <div>
                    <strong>{u.full_name || "User"}</strong>{" "}
                    <span style={{ color: "var(--text-muted)" }}>@{u.username || "-"}</span>{" "}
                    <span className={`badge ${u.role === "admin" || u.status === "approved" ? "badge-green" : "badge-warn"}`}>
                      {u.role === "admin" ? "ADMIN" : u.status.toUpperCase()}
                    </span>
                  </div>
                  <div style={{ fontSize: 12, color: "var(--text-muted)" }}>
                    ID: {u.user_id} · Tel: {u.phone || "-"} · {u.purpose || "-"} · Msgs: {u.message_count}
                  </div>
                </div>
                {u.role !== "admin" && (
                  <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                    {u.status !== "approved" && (
                      <button
                        className="btn btn-primary"
                        style={{ padding: "5px 10px", fontSize: 12 }}
                        onClick={() => handleUserAction(u.user_id, "approve")}
                      >
                        <Check size={13} /> {t.approveUser}
                      </button>
                    )}
                    {u.status === "pending" && (
                      <button
                        className="btn"
                        style={{ padding: "5px 10px", fontSize: 12 }}
                        onClick={() => handleUserAction(u.user_id, "reject")}
                      >
                        <X size={13} /> {t.rejectUser}
                      </button>
                    )}
                    {u.status !== "blocked" && (
                      <button
                        className="btn btn-danger"
                        style={{ padding: "5px 10px", fontSize: 12 }}
                        onClick={() => handleUserAction(u.user_id, "block")}
                      >
                        <Ban size={13} /> {t.blockUser}
                      </button>
                    )}
                  </div>
                )}
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Broadcast */}
      <div className="card">
        <strong>{t.broadcastTitle}</strong>
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
          <input
            className="input-field"
            style={{ flex: 1, minWidth: 220 }}
            value={broadcastText}
            onChange={(e) => setBroadcastText(e.target.value)}
            placeholder={t.broadcastPlaceholder}
          />
          <button className="btn btn-primary" onClick={handleBroadcast}>
            <Send size={14} /> {t.sendBroadcast}
          </button>
        </div>
        {notice && <div style={{ fontSize: 12.5, color: "var(--accent-green)" }}>{notice}</div>}
      </div>

      {/* Recent Server Logs */}
      <div className="card">
        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
          <Terminal size={16} color="var(--accent-green)" />
          <strong>{t.serverLogsTitle}</strong>
        </div>
        <pre
          style={{
            fontSize: 11.5,
            background: "#0D0F10",
            padding: 10,
            borderRadius: 8,
            maxHeight: 260,
            overflow: "auto",
            color: "var(--text-muted)",
          }}
        >
          {(data?.recent_server_logs || []).join("\n") || "No logs yet."}
        </pre>
      </div>
    </div>
  );
};
