import { MessageSquare, Plus, Trash2, X } from "lucide-react";
import type { ChatThread } from "../state/types";

interface SidebarProps {
  open: boolean;
  threads: ChatThread[];
  activeThreadId: string | null;
  streamingThreadIds: string[];
  onClose: () => void;
  onNewChat: () => void;
  onSelectThread: (threadId: string) => void;
  onDeleteThread: (threadId: string) => void;
  onClearAll: () => void;
}

function formatRelativeTime(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  const diffSec = Math.round((Date.now() - date.getTime()) / 1000);
  if (diffSec < 60) return "just now";
  const diffMin = Math.round(diffSec / 60);
  if (diffMin < 60) return `${diffMin}m ago`;
  const diffHr = Math.round(diffMin / 60);
  if (diffHr < 24) return `${diffHr}h ago`;
  return date.toLocaleDateString();
}

export function Sidebar({
  open,
  threads,
  activeThreadId,
  streamingThreadIds,
  onClose,
  onNewChat,
  onSelectThread,
  onDeleteThread,
  onClearAll,
}: SidebarProps) {
  return (
    <>
      <div
        className={`sidebar-backdrop ${open ? "open" : ""}`}
        aria-hidden="true"
        onClick={onClose}
      />
      <aside className={`sidebar ${open ? "open" : ""}`} aria-label="Conversations">
        <div className="sidebar-top">
          <button type="button" className="new-chat-btn" onClick={onNewChat}>
            <Plus size={16} aria-hidden="true" />
            <span>New chat</span>
          </button>
          <button
            type="button"
            className="icon-btn sidebar-close-btn"
            aria-label="Close sidebar"
            onClick={onClose}
          >
            <X size={15} />
          </button>
        </div>

        <nav className="thread-list" aria-label="Conversation history">
          {threads.length === 0 ? (
            <div className="thread-empty">
              No conversations yet. Start a chat to begin.
            </div>
          ) : (
            threads.map((thread) => {
              const isActive = thread.id === activeThreadId;
              const isStreaming = streamingThreadIds.includes(thread.id);
              return (
                <div
                  key={thread.id}
                  className={`thread-item ${isActive ? "active" : ""}`}
                >
                  <button
                    type="button"
                    className="thread-select"
                    aria-current={isActive ? "page" : undefined}
                    onClick={() => onSelectThread(thread.id)}
                  >
                    <MessageSquare size={14} aria-hidden="true" style={{ flexShrink: 0 }} />
                    <span className="thread-select-text">
                      <span className="thread-title">{thread.title}</span>
                      <span className="thread-meta">
                        {isStreaming ? "Streaming…" : formatRelativeTime(thread.updatedAt)}
                      </span>
                    </span>
                  </button>
                  <button
                    type="button"
                    className="thread-delete"
                    aria-label={`Delete conversation ${thread.title}`}
                    onClick={() => onDeleteThread(thread.id)}
                  >
                    <Trash2 size={13} />
                  </button>
                </div>
              );
            })
          )}
        </nav>

        <div className="sidebar-footer">
          <p className="persistence-note">
            History is stored locally in your browser. Backend memory is in-process and resets on
            server restart.
          </p>
          {threads.length > 0 ? (
            <button type="button" className="clear-all-btn" onClick={onClearAll}>
              <Trash2 size={13} aria-hidden="true" />
              Clear local history
            </button>
          ) : null}
        </div>
      </aside>
    </>
  );
}
