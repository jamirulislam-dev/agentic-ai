import type { ExecutionStatus } from "../api/types";

export type MessageRole = "user" | "assistant";

export type MessageStatus =
  | "streaming"
  | "completed"
  | "limit_reached"
  | "failed"
  | "cancelled";

export type ToolCallStatus = "running" | "completed" | "failed";

export interface ToolCallTrace {
  id: string;
  name: string;
  status: ToolCallStatus;
  durationMs?: number;
  truncated?: boolean;
  error?: string;
}

export interface TurnMetrics {
  llmCalls: number;
  toolCalls: number;
  toolRounds: number;
  durationMs: number;
}

export interface ChatMessage {
  id: string;
  role: MessageRole;
  content: string;
  createdAt: string;
  status: MessageStatus;
  terminationReason?: string | null;
  errorMessage?: string | null;
  requestId?: string | null;
  metrics?: TurnMetrics;
  toolCalls: ToolCallTrace[];
  tokensStreamed?: boolean;
}

export interface ChatThread {
  id: string;
  title: string;
  createdAt: string;
  updatedAt: string;
  messages: ChatMessage[];
}

export interface ChatState {
  threads: ChatThread[];
  activeThreadId: string | null;
  streamingThreadIds: string[];
}

export type ExecutionStatusEvent = ExecutionStatus;
