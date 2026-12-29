import { describe, expect, it } from "vitest";
import { consumeSseStream, parseAgentEventFrame, parseSseBlock } from "./sse";
import type { AgentEvent } from "./types";

function makeChunkedStream(chunks: string[]): ReadableStream<Uint8Array> {
  const encoder = new TextEncoder();
  let index = 0;
  return new ReadableStream<Uint8Array>({
    pull(controller) {
      if (index >= chunks.length) {
        controller.close();
        return;
      }
      controller.enqueue(encoder.encode(chunks[index]));
      index += 1;
    },
  });
}

describe("SSE parser", () => {
  it("parses id, event, comments, and multi-line data", () => {
    const block = [
      ": keep-alive",
      "id: 42",
      "event: model_token",
      'data: {"event_type":"model_token",',
      'data: "request_id":"req-1","thread_id":"t-1","node":"agent","timestamp":"2026-01-01T00:00:00Z","payload":{"token":"Hi"}}',
    ].join("\n");

    const frame = parseSseBlock(block);
    expect(frame).not.toBeNull();
    expect(frame?.id).toBe("42");
    expect(frame?.event).toBe("model_token");

    const event = parseAgentEventFrame(frame!);
    expect(event?.event_type).toBe("model_token");
    if (event?.event_type === "model_token") {
      expect(event.payload.token).toBe("Hi");
    }
  });

  it("ignores malformed JSON and unknown event types", () => {
    expect(parseAgentEventFrame({ data: "{bad json" })).toBeNull();
    expect(
      parseAgentEventFrame({
        data: JSON.stringify({
          event_type: "unknown_future_event",
          request_id: "r1",
          thread_id: "t1",
          payload: {},
        }),
      }),
    ).toBeNull();
  });

  it("handles split TCP chunks and CRLF delimiters across multiple events", async () => {
    const received: AgentEvent[] = [];
    const e1 = JSON.stringify({
      event_type: "agent_started",
      request_id: "req-1",
      thread_id: "t-1",
      node: null,
      timestamp: "2026-01-01T00:00:00Z",
      payload: { thread_id: "t-1" },
    });
    const e2 = JSON.stringify({
      event_type: "model_token",
      request_id: "req-1",
      thread_id: "t-1",
      node: "agent",
      timestamp: "2026-01-01T00:00:01Z",
      payload: { token: "Hello" },
    });
    const e3 = JSON.stringify({
      event_type: "agent_completed",
      request_id: "req-1",
      thread_id: "t-1",
      node: "finalize",
      timestamp: "2026-01-01T00:00:02Z",
      payload: {
        answer: "Hello",
        status: "completed",
        llm_calls: 1,
        tool_calls: 0,
        tool_rounds: 0,
        duration_ms: 12.5,
        tokens_streamed: true,
      },
    });

    const stream = makeChunkedStream([
      `id: 1\r\nevent: agent_started\r\ndata: ${e1.slice(0, 20)}`,
      `${e1.slice(20)}\r\n\r\nid: 2\nevent: model_token\ndata: ${e2}\n\n`,
      `id: 3\nevent: agent_completed\ndata: ${e3}\n\n`,
    ]);

    await consumeSseStream(stream, (evt) => received.push(evt));
    expect(received.map((e) => e.event_type)).toEqual([
      "agent_started",
      "model_token",
      "agent_completed",
    ]);
  });

  it("aborts cleanly when AbortSignal is already aborted", async () => {
    const controller = new AbortController();
    controller.abort();
    const stream = makeChunkedStream(["event: model_token\ndata: {}\n\n"]);
    await expect(
      consumeSseStream(stream, () => undefined, controller.signal),
    ).rejects.toThrow();
  });
});
