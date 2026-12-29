import { type AgentEvent, KNOWN_AGENT_EVENTS } from "./types";

export interface RawSseFrame {
  id?: string;
  event?: string;
  data: string;
}

/**
 * Parse a single SSE wire block (without the trailing blank line separator).
 * Supports `id:`, `event:`, multi-line `data:`, and ignores comments (`:`).
 */
export function parseSseBlock(block: string): RawSseFrame | null {
  let id: string | undefined;
  let event: string | undefined;
  const dataLines: string[] = [];

  for (const rawLine of block.split("\n")) {
    if (!rawLine || rawLine.startsWith(":")) {
      continue;
    }
    const colonIdx = rawLine.indexOf(":");
    const field = colonIdx === -1 ? rawLine : rawLine.slice(0, colonIdx);
    let value = colonIdx === -1 ? "" : rawLine.slice(colonIdx + 1);
    if (value.startsWith(" ")) {
      value = value.slice(1);
    }

    if (field === "id") {
      id = value;
    } else if (field === "event") {
      event = value;
    } else if (field === "data") {
      dataLines.push(value);
    }
  }

  if (dataLines.length === 0) {
    return null;
  }

  return {
    id,
    event,
    data: dataLines.join("\n"),
  };
}

/**
 * Safely parse a raw SSE frame into a typed `AgentEvent`.
 * Returns `null` for malformed JSON or unknown event types instead of crashing the stream.
 */
export function parseAgentEventFrame(frame: RawSseFrame): AgentEvent | null {
  try {
    const parsed: unknown = JSON.parse(frame.data);
    if (typeof parsed !== "object" || parsed === null) {
      return null;
    }
    const record = parsed as Record<string, unknown>;
    const eventType = record.event_type;
    if (
      typeof eventType !== "string" ||
      !KNOWN_AGENT_EVENTS.has(eventType as AgentEvent["event_type"])
    ) {
      return null;
    }
    if (typeof record.request_id !== "string" || typeof record.thread_id !== "string") {
      return null;
    }
    if (typeof record.payload !== "object" || record.payload === null) {
      record.payload = {};
    }
    return parsed as AgentEvent;
  } catch {
    return null;
  }
}

/**
 * Incrementally consume an SSE `ReadableStream<Uint8Array>`, handling split UTF-8
 * chunks and both `\n\n` and `\r\n\r\n` frame delimiters.
 */
export async function consumeSseStream(
  body: ReadableStream<Uint8Array>,
  onEvent: (event: AgentEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  const reader = body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  const flushCompleteFrames = (finalFlush: boolean): void => {
    const normalized = buffer.replace(/\r\n/g, "\n").replace(/\r/g, "\n");
    const blocks = normalized.split("\n\n");
    buffer = finalFlush ? "" : (blocks.pop() ?? "");

    for (const block of blocks) {
      const trimmed = block.trim();
      if (!trimmed) continue;
      const frame = parseSseBlock(trimmed);
      if (!frame) continue;
      const event = parseAgentEventFrame(frame);
      if (event) {
        onEvent(event);
      }
    }
  };

  try {
    while (true) {
      if (signal?.aborted) {
        throw new DOMException("The operation was aborted.", "AbortError");
      }
      const { value, done } = await reader.read();
      if (done) {
        buffer += decoder.decode();
        flushCompleteFrames(true);
        break;
      }
      buffer += decoder.decode(value, { stream: true });
      flushCompleteFrames(false);
    }
  } finally {
    try {
      await reader.cancel();
    } catch {
      // Ignore cancel errors on already-closed or aborted streams.
    }
    reader.releaseLock();
  }
}
