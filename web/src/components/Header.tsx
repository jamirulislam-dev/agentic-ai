import {
  Database,
  KeyRound,
  Menu,
  Moon,
  RefreshCw,
  Sun,
  Wrench,
} from "lucide-react";
import type { HealthReadyResponse } from "../api/types";
import type { Theme } from "../hooks/useTheme";

export type HealthState = "checking" | "ready" | "unavailable";

interface HeaderProps {
  healthState: HealthState;
  health: HealthReadyResponse | null;
  theme: Theme;
  hasApiKey: boolean;
  onToggleSidebar: () => void;
  onOpenTools: () => void;
  onOpenApiKey: () => void;
  onToggleTheme: () => void;
}

export function Header({
  healthState,
  health,
  theme,
  hasApiKey,
  onToggleSidebar,
  onOpenTools,
  onOpenApiKey,
  onToggleTheme,
}: HeaderProps) {
  const statusClass =
    healthState === "ready"
      ? "pill-ready"
      : healthState === "unavailable"
        ? "pill-error"
        : "pill-warn";

  const statusLabel =
    healthState === "ready"
      ? "Ready"
      : healthState === "unavailable"
        ? "Offline"
        : "Checking";

  return (
    <header className="app-header">
      <div className="header-left">
        <button
          type="button"
          className="icon-btn menu-btn"
          aria-label="Toggle conversations sidebar"
          onClick={onToggleSidebar}
        >
          <Menu size={16} />
        </button>

        <div className="brand">
          <span className="brand-mark" aria-hidden="true">
            <RefreshCw size={14} />
          </span>
          <span>Agentic Loop</span>
        </div>

        <div className="status-pills">
          <span className={`pill ${statusClass}`} title="Server readiness status">
            <span className="status-dot" aria-hidden="true" />
            {statusLabel}
          </span>

          {health ? (
            <>
              <span className="pill pill-model" title={`Model: ${health.model}`}>
                {health.model}
              </span>
              <span
                className="pill pill-memory"
                title={
                  health.memory_enabled
                    ? `Memory backend: ${health.memory_backend} (resets on restart)`
                    : "Conversation memory disabled"
                }
              >
                <Database size={11} aria-hidden="true" />
                {health.memory_enabled ? health.memory_backend : "memory off"}
              </span>
            </>
          ) : null}
        </div>
      </div>

      <div className="header-right">
        <button
          type="button"
          className="icon-btn"
          onClick={onOpenTools}
          title="View registered tools"
        >
          <Wrench size={14} aria-hidden="true" />
          <span>{health ? `${health.tool_count} tools` : "Tools"}</span>
        </button>

        <button
          type="button"
          className={`icon-btn ${hasApiKey ? "active" : ""}`}
          onClick={onOpenApiKey}
          aria-label="Configure API key"
          title={hasApiKey ? "API key set in sessionStorage" : "Set X-API-Key"}
        >
          <KeyRound size={14} aria-hidden="true" />
        </button>

        <button
          type="button"
          className="icon-btn"
          onClick={onToggleTheme}
          aria-label={`Switch to ${theme === "light" ? "dark" : "light"} theme`}
          title={`Switch to ${theme === "light" ? "dark" : "light"} theme`}
        >
          {theme === "light" ? <Moon size={14} /> : <Sun size={14} />}
        </button>
      </div>
    </header>
  );
}
