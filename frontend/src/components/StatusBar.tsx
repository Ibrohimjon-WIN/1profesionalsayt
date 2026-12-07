import React from "react";
import { Activity, Cpu, HardDrive, Menu, RefreshCw, Wifi, WifiOff } from "lucide-react";
import { TRANSLATIONS, type Lang } from "../i18n/translations";
import type { SystemStatus } from "../types";

interface StatusBarProps {
  lang: Lang;
  onChangeLang: (lang: Lang) => void;
  onOpenMobileMenu: () => void;
  status: SystemStatus | null;
  onRefreshConnectivity: () => void;
}

export const StatusBar: React.FC<StatusBarProps> = ({
  lang,
  onChangeLang,
  onOpenMobileMenu,
  status,
  onRefreshConnectivity,
}) => {
  const t = TRANSLATIONS[lang];
  const online = status?.connectivity.online ?? false;
  const route = status?.active_route;
  const hw = status?.hardware;

  return (
    <header className="status-bar">
      <div className="status-left">
        <button
          className="btn-icon mobile-only"
          onClick={onOpenMobileMenu}
          type="button"
          aria-label="Menu"
        >
          <Menu size={17} />
        </button>

        <button
          className={`status-pill ${online ? "online" : "offline"}`}
          onClick={onRefreshConnectivity}
          title="Connectivity"
          style={{ cursor: "pointer" }}
        >
          <span className="dot" />
          {online ? <Wifi size={13} /> : <WifiOff size={13} />}
          <span>{online ? t.onlineMode : t.offlineMode}</span>
          <RefreshCw size={11} style={{ opacity: 0.7 }} />
        </button>

        <div className="status-pill hide-xs">
          <Cpu size={13} color="var(--accent-green)" />
          <span>
            {route && route.provider !== "none"
              ? `${route.provider.toUpperCase()} · ${route.model}`
              : t.noModelActive}
          </span>
        </div>
      </div>

      <div className="status-right">
        <div className="lang-switcher" role="group" aria-label="Language">
          {(["uz", "ru", "en"] as Lang[]).map((code) => (
            <button
              key={code}
              type="button"
              className={`lang-btn ${lang === code ? "active" : ""}`}
              onClick={() => onChangeLang(code)}
            >
              {code.toUpperCase()}
            </button>
          ))}
        </div>

        <div className="metric-chip hide-sm">
          <Activity size={12} color="var(--accent-green)" />
          <span>CPU</span>
          <strong>{hw ? `${hw.cpu_percent}%` : "--"}</strong>
        </div>

        <div className="metric-chip hide-md">
          <HardDrive size={12} color="var(--accent-green)" />
          <span>RAM</span>
          <strong>
            {hw ? `${hw.ram_used_gb}/${hw.ram_total_gb} GB (${hw.ram_percent}%)` : "--"}
          </strong>
        </div>
      </div>
    </header>
  );
};
