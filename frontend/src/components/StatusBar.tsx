import React from "react";
import { Activity, Cpu, HardDrive, RefreshCw, Wifi, WifiOff } from "lucide-react";
import type { SystemStatus } from "../types";

interface StatusBarProps {
  status: SystemStatus | null;
  onRefreshConnectivity: () => void;
}

export const StatusBar: React.FC<StatusBarProps> = ({ status, onRefreshConnectivity }) => {
  const online = status?.connectivity.online ?? false;
  const route = status?.active_route;
  const hw = status?.hardware;

  return (
    <header className="status-bar">
      <div className="status-left">
        <button
          className={`status-pill ${online ? "online" : "offline"}`}
          onClick={onRefreshConnectivity}
          title="Click to re-check internet connectivity"
          style={{ cursor: "pointer" }}
        >
          <span className="dot" />
          {online ? <Wifi size={13} /> : <WifiOff size={13} />}
          <span>{online ? "ONLINE MODE" : "OFFLINE MODE"}</span>
          <RefreshCw size={11} style={{ opacity: 0.7 }} />
        </button>

        <div className="status-pill">
          <Cpu size={13} color="var(--accent-green)" />
          <span>
            {route && route.provider !== "none"
              ? `${route.provider.toUpperCase()} · ${route.model}`
              : "No AI model active"}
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
                : hw.gpu.name.slice(0, 20)}
            </strong>
          </div>
        )}
      </div>
    </header>
  );
};
