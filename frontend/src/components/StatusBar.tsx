import React from "react";
import { Activity, Cpu, HardDrive, Menu, RefreshCw, Wifi, WifiOff } from "lucide-react";
import { LANG_LABELS, t, type LangCode } from "../i18n/translations";
import type { SystemStatus } from "../types";

interface StatusBarProps {
  lang: LangCode;
  onChangeLang: (lang: LangCode) => void;
  status: SystemStatus | null;
  onRefreshConnectivity: () => void;
  onOpenMobileMenu: () => void;
}

export const StatusBar: React.FC<StatusBarProps> = ({
  lang,
  onChangeLang,
  status,
  onRefreshConnectivity,
  onOpenMobileMenu,
}) => {
  const online = status?.connectivity.online ?? false;
  const route = status?.active_route;
  const hw = status?.hardware;

  return (
    <header className="status-bar">
      <div className="status-left">
        <button className="btn-icon mobile-menu-btn" onClick={onOpenMobileMenu} aria-label="Menu">
          <Menu size={18} />
        </button>

        <button
          className={`status-pill ${online ? "online" : "offline"}`}
          onClick={onRefreshConnectivity}
          title="Refresh connectivity"
          style={{ cursor: "pointer" }}
        >
          <span className="dot" />
          {online ? <Wifi size={13} /> : <WifiOff size={13} />}
          <span>{online ? t(lang, "onlineMode") : t(lang, "offlineMode")}</span>
          <RefreshCw size={11} style={{ opacity: 0.7 }} />
        </button>

        <div className="status-pill">
          <Cpu size={13} color="var(--accent-green)" />
          <span>
            {route && route.provider !== "none"
              ? `${route.provider.toUpperCase()} · ${route.model}`
              : t(lang, "noModelActive")}
          </span>
        </div>
      </div>

      <div className="status-right">
        <div className="metric-chip">
          <Activity size={12} color="var(--accent-green)" />
          <span>CPU</span>
          <strong>{hw ? `${hw.cpu_percent}%` : "--"}</strong>
        </div>

        <div className="metric-chip">
          <HardDrive size={12} color="var(--accent-green)" />
          <span>RAM</span>
          <strong>
            {hw ? `${hw.ram_used_gb}/${hw.ram_total_gb} GB (${hw.ram_percent}%)` : "--"}
          </strong>
        </div>

        {hw?.gpu?.available && (
          <div className="metric-chip" title={hw.gpu.name}>
            <span>GPU</span>
            <strong>
              {hw.gpu.usage_percent !== null
                ? `${hw.gpu.usage_percent}%`
                : hw.gpu.name.slice(0, 18)}
            </strong>
          </div>
        )}

        <div className="lang-switch" role="group" aria-label="Language">
          {(["uz", "ru", "en"] as LangCode[]).map((code) => (
            <button
              key={code}
              type="button"
              className={`lang-btn ${lang === code ? "active" : ""}`}
              onClick={() => onChangeLang(code)}
            >
              {LANG_LABELS[code]}
            </button>
          ))}
        </div>
      </div>
    </header>
  );
};
