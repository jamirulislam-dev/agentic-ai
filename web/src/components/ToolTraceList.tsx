import { useState } from "react";
import {
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Loader2,
  XCircle,
} from "lucide-react";
import type { ToolCallTrace } from "../state/types";

interface ToolTraceListProps {
  toolCalls: ToolCallTrace[];
}

function ToolCard({ trace }: { trace: ToolCallTrace }) {
  const [expanded, setExpanded] = useState(false);

  const statusIcon =
    trace.status === "running" ? (
      <Loader2 size={14} className="spin tool-status-running" aria-hidden="true" />
    ) : trace.status === "completed" ? (
      <CheckCircle2 size={14} className="tool-status-completed" aria-hidden="true" />
    ) : (
      <XCircle size={14} className="tool-status-failed" aria-hidden="true" />
    );

  const shortId = trace.id.length > 14 ? `${trace.id.slice(0, 12)}…` : trace.id;

  return (
    <div className="tool-card">
      <button
        type="button"
        className="tool-card-header"
        aria-expanded={expanded}
        onClick={() => setExpanded((prev) => !prev)}
      >
        <span className="tool-card-title">
          {statusIcon}
          <span>{trace.name}</span>
          {trace.truncated ? <span className="pill pill-warn">truncated</span> : null}
        </span>

        <span className="tool-card-meta">
          {typeof trace.durationMs === "number" ? <span>{trace.durationMs.toFixed(0)}ms</span> : null}
          <span className={`tool-status-${trace.status}`}>{trace.status}</span>
          {expanded ? <ChevronDown size={14} aria-hidden="true" /> : <ChevronRight size={14} aria-hidden="true" />}
        </span>
      </button>

      {expanded ? (
        <dl className="tool-card-details">
          <dt>Call ID</dt>
          <dd title={trace.id}>{shortId}</dd>
          <dt>Status</dt>
          <dd>{trace.status}</dd>
          {typeof trace.durationMs === "number" ? (
            <>
              <dt>Duration</dt>
              <dd>{trace.durationMs.toFixed(2)} ms</dd>
            </>
          ) : null}
          {trace.truncated ? (
            <>
              <dt>Output</dt>
              <dd>Truncated to configured character limit</dd>
            </>
          ) : null}
          {trace.error ? (
            <>
              <dt>Error</dt>
              <dd className="tool-status-failed">{trace.error}</dd>
            </>
          ) : null}
          <dt>Note</dt>
          <dd>Metadata only — tool arguments and raw payloads are not streamed.</dd>
        </dl>
      ) : null}
    </div>
  );
}

export function ToolTraceList({ toolCalls }: ToolTraceListProps) {
  if (toolCalls.length === 0) return null;

  return (
    <div className="tool-trace-list" aria-label="Tool call traces">
      {toolCalls.map((trace) => (
        <ToolCard key={trace.id} trace={trace} />
      ))}
    </div>
  );
}
