import { consumeSseStream } from "./sse";
import type {
  AgentEvent,
  ErrorResponse,
  HealthReadyResponse,
  ThreadCreateResponse,
  ToolListResponse,
} from "./types";

export class ApiError extends Error {
  readonly status: number;
  readonly errorCode: string;
  readonly requestId: string | null;

  constructor(
    status: number,
    errorCode: string,
    message: string,
    requestId: string | null = null,
  ) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.errorCode = errorCode;
    this.requestId = requestId;
  }
}

export interface StreamChatOptions {
  message: string;
  threadId: string;
  apiKey?: string | null;
  signal?: AbortSignal;
  onEvent: (event: AgentEvent) => void;
}

const API_BASE = (import.meta.env.VITE_API_BASE_URL ?? "").replace(/\/+$/, "");

function buildHeaders(apiKey?: string | null, includeJson = false): Headers {
  const headers = new Headers();
  if (includeJson) {
    headers.set("Content-Type", "application/json");
  }
  const trimmedKey = apiKey?.trim();
  if (trimmedKey) {
    headers.set("X-API-Key", trimmedKey);
  }
  return headers;
}

async function parseErrorResponse(response: Response): Promise<ApiError> {
  const fallbackRequestId = response.headers.get("X-Request-ID");
  try {
    const body = (await response.json()) as Partial<ErrorResponse>;
    const errorCode =
      typeof body.error_code === "string" ? body.error_code : `http_${response.status}`;
    const message =
      typeof body.message === "string" && body.message.trim()
        ? body.message
        : response.statusText || "Request failed.";
    const requestId =
      typeof body.request_id === "string" ? body.request_id : fallbackRequestId;
    return new ApiError(response.status, errorCode, message, requestId);
  } catch {
    return new ApiError(
      response.status,
      `http_${response.status}`,
      defaultMessageForStatus(response.status),
      fallbackRequestId,
    );
  }
}

function defaultMessageForStatus(status: number): string {
  switch (status) {
    case 401:
      return "API key required or invalid.";
    case 409:
      return "Another request is already running for this thread.";
    case 413:
      return "Request body exceeds the server size limit.";
    case 422:
      return "Message validation failed.";
    case 503:
      return "Server is temporarily busy or not ready.";
    default:
      return `Request failed with HTTP ${status}.`;
  }
}

export async function getHealthReady(signal?: AbortSignal): Promise<HealthReadyResponse> {
  const response = await fetch(`${API_BASE}/health/ready`, {
    method: "GET",
    signal,
  });
  if (!response.ok) {
    throw await parseErrorResponse(response);
  }
  return (await response.json()) as HealthReadyResponse;
}

export async function listTools(
  apiKey?: string | null,
  signal?: AbortSignal,
): Promise<ToolListResponse> {
  const response = await fetch(`${API_BASE}/v1/tools`, {
    method: "GET",
    headers: buildHeaders(apiKey),
    signal,
  });
  if (!response.ok) {
    throw await parseErrorResponse(response);
  }
  return (await response.json()) as ToolListResponse;
}

export async function createThread(
  apiKey?: string | null,
  signal?: AbortSignal,
): Promise<ThreadCreateResponse> {
  const response = await fetch(`${API_BASE}/v1/threads`, {
    method: "POST",
    headers: buildHeaders(apiKey),
    signal,
  });
  if (!response.ok) {
    throw await parseErrorResponse(response);
  }
  return (await response.json()) as ThreadCreateResponse;
}

export async function streamChat({
  message,
  threadId,
  apiKey,
  signal,
  onEvent,
}: StreamChatOptions): Promise<void> {
  const response = await fetch(`${API_BASE}/v1/chat/stream`, {
    method: "POST",
    headers: buildHeaders(apiKey, true),
    body: JSON.stringify({
      message,
      thread_id: threadId,
    }),
    signal,
  });

  if (!response.ok) {
    throw await parseErrorResponse(response);
  }

  if (!response.body) {
    throw new ApiError(500, "empty_stream", "Server returned an empty streaming response.");
  }

  await consumeSseStream(response.body, onEvent, signal);
}
