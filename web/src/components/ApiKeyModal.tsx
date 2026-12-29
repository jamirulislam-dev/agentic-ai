import { useState, type FormEvent } from "react";
import { KeyRound, X } from "lucide-react";

interface ApiKeyModalProps {
  open: boolean;
  initialKey: string | null;
  authError?: string | null;
  onSave: (key: string) => void;
  onClear: () => void;
  onClose: () => void;
}

export function ApiKeyModal({
  open,
  initialKey,
  authError,
  onSave,
  onClear,
  onClose,
}: ApiKeyModalProps) {
  const [value, setValue] = useState(initialKey ?? "");

  if (!open) return null;

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    onSave(value);
  };

  return (
    <div
      className="modal-overlay"
      role="dialog"
      aria-modal="true"
      aria-labelledby="api-key-modal-title"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div className="modal-card">
        <div className="modal-header">
          <h2 id="api-key-modal-title" style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <KeyRound size={17} aria-hidden="true" />
            Server API Key
          </h2>
          <button
            type="button"
            className="icon-btn"
            aria-label="Close API key dialog"
            onClick={onClose}
          >
            <X size={15} />
          </button>
        </div>

        <p className="modal-description">
          Enter the server&apos;s <code>X-API-Key</code> when{" "}
          <code>API_AUTH_ENABLED=true</code>. The key is stored only in{" "}
          <strong>sessionStorage</strong> for this browser tab and cleared when the tab closes.
        </p>

        {authError ? (
          <div className="assistant-error-box" role="alert">
            {authError}
          </div>
        ) : null}

        <form onSubmit={handleSubmit} style={{ display: "flex", flexDirection: "column", gap: 10 }}>
          <input
            className="modal-input"
            type="password"
            autoComplete="off"
            spellCheck={false}
            placeholder="Paste API key"
            value={value}
            onChange={(e) => setValue(e.target.value)}
            aria-label="API Key"
            autoFocus
          />

          <div className="modal-actions">
            {initialKey ? (
              <button
                type="button"
                className="btn-secondary"
                onClick={() => {
                  setValue("");
                  onClear();
                }}
              >
                Clear Key
              </button>
            ) : null}
            <button type="button" className="btn-secondary" onClick={onClose}>
              Cancel
            </button>
            <button type="submit" className="btn-primary">
              Save Key
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
