import { useEffect, useRef } from "react";
import type { ChatMessage } from "../state/types";
import { MessageItem } from "./MessageItem";

const SAMPLE_PROMPTS = [
  "Explain what an agentic loop is in two sentences.",
  "What is 145 * 24?",
  "Look up laptop and keyboard prices, add them together, and multiply by 2.",
  "Divide 10 by 0 to show how tool errors are handled.",
];

interface MessageListProps {
  messages: ChatMessage[];
  onSelectPrompt: (prompt: string) => void;
}

export function MessageList({ messages, onSelectPrompt }: MessageListProps) {
  const scrollRef = useRef<HTMLDivElement | null>(null);
  const pinnedToBottomRef = useRef(true);

  const handleScroll = () => {
    const el = scrollRef.current;
    if (!el) return;
    const distance = el.scrollHeight - el.scrollTop - el.clientHeight;
    pinnedToBottomRef.current = distance < 100;
  };

  useEffect(() => {
    const el = scrollRef.current;
    if (!el || !pinnedToBottomRef.current) return;
    el.scrollTop = el.scrollHeight;
  }, [messages]);

  if (messages.length === 0) {
    return (
      <div className="messages-scroll">
        <div className="empty-state">
          <h1>Agentic Loop</h1>
          <p>
            Explicit LangGraph execution with live SSE streaming, budgeted tools, and per-thread
            memory. Try a prompt below to get started.
          </p>
          <div className="sample-prompts">
            {SAMPLE_PROMPTS.map((prompt) => (
              <button
                key={prompt}
                type="button"
                className="sample-prompt-btn"
                onClick={() => onSelectPrompt(prompt)}
              >
                {prompt}
              </button>
            ))}
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="messages-scroll" ref={scrollRef} onScroll={handleScroll}>
      <div className="messages-inner">
        {messages.map((msg) => (
          <MessageItem key={msg.id} message={msg} />
        ))}
      </div>
    </div>
  );
}
