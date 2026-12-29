export type ExecutionStatus = "running" | "completed" | "limit_reached" | "failed";

export interface HealthReadyResponse {
  status: "ready";
  model: string;
  memory_enabled: boolean;
  memory_backend: string;
  tool_count: number;
}

export interface ThreadCreateResponse {
  thread_id: string;
}

export interface ToolInfo {
  name: string;
  description: string;
}

export interface ToolListResponse {
  tools: ToolInfo[];
}

export interface ErrorDetail {
  loc?: string[];
  type?: string;
  msg?: string;
}

export interface ErrorResponse {
  error_code: string;
  message: string;
  request_id?: string | null;
  details?: ErrorDetail[] | null;
}

export interface AgentResponse {
  request_id: string;
  thread_id: string;
  answer: string;
  status: ExecutionStatus;
  termination_reason: string | null;
  llm_calls: number;
  tool_calls: number;
  tool_rounds: number;
  duration_ms: number;
}

export interface BaseAgentEvent {
  request_id: string;
  thread_id: string;
  node: string | null;
  timestamp: string;
}

export interface AgentStartedEvent extends BaseAgentEvent {
  event_type: "agent_started";
  payload: {
    thread_id?: string;
  };
}

export interface ModelTokenEvent extends BaseAgentEvent {
  event_type: "model_token";
  payload: {
    token?: string;
  };
}

export interface ToolStartedEvent extends BaseAgentEvent {
  event_type: "tool_started";
  payload: {
    tool?: string;
    tool_call_id?: string;
  };
}

export interface ToolCompletedEvent extends BaseAgentEvent {
  event_type: "tool_completed";
  payload: {
    tool?: string;
    tool_call_id?: string;
    duration_ms?: number;
    truncated?: boolean;
    status?: string;
  };
}

export interface ToolFailedEvent extends BaseAgentEvent {
  event_type: "tool_failed";
  payload: {
    tool?: string;
    tool_call_id?: string;
    error?: string;
    duration_ms?: number;
    truncated?: boolean;
    status?: string;
  };
}

export interface TerminalEventPayload {
  answer?: string;
  error?: string;
  status?: ExecutionStatus;
  termination_reason?: string | null;
  llm_calls?: number;
  tool_calls?: number;
  tool_rounds?: number;
  duration_ms?: number;
  tokens_streamed?: boolean;
}

export interface AgentCompletedEvent extends BaseAgentEvent {
  event_type: "agent_completed";
  payload: TerminalEventPayload;
}

export interface LimitReachedEvent extends BaseAgentEvent {
  event_type: "limit_reached";
  payload: TerminalEventPayload;
}

export interface AgentFailedEvent extends BaseAgentEvent {
  event_type: "agent_failed";
  payload: TerminalEventPayload;
}

export type AgentEvent =
  | AgentStartedEvent
  | ModelTokenEvent
  | ToolStartedEvent
  | ToolCompletedEvent
  | ToolFailedEvent
  | AgentCompletedEvent
  | LimitReachedEvent
  | AgentFailedEvent;

export const KNOWN_AGENT_EVENTS = new Set<AgentEvent["event_type"]>([
  "agent_started",
  "model_token",
  "tool_started",
  "tool_completed",
  "tool_failed",
  "agent_completed",
  "limit_reached",
  "agent_failed",
]);
