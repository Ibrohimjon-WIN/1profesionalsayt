import React, { useEffect, useState } from "react";
import {
  CheckCircle2,
  Cloud,
  Cpu,
  Download,
  Play,
  RefreshCw,
  Trash2,
  Zap,
} from "lucide-react";
import { api, streamPullOllamaModel } from "../services/api";
import { TRANSLATIONS, type Lang } from "../i18n/translations";
import type { ModelsOverview } from "../types";

export const ModelsPage: React.FC<{
  lang: Lang;
  isAdmin: boolean;
  onStatusRefresh: () => void;
}> = ({ lang, isAdmin, onStatusRefresh }) => {
  const t = TRANSLATIONS[lang];
  const [data, setData] = useState<ModelsOverview | null>(null);
  const [loading, setLoading] = useState(true);
  const [pullingModel, setPullingModel] = useState<string | null>(null);
  const [pullStatus, setPullStatus] = useState<{ status: string; percent?: number | null }>({
    status: "",
    percent: 0,
  });
  const [cloudTestResult, setCloudTestResult] = useState<string>("");

  const load = async () => {
    setLoading(true);
    try {
      const res = await api.getModels();
      setData(res);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, []);

  const handleStartOllama = async () => {
    const res = await api.startOllama();
    if (!res.started && res.reason) {
      alert(res.reason);
    }
    setTimeout(() => {
      load();
      onStatusRefresh();
    }, 1500);
  };

  const handlePull = async (modelName: string) => {
    if (!window.confirm(`Download local model "${modelName}" via Ollama?`)) return;
    setPullingModel(modelName);
    setPullStatus({ status: "Starting download...", percent: 0 });
    try {
      await streamPullOllamaModel(modelName, (ev) => {
        if (ev.error) {
          alert(`Download error: ${ev.error}`);
        }
        setPullStatus({ status: ev.status, percent: ev.percent });
      });
      await load();
      onStatusRefresh();
    } catch (err: any) {
      alert(`Download failed: ${err.message}`);
    } finally {
      setPullingModel(null);
    }
  };

  const handleSetActiveLocal = async (modelName: string) => {
    await api.updateSettings({ active_local_model: modelName }, { DEFAULT_LOCAL_MODEL: modelName });
    await load();
    onStatusRefresh();
  };

  const handleDeleteModel = async (modelName: string) => {
    if (!window.confirm(`Remove installed local model "${modelName}" from disk?`)) return;
    await api.deleteOllamaModel(modelName);
    await load();
    onStatusRefresh();
  };

  const handleTestCloud = async () => {
    setCloudTestResult("Testing...");
    const res = await api.testCloudConnection();
    setCloudTestResult(res.ok ? "Connected successfully!" : `Failed: ${res.reason}`);
  };

  if (loading && !data) {
    return <div className="page-container">Loading hardware & AI model inventory...</div>;
  }

  return (
    <div className="page-container">
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
        <div>
          <h2 className="page-title">{t.modelsTitle}</h2>
          <p className="page-subtitle">{t.modelsSub}</p>
        </div>
        <button className="btn" onClick={load}>
          <RefreshCw size={14} /> {t.refresh}
        </button>
      </div>

      {/* Hardware Summary */}
      {data && (
        <div className="card">
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 10 }}>
            <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
              <Cpu size={18} color="var(--accent-green)" />
              <strong>Detected Hardware Profile</strong>
            </div>
            <span className="badge badge-green">
              Recommended: {data.recommended_models.slice(0, 3).join(", ") || "Compact 1.5B-3B"}
            </span>
          </div>
          <div style={{ display: "flex", gap: 18, flexWrap: "wrap", fontSize: 13, color: "var(--text-muted)" }}>
            <span>RAM: <strong style={{ color: "var(--text-main)" }}>{data.hardware.ram_total_gb} GB</strong> ({data.hardware.ram_available_gb} GB free)</span>
            <span>CPU: <strong style={{ color: "var(--text-main)" }}>{data.hardware.cpu_cores_logical} threads</strong></span>
            <span>Disk Free: <strong style={{ color: "var(--text-main)" }}>{data.hardware.disk_free_gb} GB</strong></span>
            <span>GPU: <strong style={{ color: "var(--text-main)" }}>{data.hardware.gpu.name}</strong></span>
          </div>
        </div>
      )}

      {/* Ollama Daemon Status & Setup Wizard */}
      {data && (
        <div className="card">
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 10 }}>
            <div>
              <strong>Local Runtime — Ollama</strong>
              <div style={{ fontSize: 12.5, color: "var(--text-muted)" }}>
                Endpoint: <code>{data.ollama.base_url}</code> ·{" "}
                {data.ollama.running
                  ? `Running (v${data.ollama.version || "active"})`
                  : data.ollama.installed
                  ? "Installed, daemon stopped"
                  : "Not installed on this computer"}
              </div>
            </div>
            <div style={{ display: "flex", gap: 8 }}>
              {!data.ollama.running && data.ollama.installed && (
                <button className="btn btn-primary" onClick={handleStartOllama}>
                  <Play size={14} /> Start Ollama
                </button>
              )}
            </div>
          </div>

          {!data.ollama.installed && (
            <div
              style={{
                padding: 12,
                borderRadius: 8,
                background: "rgba(245, 158, 11, 0.1)",
                border: "1px solid rgba(245, 158, 11, 0.35)",
                fontSize: 13,
              }}
            >
              <strong>Setup Wizard:</strong> Ollama is not detected on this PC. Install Ollama from{" "}
              <code>https://ollama.com/download</code> or run <code>scripts/setup_ollama.bat</code>,
              then click Refresh to download a recommended local model.
            </div>
          )}

          {data.ollama.running && data.needs_setup && (
            <div
              style={{
                padding: 12,
                borderRadius: 8,
                background: "var(--accent-green-soft)",
                border: "1px solid var(--accent-green-border)",
                fontSize: 13,
              }}
            >
              <strong>First-Time Model Setup:</strong> No local Ollama model is installed yet. Pick a{" "}
              <span style={{ color: "var(--accent-green)" }}>Recommended</span> model below (for example{" "}
              <code>qwen2.5:3b</code> or <code>qwen3:1.7b</code>) to enable full Offline Mode.
            </div>
          )}

          {pullingModel && (
            <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
              <div style={{ display: "flex", justifyContent: "space-between", fontSize: 12.5 }}>
                <span>Downloading <strong>{pullingModel}</strong>: {pullStatus.status}</span>
                <span>{pullStatus.percent != null ? `${pullStatus.percent}%` : "..."}</span>
              </div>
              <div className="progress-bar">
                <div className="progress-fill" style={{ width: `${pullStatus.percent || 15}%` }} />
              </div>
            </div>
          )}
        </div>
      )}

      {/* Installed Local Models */}
      {data && data.installed_models.length > 0 && (
        <div className="card">
          <strong>Installed Local Models ({data.installed_models.length})</strong>
          <div className="card-grid">
            {data.installed_models.map((m) => {
              const isActive = data.active_local_model === m.name;
              return (
                <div key={m.name} className="tool-card" style={{ display: "flex", flexDirection: "column", gap: 8 }}>
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                    <strong>{m.name}</strong>
                    {isActive && <span className="badge badge-green">Active</span>}
                  </div>
                  <div style={{ fontSize: 12, color: "var(--text-muted)" }}>Size: {m.size_gb} GB</div>
                  <div style={{ display: "flex", gap: 8, marginTop: "auto" }}>
                    {!isActive && (
                      <button className="btn btn-primary" style={{ padding: "5px 10px", fontSize: 12 }} onClick={() => handleSetActiveLocal(m.name)}>
                        <CheckCircle2 size={13} /> Use Model
                      </button>
                    )}
                    <button className="btn" style={{ padding: "5px 10px", fontSize: 12 }} onClick={() => api.unloadOllamaModel(m.name)}>
                      Unload RAM
                    </button>
                    <button className="btn btn-danger" style={{ padding: "5px 10px", fontSize: 12 }} onClick={() => handleDeleteModel(m.name)}>
                      <Trash2 size={13} />
                    </button>
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* Curated Hardware-Evaluated Catalog */}
      {data && (
        <div className="card">
          <strong>Model Catalog & Hardware Compatibility</strong>
          <div className="card-grid">
            {data.catalog.map((item) => (
              <div key={item.name} className="tool-card" style={{ display: "flex", flexDirection: "column", gap: 8 }}>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 6 }}>
                  <strong>{item.name}</strong>
                  <span
                    className={`badge ${
                      item.compatibility === "recommended"
                        ? "badge-green"
                        : item.compatibility === "too_heavy"
                        ? "badge-warn"
                        : ""
                    }`}
                  >
                    {item.compatibility.replace("_", " ")}
                  </span>
                </div>
                <div style={{ fontSize: 12, color: "var(--text-muted)" }}>
                  {item.family} · ~{item.size_gb} GB · Min RAM {item.min_ram_gb} GB
                </div>
                <div style={{ fontSize: 12 }}>{item.recommended_for}</div>
                <div style={{ marginTop: "auto", display: "flex", gap: 8 }}>
                  {item.installed ? (
                    <span className="badge badge-green">Installed</span>
                  ) : isAdmin ? (
                    <button
                      className="btn btn-primary"
                      style={{ padding: "6px 11px", fontSize: 12 }}
                      disabled={!data.ollama.running || Boolean(pullingModel)}
                      onClick={() => handlePull(item.name)}
                    >
                      <Download size={13} /> Download
                    </button>
                  ) : (
                    <span className="badge">Local</span>
                  )}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Cloud Provider Summary */}
      {data && (
        <div className="card">
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
            <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <Cloud size={18} color="var(--accent-green)" />
              <strong>{t.cloudProvider} ({data.cloud.provider_name})</strong>
            </div>
            {isAdmin && (
              <button className="btn" onClick={handleTestCloud}>
                <Zap size={14} /> Test Connection
              </button>
            )}
          </div>
          <div style={{ fontSize: 13, color: "var(--text-muted)" }}>
            Status: <strong style={{ color: "var(--text-main)" }}>{data.cloud.enabled ? "Enabled" : "Disabled"}</strong> ·
            Model: <code>{data.cloud.active_model}</code>
            {isAdmin && (
              <>
                {" "}· Endpoint: <code>{data.cloud.base_url}</code> · API Key:{" "}
                <code>{data.cloud.api_key_configured ? data.cloud.api_key_masked : "Not configured"}</code>
              </>
            )}
          </div>
          {cloudTestResult && (
            <div style={{ fontSize: 12.5, color: "var(--accent-green)" }}>{cloudTestResult}</div>
          )}
        </div>
      )}
    </div>
  );
};
