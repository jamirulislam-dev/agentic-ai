import type { ChatMessage, ChatState, ChatThread, ToolCallTrace } from "./types";

export const THREADS_STORAGE_KEY = "agentic-loop.threads.v1";

interface PersistedThreadsV1 {
  version: 1;
  activeThreadId: string | null;
  threads: ChatThread[];
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

function sanitizeMessage(raw: unknown): ChatMessage | null {
  if (!isRecord(raw)) return null;
  if (typeof raw.id !== "string" || typeof raw.content !== "string") return null;
  if (raw.role !== "user" && raw.role !== "assistant") return null;

  const rawStatus = raw.status;
  let status: ChatMessage["status"] =
    rawStatus === "completed" ||
    rawStatus === "limit_reached" ||
    rawStatus === "failed" ||
    rawStatus === "cancelled" ||
    rawStatus === "streaming"
      ? rawStatus
      : "completed";

  // Interrupted streams cannot resume across page reloads.
  if (status === "streaming") {
    status = "cancelled";
  }

  const toolCalls: ToolCallTrace[] = Array.isArray(raw.toolCalls)
    ? raw.toolCalls
        .filter((tc): tc is Record<string, unknown> => isRecord(tc))
        .map((tc): ToolCallTrace => {
          const tcStatus: ToolCallTrace["status"] =
            tc.status === "completed" || tc.status === "failed" ? tc.status : "failed";
          return {
            id: typeof tc.id === "string" ? tc.id : "unknown",
            name: typeof tc.name === "string" ? tc.name : "unknown_tool",
            status: tcStatus,
            durationMs: typeof tc.durationMs === "number" ? tc.durationMs : undefined,
            truncated: typeof tc.truncated === "boolean" ? tc.truncated : undefined,
            error: typeof tc.error === "string" ? tc.error : undefined,
          };
        })
    : [];

  const metricsRaw = isRecord(raw.metrics) ? raw.metrics : null;
  const metrics =
    metricsRaw &&
    typeof metricsRaw.llmCalls === "number" &&
    typeof metricsRaw.toolCalls === "number" &&
    typeof metricsRaw.toolRounds === "number" &&
    typeof metricsRaw.durationMs === "number"
      ? {
          llmCalls: metricsRaw.llmCalls,
          toolCalls: metricsRaw.toolCalls,
          toolRounds: metricsRaw.toolRounds,
          durationMs: metricsRaw.durationMs,
        }
      : undefined;

  return {
    id: raw.id,
    role: raw.role,
    content: raw.content,
    createdAt: typeof raw.createdAt === "string" ? raw.createdAt : new Date().toISOString(),
    status,
    terminationReason:
      typeof raw.terminationReason === "string" ? raw.terminationReason : null,
    errorMessage: typeof raw.errorMessage === "string" ? raw.errorMessage : null,
    requestId: typeof raw.requestId === "string" ? raw.requestId : null,
    metrics,
    toolCalls,
    tokensStreamed: typeof raw.tokensStreamed === "boolean" ? raw.tokensStreamed : undefined,
  };
}

function sanitizeThread(raw: unknown): ChatThread | null {
  if (!isRecord(raw)) return null;
  if (typeof raw.id !== "string" || !raw.id.trim()) return null;
  const messages = Array.isArray(raw.messages)
    ? raw.messages.map(sanitizeMessage).filter((m): m is ChatMessage => m !== null)
    : [];
  const now = new Date().toISOString();
  return {
    id: raw.id,
    title: typeof raw.title === "string" && raw.title.trim() ? raw.title : "New chat",
    createdAt: typeof raw.createdAt === "string" ? raw.createdAt : now,
    updatedAt: typeof raw.updatedAt === "string" ? raw.updatedAt : now,
    messages,
  };
}

export function loadChatState(): ChatState {
  try {
    const raw = window.localStorage.getItem(THREADS_STORAGE_KEY);
    if (!raw) {
      return { threads: [], activeThreadId: null, streamingThreadIds: [] };
    }
    const parsed: unknown = JSON.parse(raw);
    if (!isRecord(parsed) || parsed.version !== 1 || !Array.isArray(parsed.threads)) {
      return { threads: [], activeThreadId: null, streamingThreadIds: [] };
    }
    const threads = parsed.threads
      .map(sanitizeThread)
      .filter((t): t is ChatThread => t !== null)
      .sort((a, b) => b.updatedAt.localeCompare(a.updatedAt));

    const activeId =
      typeof parsed.activeThreadId === "string" &&
      threads.some((t) => t.id === parsed.activeThreadId)
        ? parsed.activeThreadId
        : (threads[0]?.id ?? null);

    return {
      threads,
      activeThreadId: activeId,
      streamingThreadIds: [],
    };
  } catch {
    return { threads: [], activeThreadId: null, streamingThreadIds: [] };
  }
}

export function saveChatState(state: ChatState): void {
  const payload: PersistedThreadsV1 = {
    version: 1,
    activeThreadId: state.activeThreadId,
    threads: state.threads,
  };
  try {
    window.localStorage.setItem(THREADS_STORAGE_KEY, JSON.stringify(payload));
  } catch {
    // Ignore storage quota or private-browsing failures.
  }
}

export function clearStoredChatState(): void {
  try {
    window.localStorage.removeItem(THREADS_STORAGE_KEY);
  } catch {
    // Ignore storage errors.
  }
}
