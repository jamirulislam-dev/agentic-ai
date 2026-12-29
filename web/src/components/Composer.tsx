import { useEffect, useRef, type FormEvent, type KeyboardEvent } from "react";
import { ArrowUp, Square } from "lucide-react";

const MAX_MESSAGE_LENGTH = 100_000;

interface ComposerProps {
  value: string;
  streaming: boolean;
  disabled?: boolean;
  onChange: (value: string) => void;
  onSend: () => void;
  onStop: () => void;
}

export function Composer({
  value,
  streaming,
  disabled = false,
  onChange,
  onSend,
  onStop,
}: ComposerProps) {
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);

  useEffect(() => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 180)}px`;
  }, [value]);

  const trimmed = value.trim();
  const tooLong = value.length > MAX_MESSAGE_LENGTH;
  const canSend = !disabled && !streaming && trimmed.length > 0 && !tooLong;

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    if (streaming) {
      onStop();
      return;
    }
    if (canSend) {
      onSend();
    }
  };

  const handleKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      if (canSend) {
        onSend();
      }
    }
  };

  return (
    <div className="composer-dock">
      <form className="composer-form" onSubmit={handleSubmit}>
        <div className="composer-box">
          <textarea
            ref={textareaRef}
            className="composer-textarea"
            rows={1}
            placeholder="Ask anything…"
            aria-label="Message input"
            value={value}
            disabled={disabled}
            onChange={(e) => onChange(e.target.value)}
            onKeyDown={handleKeyDown}
          />
          {streaming ? (
            <button
              type="button"
              className="composer-submit-btn composer-stop-btn"
              onClick={onStop}
            >
              <Square size={14} aria-hidden="true" />
              <span>Stop</span>
            </button>
          ) : (
            <button type="submit" className="composer-submit-btn" disabled={!canSend}>
              <ArrowUp size={16} aria-hidden="true" />
              <span>Send</span>
            </button>
          )}
        </div>
        <div className="composer-hint">
          <span>Enter to send · Shift+Enter for newline</span>
          {tooLong ? (
            <span style={{ color: "var(--danger)" }}>
              Exceeds {MAX_MESSAGE_LENGTH.toLocaleString()} character limit
            </span>
          ) : (
            <span>{value.length > 1000 ? `${value.length.toLocaleString()} chars` : ""}</span>
          )}
        </div>
      </form>
    </div>
  );
}
