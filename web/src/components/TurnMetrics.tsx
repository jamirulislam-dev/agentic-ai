import type { ChatMessage } from "../state/types";

interface TurnMetricsProps {
  message: ChatMessage;
}

const STATUS_LABELS: Record<ChatMessage["status"], string> = {
  streaming: "Streaming",
  completed: "Completed",
  limit_reached: "Limit reached",
  failed: "Failed",
  cancelled: "Stopped",
};

export function TurnMetrics({ message }: TurnMetricsProps) {
  if (message.status === "streaming") return null;

  const { metrics, status, terminationReason } = message;
  const showReason =
    terminationReason && terminationReason !== "final_answer" && terminationReason !== "";

  if (!metrics && status === "completed" && !showReason) {
    return null;
  }

  return (
    <div className="turn-metrics" aria-label="Turn metrics">
      <span className={`status-tag status-tag-${status}`}>{STATUS_LABELS[status]}</span>
      {showReason ? <span className="metric-chip">{terminationReason}</span> : null}
      {metrics ? (
        <>
          <span className="metric-chip">{metrics.llmCalls} llm</span>
          <span className="metric-chip">
            {metrics.toolCalls} tool{metrics.toolCalls === 1 ? "" : "s"}
          </span>
          <span className="metric-chip">
            {metrics.toolRounds} round{metrics.toolRounds === 1 ? "" : "s"}
          </span>
          <span className="metric-chip">{metrics.durationMs.toFixed(0)} ms</span>
        </>
      ) : null}
    </div>
  );
}
