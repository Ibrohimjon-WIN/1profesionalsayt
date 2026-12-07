import React, { useState } from "react";
import { Lock, X } from "lucide-react";
import { api, setAdminToken } from "../services/api";
import { TRANSLATIONS, type Lang } from "../i18n/translations";

interface AdminLoginModalProps {
  open: boolean;
  lang: Lang;
  onClose: () => void;
  onAuthenticated: () => void;
}

export const AdminLoginModal: React.FC<AdminLoginModalProps> = ({
  open,
  lang,
  onClose,
  onAuthenticated,
}) => {
  const t = TRANSLATIONS[lang];
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  if (!open) return null;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    setLoading(true);
    try {
      const res = await api.adminLogin(username, password);
      setAdminToken(res.token);
      setUsername("");
      setPassword("");
      onAuthenticated();
    } catch (err: any) {
      setError(err.message || "Login failed");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal-card" onClick={(e) => e.stopPropagation()}>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
          <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <Lock size={17} color="var(--accent-green)" />
            <strong>{t.adminLoginTitle}</strong>
          </div>
          <button className="btn-icon" onClick={onClose} type="button">
            <X size={15} />
          </button>
        </div>
        <p style={{ fontSize: 12.5, color: "var(--text-muted)" }}>{t.adminLoginSub}</p>

        <form onSubmit={handleSubmit} style={{ display: "flex", flexDirection: "column", gap: 12 }}>
          <div className="field-group">
            <label className="field-label">{t.usernameLabel}</label>
            <input
              className="input-field"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              autoFocus
              required
            />
          </div>
          <div className="field-group">
            <label className="field-label">{t.passwordLabel}</label>
            <input
              className="input-field"
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
            />
          </div>
          {error && <div style={{ fontSize: 12.5, color: "#FCA5A5" }}>{error}</div>}
          <div style={{ display: "flex", gap: 8, justifyContent: "flex-end" }}>
            <button className="btn" type="button" onClick={onClose}>
              {t.cancelBtn}
            </button>
            <button className="btn btn-primary" type="submit" disabled={loading}>
              {t.loginBtn}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};
