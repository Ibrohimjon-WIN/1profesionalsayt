import React, { useEffect, useState } from "react";
import { Archive, Brain, Cloud, Download, Lock, Save, Trash2 } from "lucide-react";
import { api, getAdminToken, getApiBase } from "../services/api";
import type { MemoryItem } from "../types";

export const SettingsPage: React.FC<{ onStatusRefresh: () => void }> = ({ onStatusRefresh }) => {
  const [settings, setSettings] = useState<any>(null);
  const [secrets, setSecrets] = useState<any>(null);
  const [cloudApiKey, setCloudApiKey] = useState("");
  const [memories, setMemories] = useState<MemoryItem[]>([]);
  const [memKey, setMemKey] = useState("");
  const [memVal, setMemVal] = useState("");
  const [backups, setBackups] = useState<any[]>([]);
  const [savedNotice, setSavedNotice] = useState("");

  const load = async () => {
    const [cfg, mem, bkp] = await Promise.all([api.getSettings(), api.getMemory(), api.getBackups()]);
    setSettings(cfg.settings);
    setSecrets(cfg.secrets_status);
    setMemories(mem.memories);
    setBackups(bkp.backups);
  };

  useEffect(() => {
    load().catch(() => {});
  }, []);

  if (!settings) {
    return <div className="page-container">Loading settings...</div>;
  }

  const handleSaveAll = async () => {
    const envUpdates: Record<string, string> = {
      AI_MODE: settings.ai_mode,
      CLOUD_AI_ENABLED: String(Boolean(settings.cloud_ai_enabled)),
      CLOUD_PROVIDER_NAME: settings.cloud_provider_name || "OpenAI",
      CLOUD_API_BASE_URL: settings.cloud_api_base_url || "https://api.openai.com/v1",
      DEFAULT_CLOUD_MODEL: settings.active_cloud_model || "gpt-4o-mini",
      ALLOW_CLOUD_FILE_CONTEXT: String(Boolean(settings.allow_cloud_file_context)),
    };
    if (cloudApiKey.trim()) {
      envUpdates.CLOUD_API_KEY = cloudApiKey.trim();
    }
    await api.updateSettings(settings, envUpdates);
    setCloudApiKey("");
    setSavedNotice("Settings saved.");
    onStatusRefresh();
    setTimeout(() => setSavedNotice(""), 2500);
  };

  const handleAddMemory = async () => {
    if (!memKey.trim() || !memVal.trim()) return;
    await api.upsertMemory("preference", memKey.trim(), memVal.trim());
    setMemKey("");
    setMemVal("");
    load();
  };

  const handleCreateBackup = async () => {
    await api.createBackup();
    load();
  };

  const handleRestoreFile = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    if (!window.confirm("Restore database from this backup archive?")) return;
    await api.restoreBackup(file);
    alert("Backup restored successfully.");
    load();
  };

  return (
    <div className="page-container">
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
        <div>
          <h2 className="page-title">Settings & Privacy</h2>
          <p className="page-subtitle">
            Configure AI routing, Cloud API keys, computer permissions, memory, and portable backups.
          </p>
        </div>
        <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
          {savedNotice && <span style={{ color: "var(--accent-green)", fontSize: 13 }}>{savedNotice}</span>}
          <button className="btn btn-primary" onClick={handleSaveAll}>
            <Save size={14} /> Save Settings
          </button>
        </div>
      </div>

      {/* General & AI Routing */}
      <div className="card">
        <strong>General & AI Routing Mode</strong>
        <div className="card-grid">
          <div className="field-group">
            <label className="field-label">AI Operating Mode</label>
            <select
              className="input-field"
              value={settings.ai_mode}
              onChange={(e) => setSettings({ ...settings, ai_mode: e.target.value })}
            >
              <option value="auto">Automatic (Cloud online / Local fallback)</option>
              <option value="local">Local AI Only (Ollama)</option>
              <option value="cloud">Cloud AI Only</option>
            </select>
          </div>
          <div className="field-group">
            <label className="field-label">Language Preference</label>
            <select
              className="input-field"
              value={settings.language}
              onChange={(e) => setSettings({ ...settings, language: e.target.value })}
            >
              <option value="auto">Auto (Match User Language — Uzbek / English)</option>
              <option value="uz">Uzbek</option>
              <option value="en">English</option>
            </select>
          </div>
        </div>
      </div>

      {/* Cloud Provider */}
      <div className="card">
        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
          <Cloud size={16} color="var(--accent-green)" />
          <strong>Cloud AI Provider (OpenAI-Compatible)</strong>
        </div>

        <label style={{ display: "flex", alignItems: "center", gap: 8, fontSize: 13 }}>
          <input
            type="checkbox"
            checked={Boolean(settings.cloud_ai_enabled)}
            onChange={(e) => setSettings({ ...settings, cloud_ai_enabled: e.target.checked })}
          />
          <span>Enable Cloud AI when Online</span>
        </label>

        <div className="card-grid">
          <div className="field-group">
            <label className="field-label">Provider Name</label>
            <input
              className="input-field"
              value={settings.cloud_provider_name || ""}
              onChange={(e) => setSettings({ ...settings, cloud_provider_name: e.target.value })}
            />
          </div>
          <div className="field-group">
            <label className="field-label">Base URL</label>
            <input
              className="input-field"
              value={settings.cloud_api_base_url || ""}
              onChange={(e) => setSettings({ ...settings, cloud_api_base_url: e.target.value })}
            />
          </div>
          <div className="field-group">
            <label className="field-label">Cloud Model Name</label>
            <input
              className="input-field"
              value={settings.active_cloud_model || ""}
              onChange={(e) => setSettings({ ...settings, active_cloud_model: e.target.value })}
            />
          </div>
          <div className="field-group">
            <label className="field-label">API Key (stored in .env, never exposed)</label>
            <input
              className="input-field"
              type="password"
              value={cloudApiKey}
              onChange={(e) => setCloudApiKey(e.target.value)}
              placeholder={
                secrets?.cloud_api_key_configured
                  ? `Configured (${secrets.cloud_api_key_masked})`
                  : "sk-..."
              }
            />
          </div>
        </div>
      </div>

      {/* Computer Permissions & Privacy */}
      <div className="card">
        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
          <Lock size={16} color="var(--accent-green)" />
          <strong>Computer Permissions & Privacy</strong>
        </div>

        <label style={{ display: "flex", alignItems: "center", gap: 8, fontSize: 13 }}>
          <input
            type="checkbox"
            checked={Boolean(settings.allow_cloud_file_context)}
            onChange={(e) => setSettings({ ...settings, allow_cloud_file_context: e.target.checked })}
          />
          <span>Allow sending attached local file contents to Cloud AI (disabled by default for privacy)</span>
        </label>

        <div className="card-grid">
          {Object.entries(settings.permissions || {}).map(([perm, val]) => (
            <div key={perm} className="field-group">
              <label className="field-label">{perm}</label>
              <select
                className="input-field"
                value={String(val)}
                onChange={(e) => {
                  const raw = e.target.value;
                  const parsed = raw === "true" ? true : raw === "false" ? false : "ask";
                  setSettings({
                    ...settings,
                    permissions: { ...settings.permissions, [perm]: parsed },
                  });
                }}
              >
                <option value="true">Allowed</option>
                <option value="ask">Ask Confirmation</option>
                <option value="false">Blocked</option>
              </select>
            </div>
          ))}
        </div>
      </div>

      {/* Persistent User Memory */}
      <div className="card">
        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
          <Brain size={16} color="var(--accent-green)" />
          <strong>User Preferences & Memory</strong>
        </div>
        <div style={{ display: "flex", gap: 8 }}>
          <input
            className="input-field"
            placeholder="Key (e.g. preferred_language)"
            value={memKey}
            onChange={(e) => setMemKey(e.target.value)}
          />
          <input
            className="input-field"
            placeholder="Value (e.g. Uzbek)"
            value={memVal}
            onChange={(e) => setMemVal(e.target.value)}
          />
          <button className="btn btn-primary" onClick={handleAddMemory}>
            Add
          </button>
        </div>
        {memories.map((m) => (
          <div
            key={m.id}
            style={{
              display: "flex",
              justifyContent: "space-between",
              alignItems: "center",
              padding: "6px 10px",
              background: "var(--bg-primary)",
              borderRadius: 6,
            }}
          >
            <span>
              <strong>{m.key}:</strong> {m.value}
            </span>
            <button
              className="btn-icon"
              onClick={async () => {
                await api.deleteMemory(m.id);
                load();
              }}
            >
              <Trash2 size={13} />
            </button>
          </div>
        ))}
      </div>

      {/* Portable Backup & Restore */}
      <div className="card">
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
          <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <Archive size={16} color="var(--accent-green)" />
            <strong>Portable Backup & Restore</strong>
          </div>
          <div style={{ display: "flex", gap: 8 }}>
            <button className="btn btn-primary" onClick={handleCreateBackup}>
              Create Backup
            </button>
            <label className="btn" style={{ cursor: "pointer" }}>
              Restore Backup
              <input type="file" accept=".zip" style={{ display: "none" }} onChange={handleRestoreFile} />
            </label>
          </div>
        </div>
        {backups.map((b) => (
          <div
            key={b.filename}
            style={{
              display: "flex",
              justifyContent: "space-between",
              alignItems: "center",
              padding: "8px 10px",
              background: "var(--bg-primary)",
              borderRadius: 6,
              fontSize: 12.5,
            }}
          >
            <span>{b.filename} ({Math.round(b.size_bytes / 1024)} KB)</span>
            <a
              className="btn"
              style={{ padding: "4px 9px", fontSize: 12, textDecoration: "none" }}
              href={`${getApiBase()}/api/backups/download/${encodeURIComponent(b.filename)}?token=${encodeURIComponent(getAdminToken())}`}
            >
              <Download size={12} /> Download
            </a>
          </div>
        ))}
      </div>
    </div>
  );
};
