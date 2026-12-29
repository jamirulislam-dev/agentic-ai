import { beforeEach, describe, expect, it } from "vitest";
import { chatReducer } from "./chatReducer";
import { loadChatState, saveChatState, THREADS_STORAGE_KEY } from "./storage";
import type { ChatState } from "./types";

function emptyState(): ChatState {
  return { threads: [], activeThreadId: null, streamingThreadIds: [] };
}

describe("chatReducer", () => {
  it("streams tokens without duplicating final answer when tokens_streamed is true", () => {
    let state = chatReducer(emptyState(), {
      type: "CREATE_THREAD",
      threadId: "t-1",
      now: "2026-01-01T00:00:00Z",
    });
    state = chatReducer(state, {
      type: "START_TURN",
      threadId: "t-1",
      userMessageId: "u-1",
      assistantMessageId: "a-1",
      content: "Say hello",
      now: "2026-01-01T00:00:01Z",
    });
    state = chatReducer(state, {
      type: "APPLY_EVENT",
      threadId: "t-1",
      assistantMessageId: "a-1",
      event: {
        event_type: "model_token",
        request_id: "req-1",
        thread_id: "t-1",
        node: "agent",
        timestamp: "2026-01-01T00:00:02Z",
        payload: { token: "Hel" },
      },
    });
    state = chatReducer(state, {
      type: "APPLY_EVENT",
      threadId: "t-1",
      assistantMessageId: "a-1",
      event: {
        event_type: "model_token",
        request_id: "req-1",
        thread_id: "t-1",
        node: "agent",
        timestamp: "2026-01-01T00:00:02Z",
        payload: { token: "lo!" },
      },
    });
    state = chatReducer(state, {
      type: "APPLY_EVENT",
      threadId: "t-1",
      assistantMessageId: "a-1",
      event: {
        event_type: "agent_completed",
        request_id: "req-1",
        thread_id: "t-1",
        node: "finalize",
        timestamp: "2026-01-01T00:00:03Z",
        payload: {
          answer: "Hello!",
          status: "completed",
          llm_calls: 1,
          tool_calls: 0,
          tool_rounds: 0,
          duration_ms: 42,
          tokens_streamed: true,
        },
      },
    });

    const msg = state.threads[0]!.messages[1]!;
    expect(msg.content).toBe("Hello!");
    expect(msg.status).toBe("completed");
    expect(msg.metrics).toEqual({ llmCalls: 1, toolCalls: 0, toolRounds: 0, durationMs: 42 });
    expect(state.streamingThreadIds).toEqual([]);

    // CANCEL_TURN after terminal completion must not overwrite status.
    const afterCancel = chatReducer(state, {
      type: "CANCEL_TURN",
      threadId: "t-1",
      assistantMessageId: "a-1",
    });
    expect(afterCancel.threads[0]!.messages[1]!.status).toBe("completed");
  });

  it("populates answer from terminal event when no tokens were streamed", () => {
    let state = chatReducer(emptyState(), {
      type: "START_TURN",
      threadId: "t-1",
      userMessageId: "u-1",
      assistantMessageId: "a-1",
      content: "Trigger limit",
    });
    state = chatReducer(state, {
      type: "APPLY_EVENT",
      threadId: "t-1",
      assistantMessageId: "a-1",
      event: {
        event_type: "limit_reached",
        request_id: "req-2",
        thread_id: "t-1",
        node: "finalize",
        timestamp: "2026-01-01T00:00:03Z",
        payload: {
          answer: "Stopped due to limit.",
          status: "limit_reached",
          termination_reason: "max_tool_calls_reached",
          llm_calls: 3,
          tool_calls: 2,
          tool_rounds: 2,
          duration_ms: 150,
          tokens_streamed: false,
        },
      },
    });

    const msg = state.threads[0]!.messages[1]!;
    expect(msg.content).toBe("Stopped due to limit.");
    expect(msg.status).toBe("limit_reached");
    expect(msg.terminationReason).toBe("max_tool_calls_reached");
  });

  it("tracks tool call lifecycle metadata by tool_call_id", () => {
    let state = chatReducer(emptyState(), {
      type: "START_TURN",
      threadId: "t-1",
      userMessageId: "u-1",
      assistantMessageId: "a-1",
      content: "Multiply 2 * 3",
    });
    state = chatReducer(state, {
      type: "APPLY_EVENT",
      threadId: "t-1",
      assistantMessageId: "a-1",
      event: {
        event_type: "tool_started",
        request_id: "req-3",
        thread_id: "t-1",
        node: "tools",
        timestamp: "2026-01-01T00:00:01Z",
        payload: { tool: "multiply", tool_call_id: "call-1" },
      },
    });
    expect(state.threads[0]!.messages[1]!.toolCalls).toEqual([
      { id: "call-1", name: "multiply", status: "running" },
    ]);

    state = chatReducer(state, {
      type: "APPLY_EVENT",
      threadId: "t-1",
      assistantMessageId: "a-1",
      event: {
        event_type: "tool_completed",
        request_id: "req-3",
        thread_id: "t-1",
        node: "tools",
        timestamp: "2026-01-01T00:00:02Z",
        payload: {
          tool: "multiply",
          tool_call_id: "call-1",
          duration_ms: 4.2,
          truncated: false,
          status: "success",
        },
      },
    });
    expect(state.threads[0]!.messages[1]!.toolCalls[0]).toMatchObject({
      id: "call-1",
      name: "multiply",
      status: "completed",
      durationMs: 4.2,
      truncated: false,
    });
  });
});

describe("storage", () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  it("recovers safely from corrupted localStorage JSON", () => {
    window.localStorage.setItem(THREADS_STORAGE_KEY, "{not-valid-json");
    expect(loadChatState()).toEqual(emptyState());
  });

  it("marks previously streaming messages as cancelled on reload", () => {
    const state: ChatState = {
      activeThreadId: "t-1",
      streamingThreadIds: ["t-1"],
      threads: [
        {
          id: "t-1",
          title: "Interrupted",
          createdAt: "2026-01-01T00:00:00Z",
          updatedAt: "2026-01-01T00:00:00Z",
          messages: [
            {
              id: "a-1",
              role: "assistant",
              content: "Partial",
              createdAt: "2026-01-01T00:00:00Z",
              status: "streaming",
              toolCalls: [{ id: "c1", name: "add", status: "running" }],
            },
          ],
        },
      ],
    };
    saveChatState(state);
    const loaded = loadChatState();
    expect(loaded.streamingThreadIds).toEqual([]);
    expect(loaded.threads[0]!.messages[0]!.status).toBe("cancelled");
    expect(loaded.threads[0]!.messages[0]!.toolCalls[0]!.status).toBe("failed");
  });
});
