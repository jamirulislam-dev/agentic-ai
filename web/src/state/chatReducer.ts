import type { AgentEvent } from "../api/types";
import type { ChatMessage, ChatState, ChatThread, ToolCallTrace } from "./types";

export type ChatAction =
  | { type: "CREATE_THREAD"; threadId: string; now?: string }
  | { type: "SELECT_THREAD"; threadId: string }
  | { type: "DELETE_THREAD"; threadId: string }
  | { type: "CLEAR_ALL" }
  | {
      type: "START_TURN";
      threadId: string;
      userMessageId: string;
      assistantMessageId: string;
      content: string;
      now?: string;
    }
  | {
      type: "APPLY_EVENT";
      threadId: string;
      assistantMessageId: string;
      event: AgentEvent;
      now?: string;
    }
  | {
      type: "CANCEL_TURN";
      threadId: string;
      assistantMessageId: string;
      now?: string;
    }
  | {
      type: "FAIL_TURN";
      threadId: string;
      assistantMessageId: string;
      errorMessage: string;
      requestId?: string | null;
      now?: string;
    };

export function deriveThreadTitle(message: string): string {
  const cleaned = message.replace(/\s+/g, " ").trim();
  if (!cleaned) return "New chat";
  return cleaned.length > 48 ? `${cleaned.slice(0, 47).trimEnd()}…` : cleaned;
}

function sortByUpdatedDesc(threads: ChatThread[]): ChatThread[] {
  return [...threads].sort((a, b) => b.updatedAt.localeCompare(a.updatedAt));
}

function updateAssistantMessage(
  state: ChatState,
  threadId: string,
  assistantMessageId: string,
  updater: (msg: ChatMessage) => ChatMessage,
  now?: string,
): ChatState {
  const updatedAt = now ?? new Date().toISOString();
  const threads = state.threads.map((thread) => {
    if (thread.id !== threadId) return thread;
    return {
      ...thread,
      updatedAt,
      messages: thread.messages.map((msg) =>
        msg.id === assistantMessageId ? updater(msg) : msg,
      ),
    };
  });
  return {
    ...state,
    threads: sortByUpdatedDesc(threads),
  };
}

function removeStreaming(streamingIds: string[], threadId: string): string[] {
  return streamingIds.filter((id) => id !== threadId);
}

function upsertToolCall(
  list: ToolCallTrace[],
  next: Partial<ToolCallTrace> & { id: string },
): ToolCallTrace[] {
  const idx = list.findIndex((item) => item.id === next.id);
  if (idx === -1) {
    return [
      ...list,
      {
        id: next.id,
        name: next.name ?? "unknown_tool",
        status: next.status ?? "running",
        durationMs: next.durationMs,
        truncated: next.truncated,
        error: next.error,
      },
    ];
  }
  const existing = list[idx]!;
  const updated: ToolCallTrace = {
    ...existing,
    ...next,
    name: next.name ?? existing.name,
  };
  const copy = [...list];
  copy[idx] = updated;
  return copy;
}

