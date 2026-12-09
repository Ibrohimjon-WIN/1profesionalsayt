import React, { useEffect, useState } from "react";
import { Check, Lock, LogOut, RefreshCw, Send, Shield, Users, X } from "lucide-react";
import { t, type LangCode } from "../i18n/translations";
import { api } from "../services/api";

interface AdminModalProps {
  open: boolean;
  onClose: () => void;
  lang: LangCode;
}

const SESSION_KEY = "argon_admin_token_v1";

export const AdminModal: React.FC<AdminModalProps> = ({ open, onClose, lang }) => {
  const [token, setToken] = useState<string>(() => sessionStorage.getItem(SESSION_KEY) || "");
  const [username, setUsername] = useState("admin");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [overview, setOverview] = useState<any>(null);
  const [broadcastMsg, setBroadcastMsg] = useState("");
  const [notice, setNotice] = useState("");

  const fetchOverview = async (tok: string) => {
    setLoading(true);
    setError("");
    try {
      const data = await api.adminOverview(tok);
      setOverview(data);
    } catch (err: any) {
      sessionStorage.removeItem(SESSION_KEY);
      setToken("");
      setOverview(null);
      setError(err.message || "Session expired");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (open && token) {
      fetchOverview(token);
    }
  }, [open, token]);

  if (!open) return null;

  const handleLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    setLoading(true);
    try {
      const res = await api.adminLogin(username, password);
      sessionStorage.setItem(SESSION_KEY, res.token);
      setToken(res.token);
      setPassword("");
      await fetchOverview(res.token);
    } catch (err: any) {
      setError(err.message || "Login failed");
    } finally {
      setLoading(false);
    }
  };

  const handleLogout = () => {
    sessionStorage.removeItem(SESSION_KEY);
    setToken("");
    setOverview(null);
  };

  const handleUserAction = async (userId: string, action: "approve" | "reject" | "block") => {
    if (!token) return;
    await api.adminTelegramUserAction(token, userId, action);
    await fetchOverview(token);
  };

  const handleBroadcast = async () => {
    if (!token || !broadcastMsg.trim()) return;
    const res = await api.adminTelegramBroadcast(token, broadcastMsg.trim());
    setBroadcastMsg("");
    setNotice(`Sent to ${res.sent_count} user(s).`);
    setTimeout(() => setNotice(""), 2500);
  };

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal-panel" onClick={(e) => e.stopPropagation()}>
        <div className="modal-header">
          <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
            <Shield size={18} color="var(--accent-green)" />
            <strong>{token ? t(lang, "adminPanelTitle") : t(lang, "adminLoginTitle")}</strong>
          </div>
          <div style={{ display: "flex", gap: 8 }}>
            {token && (
              <>
                <button className="btn-icon" onClick={() => fetchOverview(token)} title={t(lang, "refresh")}>
                  <RefreshCw size={14} />
                </button>
                <button className="btn btn-danger" style={{ padding: "5px 10px", fontSize: 12 }} onClick={handleLogout}>
                  <LogOut size={13} /> {t(lang, "adminLogout")}
                </button>
              </>
            )}
            <button className="btn-icon" onClick={onClose}>
              <X size={16} />
            </button>
          </div>
        </div>

        <div className="modal-body">
          {!token ? (
            <form onSubmit={handleLogin} style={{ display: "flex", flexDirection: "column", gap: 14 }}>
              <p style={{ color: "var(--text-muted)", fontSize: 13 }}>{t(lang, "adminLoginSub")}</p>
              <div className="field-group">
                <label className="field-label">{t(lang, "adminUserLabel")}</label>
                <input
                  className="input-field"
                  value={username}
                  onChange={(e) => setUsername(e.target.value)}
                  autoComplete="username"
                  required
                />
              </div>
              <div className="field-group">
                <label className="field-label">{t(lang, "adminPassLabel")}</label>
                <input
                  className="input-field"
                  type="password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  autoComplete="current-password"
                  required
                />
              </div>
              {error && <div style={{ color: "var(--danger)", fontSize: 12.5 }}>{error}</div>}
              <button className="btn btn-primary" type="submit" disabled={loading}>
                <Lock size={14} /> {t(lang, "adminSignIn")}
              </button>
            </form>
          ) : loading && !overview ? (
            <div style={{ padding: 20, color: "var(--text-muted)" }}>Loading...</div>
          ) : overview ? (
            <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
              <div className="tool-card">
                <div className="tool-card-head">
                  <span>{t(lang, "adminSecretsStatus")}</span>
                  <span className="badge badge-green">Admin: {overview.admin}</span>
                </div>
                <div style={{ fontSize: 12, color: "var(--text-muted)", display: "flex", flexWrap: "wrap", gap: 12 }}>
                  <span>Cloud Key: <code>{overview.secrets_masked?.cloud_api_key || "unset"}</code></span>
                  <span>Bot Token: <code>{overview.secrets_masked?.telegram_bot_token || "unset"}</code></span>
                  <span>Bot Mode: <code>{overview.telegram_status?.mode}</code></span>
                  <span>RAM: <code>{overview.hardware?.ram_percent}%</code></span>
                </div>
              </div>

              <div className="tool-card">
                <div className="tool-card-head">
                  <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
                    <Users size={14} /> {t(lang, "adminUsers")} ({overview.telegram_users?.length || 0})
                  </span>
                </div>
                {(!overview.telegram_users || overview.telegram_users.length === 0) ? (
                  <div style={{ fontSize: 12.5, color: "var(--text-muted)" }}>{t(lang, "adminNoUsers")}</div>
                ) : (
                  <div style={{ display: "flex", flexDirection: "column", gap: 8, maxHeight: 220, overflowY: "auto" }}>
                    {overview.telegram_users.map((u: any) => (
                      <div
                        key={u.user_id}
                        style={{
                          display: "flex",
                          justifyContent: "space-between",
                          alignItems: "center",
                          gap: 8,
                          flexWrap: "wrap",
                          padding: "8px 10px",
                          background: "var(--bg-primary)",
                          borderRadius: 8,
                        }}
                      >
                        <div style={{ fontSize: 12 }}>
                          <strong>{u.full_name || u.username || u.user_id}</strong>{" "}
                          <span style={{ color: "var(--text-muted)" }}>@{u.username || "-"} · {u.user_id}</span>
                          <div style={{ color: "var(--text-muted)", fontSize: 11 }}>
                            {u.role} · {u.status} · msgs: {u.message_count} {u.purpose ? `· ${u.purpose}` : ""}
                          </div>
                        </div>
                        {u.role !== "admin" && (
                          <div style={{ display: "flex", gap: 6 }}>
                            {u.status !== "approved" && (
                              <button
                                className="btn btn-primary"
                                style={{ padding: "4px 8px", fontSize: 11 }}
                                onClick={() => handleUserAction(u.user_id, "approve")}
                              >
                                <Check size={12} /> {t(lang, "adminApprove")}
                              </button>
                            )}
                            {u.status === "pending" && (
                              <button
                                className="btn"
                                style={{ padding: "4px 8px", fontSize: 11 }}
                                onClick={() => handleUserAction(u.user_id, "reject")}
                              >
                                {t(lang, "adminReject")}
                              </button>
                            )}
                            {u.status !== "blocked" && (
                              <button
                                className="btn btn-danger"
                                style={{ padding: "4px 8px", fontSize: 11 }}
                                onClick={() => handleUserAction(u.user_id, "block")}
                              >
                                {t(lang, "adminBlock")}
                              </button>
                            )}
                          </div>
                        )}
                      </div>
                    ))}
                  </div>
                )}
              </div>

              <div className="tool-card">
                <div className="tool-card-head">
                  <span>{t(lang, "adminBroadcast")}</span>
                  {notice && <span style={{ fontSize: 11.5 }}>{notice}</span>}
                </div>
                <div style={{ display: "flex", gap: 8 }}>
                  <input
                    className="input-field"
                    value={broadcastMsg}
                    onChange={(e) => setBroadcastMsg(e.target.value)}
                    placeholder="Telegram foydalanuvchilariga xabar..."
                  />
                  <button className="btn btn-primary" onClick={handleBroadcast}>
                    <Send size={13} /> {t(lang, "adminSend")}
                  </button>
                </div>
              </div>
            </div>
          ) : null}
        </div>
      </div>
    </div>
  );
};
