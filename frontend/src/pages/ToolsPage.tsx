import React, { useEffect, useState } from "react";
import { Activity, Play, ShieldCheck, Wrench } from "lucide-react";
import { t, type LangCode } from "../i18n/translations";
import { api } from "../services/api";
import type { ToolInfo } from "../types";

export const ToolsPage: React.FC<{ lang: LangCode }> = ({ lang }) => {
  const [tools, setTools] = useState<ToolInfo[]>([]);
  const [permissions, setPermissions] = useState<Record<string, boolean | string>>({});
  const [logs, setLogs] = useState<any[]>([]);
  const [diagResult, setDiagResult] = useState<any>(null);

  const load = async () => {
    const res = await api.getTools();
    setTools(res.tools);
    setPermissions(res.permissions);
    setLogs(res.logs);
  };

  useEffect(() => {
    load().catch(() => {});
  }, []);

  const runDiagnostics = async () => {
    const res = await api.executeTool("system_diagnostics", {}, true);
    setDiagResult(res);
    load();
  };

  return (
    <div className="page-container">
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
        <div>
          <h2 className="page-title">{t(lang, "toolsTitle")}</h2>
          <p className="page-subtitle">{t(lang, "toolsSubtitle")}</p>
        </div>
        <button className="btn btn-primary" onClick={runDiagnostics}>
          <Play size={14} /> {t(lang, "runDiagnostics")}
        </button>
      </div>

      {diagResult && (
        <div className="card">
          <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <Activity size={16} color="var(--accent-green)" />
            <strong>Latest Diagnostics Output</strong>
          </div>
          <pre style={{ fontSize: 12, overflowX: "auto", background: "#0D0F10", padding: 10, borderRadius: 8 }}>
            {JSON.stringify(diagResult, null, 2)}
          </pre>
        </div>
      )}

      <div className="card">
        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
          <Wrench size={16} color="var(--accent-green)" />
          <strong>Registered Tools ({tools.length})</strong>
        </div>
        <div className="card-grid">
          {tools.map((t) => (
            <div key={t.name} className="tool-card">
              <div style={{ display: "flex", justifyContent: "space-between", marginBottom: 4 }}>
                <strong>{t.name}</strong>
                <span className="badge">{t.category}</span>
              </div>
              <div style={{ fontSize: 12, color: "var(--text-muted)" }}>{t.description}</div>
            </div>
          ))}
        </div>
      </div>

      <div className="card">
        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
          <ShieldCheck size={16} color="var(--accent-green)" />
          <strong>Recent Tool Execution History</strong>
        </div>
        {logs.length === 0 ? (
          <div style={{ fontSize: 13, color: "var(--text-muted)" }}>No tool executions recorded yet.</div>
        ) : (
          <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
            {logs.slice(0, 20).map((log) => (
              <div key={log.id} className="tool-card">
                <div style={{ display: "flex", justifyContent: "space-between", fontSize: 12.5 }}>
                  <span>
                    <strong>{log.tool_name}</strong> · perm: <code>{log.permission_status}</code>
                  </span>
                  <span className={`badge ${log.execution_status === "success" ? "badge-green" : "badge-warn"}`}>
                    {log.execution_status}
                  </span>
                </div>
                <div style={{ fontSize: 11.5, color: "var(--text-muted)", marginTop: 4 }}>
                  {log.created_at}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      <div className="card">
        <strong>Active Permission Summary</strong>
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
          {Object.entries(permissions).map(([k, v]) => (
            <span key={k} className="badge">
              {k}: {String(v)}
            </span>
          ))}
        </div>
      </div>
    </div>
  );
};