export function chatReducer(state: ChatState, action: ChatAction): ChatState {
  switch (action.type) {
    case "CREATE_THREAD": {
      const now = action.now ?? new Date().toISOString();
      const existing = state.threads.find((t) => t.id === action.threadId);
      if (existing) {
        return { ...state, activeThreadId: existing.id };
      }
      const thread: ChatThread = {
        id: action.threadId,
        title: "New chat",
        createdAt: now,
        updatedAt: now,
        messages: [],
      };
      return {
        ...state,
        threads: sortByUpdatedDesc([thread, ...state.threads]),
        activeThreadId: thread.id,
      };
    }

    case "SELECT_THREAD": {
      if (!state.threads.some((t) => t.id === action.threadId)) {
        return state;
      }
      return { ...state, activeThreadId: action.threadId };
    }

    case "DELETE_THREAD": {
      const remaining = state.threads.filter((t) => t.id !== action.threadId);
      const nextActive =
        state.activeThreadId === action.threadId
          ? (remaining[0]?.id ?? null)
          : state.activeThreadId;
      return {
        threads: remaining,
        activeThreadId: nextActive,
        streamingThreadIds: removeStreaming(state.streamingThreadIds, action.threadId),
      };
    }

    case "CLEAR_ALL":
      return {
        threads: [],
        activeThreadId: null,
        streamingThreadIds: [],
      };

    case "START_TURN": {
      const now = action.now ?? new Date().toISOString();
      const userMsg: ChatMessage = {
        id: action.userMessageId,
        role: "user",
        content: action.content,
        createdAt: now,
        status: "completed",
        toolCalls: [],
      };
      const assistantMsg: ChatMessage = {
        id: action.assistantMessageId,
        role: "assistant",
        content: "",
        createdAt: now,
        status: "streaming",
        toolCalls: [],
        tokensStreamed: false,
      };

      const exists = state.threads.some((t) => t.id === action.threadId);
      const nextThreads = exists
        ? state.threads.map((thread) => {
            if (thread.id !== action.threadId) return thread;
            const isFirstMessage = thread.messages.length === 0;
            return {
              ...thread,
              title: isFirstMessage ? deriveThreadTitle(action.content) : thread.title,
              updatedAt: now,
              messages: [...thread.messages, userMsg, assistantMsg],
            };
          })
        : [
            {
              id: action.threadId,
              title: deriveThreadTitle(action.content),
              createdAt: now,
              updatedAt: now,
              messages: [userMsg, assistantMsg],
            },
            ...state.threads,
          ];

      const streamingThreadIds = state.streamingThreadIds.includes(action.threadId)
        ? state.streamingThreadIds
        : [...state.streamingThreadIds, action.threadId];

      return {
        threads: sortByUpdatedDesc(nextThreads),
        activeThreadId: action.threadId,
        streamingThreadIds,
      };
    }

    case "APPLY_EVENT": {
      const { event, threadId, assistantMessageId, now } = action;
      switch (event.event_type) {
        case "agent_started":
          return updateAssistantMessage(
            state,
            threadId,
            assistantMessageId,
            (msg) => ({ ...msg, requestId: event.request_id }),
            now,
          );

        case "model_token": {
          const token = event.payload.token;
          if (!token) return state;
          return updateAssistantMessage(
            state,
            threadId,
            assistantMessageId,
            (msg) => ({
              ...msg,
              content: msg.content + token,
              tokensStreamed: true,
              requestId: event.request_id,
            }),
            now,
          );
        }

        case "tool_started": {
          const callId = event.payload.tool_call_id ?? `call-${Date.now()}`;
          return updateAssistantMessage(
            state,
            threadId,
            assistantMessageId,
            (msg) => ({
              ...msg,
              toolCalls: upsertToolCall(msg.toolCalls, {
                id: callId,
                name: event.payload.tool ?? "unknown_tool",
                status: "running",
              }),
            }),
            now,
          );
        }

        case "tool_completed": {
          const callId = event.payload.tool_call_id ?? `call-${Date.now()}`;
          return updateAssistantMessage(
            state,
            threadId,
            assistantMessageId,
            (msg) => ({
              ...msg,
              toolCalls: upsertToolCall(msg.toolCalls, {
                id: callId,
                name: event.payload.tool,
                status: "completed",
                durationMs: event.payload.duration_ms,
                truncated: event.payload.truncated,
              }),
            }),
            now,
          );
        }

        case "tool_failed": {
          const callId = event.payload.tool_call_id ?? `call-${Date.now()}`;
          return updateAssistantMessage(
            state,
            threadId,
            assistantMessageId,
            (msg) => ({
              ...msg,
              toolCalls: upsertToolCall(msg.toolCalls, {
                id: callId,
                name: event.payload.tool,
                status: "failed",
                durationMs: event.payload.duration_ms,
                truncated: event.payload.truncated,
                error: event.payload.error ?? "tool_failed",
              }),
            }),
            now,
          );
        }

        case "agent_completed":
        case "limit_reached":
        case "agent_failed": {
          const payload = event.payload;
          const terminalStatus =
            event.event_type === "agent_completed"
              ? "completed"
              : event.event_type === "limit_reached"
                ? "limit_reached"
                : "failed";

          const metrics =
            typeof payload.llm_calls === "number" &&
            typeof payload.tool_calls === "number" &&
            typeof payload.tool_rounds === "number" &&
            typeof payload.duration_ms === "number"
              ? {
                  llmCalls: payload.llm_calls,
                  toolCalls: payload.tool_calls,
                  toolRounds: payload.tool_rounds,
                  durationMs: payload.duration_ms,
                }
              : undefined;

          const updated = updateAssistantMessage(
            state,
            threadId,
            assistantMessageId,
            (msg) => {
              const tokensWereStreamed = Boolean(msg.tokensStreamed || payload.tokens_streamed);
              let nextContent = msg.content;
              if (!tokensWereStreamed) {
                const fallbackAnswer = payload.answer ?? payload.error ?? "";
                if (fallbackAnswer) {
                  nextContent = fallbackAnswer;
                }
              } else if (!nextContent && payload.answer) {
                nextContent = payload.answer;
              }
              return {
                ...msg,
                content: nextContent,
                status: terminalStatus,
                terminationReason: payload.termination_reason ?? null,
                errorMessage:
                  terminalStatus === "failed" ? (payload.error ?? null) : null,
                requestId: event.request_id,
                metrics: metrics ?? msg.metrics,
                tokensStreamed: tokensWereStreamed,
                toolCalls: msg.toolCalls.map((tc) =>
                  tc.status === "running"
                    ? { ...tc, status: terminalStatus === "completed" ? "completed" : "failed" }
                    : tc,
                ),
              };
            },
            now,
          );

          return {
            ...updated,
            streamingThreadIds: removeStreaming(updated.streamingThreadIds, threadId),
          };
        }
      }
    }

        case "CANCEL_TURN": {
          // Guard: never overwrite an already terminal message.
          const targetThread = state.threads.find((t) => t.id === action.threadId);
          const targetMsg = targetThread?.messages.find((m) => m.id === action.assistantMessageId);
          if (targetMsg && targetMsg.status !== "streaming") {
            return {
              ...state,
              streamingThreadIds: removeStreaming(state.streamingThreadIds, action.threadId),
            };
          }
          const updated = updateAssistantMessage(
        state,
        action.threadId,
        action.assistantMessageId,
        (msg) => ({
          ...msg,
          status: "cancelled",
          terminationReason: "cancelled_by_user",
          toolCalls: msg.toolCalls.map((tc) =>
            tc.status === "running"
              ? { ...tc, status: "failed", error: "cancelled" }
              : tc,
          ),
        }),
        action.now,
      );
      return {
        ...updated,
        streamingThreadIds: removeStreaming(updated.streamingThreadIds, action.threadId),
      };
    }

    case "FAIL_TURN": {
      const updated = updateAssistantMessage(
        state,
        action.threadId,
        action.assistantMessageId,
        (msg) => ({
          ...msg,
          status: "failed",
          errorMessage: action.errorMessage,
          requestId: action.requestId ?? msg.requestId ?? null,
          toolCalls: msg.toolCalls.map((tc) =>
            tc.status === "running" ? { ...tc, status: "failed" } : tc,
          ),
        }),
        action.now,
      );
      return {
        ...updated,
        streamingThreadIds: removeStreaming(updated.streamingThreadIds, action.threadId),
      };
    }
  }
}
