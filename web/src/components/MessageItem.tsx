import { Bot } from "lucide-react";
import type { ChatMessage } from "../state/types";
import { MarkdownContent } from "./MarkdownContent";
import { ToolTraceList } from "./ToolTraceList";
import { TurnMetrics } from "./TurnMetrics";

interface MessageItemProps {
  message: ChatMessage;
}

export function MessageItem({ message }: MessageItemProps) {
  if (message.role === "user") {
    return (
      <div className="message-row user">
        <div className="message-user-bubble">{message.content}</div>
      </div>
    );
  }

  const isWaitingForFirstToken =
    message.status === "streaming" && !message.content && message.toolCalls.length === 0;

  return (
    <div className="message-row assistant">
      <div className="avatar" aria-hidden="true">
        <Bot size={16} />
      </div>
      <div className="message-assistant-body">
        <ToolTraceList toolCalls={message.toolCalls} />

        {isWaitingForFirstToken ? (
          <div className="streaming-indicator" aria-live="polite">
            <span className="pulse-dot" aria-hidden="true" />
            <span>Thinking…</span>
          </div>
        ) : null}

        {message.content ? <MarkdownContent content={message.content} /> : null}

        {message.errorMessage && message.errorMessage !== message.content ? (
          <div className="assistant-error-box" role="alert">
            {message.errorMessage}
          </div>
        ) : null}

        {message.status === "cancelled" && !message.content ? (
          <p style={{ margin: 0, color: "var(--text-muted)", fontSize: 13 }}>
            Generation stopped before any text was received.
          </p>
        ) : null}

        <TurnMetrics message={message} />
      </div>
    </div>
  );
}
