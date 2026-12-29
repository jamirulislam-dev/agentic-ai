import { Wrench, X } from "lucide-react";
import type { ToolInfo } from "../api/types";

interface ToolsPanelProps {
  open: boolean;
  tools: ToolInfo[];
  loading: boolean;
  error: string | null;
  onClose: () => void;
}

export function ToolsPanel({ open, tools, loading, error, onClose }: ToolsPanelProps) {
  if (!open) return null;

  return (
    <div
      className="modal-overlay"
      role="dialog"
      aria-modal="true"
      aria-labelledby="tools-modal-title"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div className="modal-card">
        <div className="modal-header">
          <h2 id="tools-modal-title" style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <Wrench size={17} aria-hidden="true" />
            Available Tools ({tools.length})
          </h2>
          <button
            type="button"
            className="icon-btn"
            aria-label="Close tools dialog"
            onClick={onClose}
          >
            <X size={15} />
          </button>
        </div>

        {loading ? <p className="modal-description">Loading registered tools…</p> : null}
        {error ? (
          <div className="assistant-error-box" role="alert">
            {error}
          </div>
        ) : null}

        {!loading && !error && tools.length === 0 ? (
          <p className="modal-description">No tools are currently registered.</p>
        ) : null}

        {tools.length > 0 ? (
          <ul className="tools-list">
            {tools.map((tool) => (
              <li key={tool.name} className="tools-list-item">
                <div className="tools-list-name">{tool.name}</div>
                <p className="tools-list-desc">{tool.description || "No description provided."}</p>
              </li>
            ))}
          </ul>
        ) : null}
      </div>
    </div>
  );
}
