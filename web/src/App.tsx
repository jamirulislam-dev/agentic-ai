import { useCallback, useEffect, useRef, useState } from "react";
import { RotateCcw, X } from "lucide-react";
import {
  ApiError,
  createThread,
  getHealthReady,
  listTools,
  streamChat,
} from "./api/client";
import type { HealthReadyResponse, ToolInfo } from "./api/types";
import { ApiKeyModal } from "./components/ApiKeyModal";
import { Composer } from "./components/Composer";
import { Header, type HealthState } from "./components/Header";
import { MessageList } from "./components/MessageList";
import { Sidebar } from "./components/Sidebar";
import { ToolsPanel } from "./components/ToolsPanel";
import { useApiKey } from "./hooks/useApiKey";
import { useChatStore } from "./hooks/useChatStore";
import { useTheme } from "./hooks/useTheme";

interface BannerError {
  message: string;
  requestId?: string | null;
  retryMessage?: string;
}

function makeId(prefix: string): string {
  const random =
    typeof crypto !== "undefined" && typeof crypto.randomUUID === "function"
      ? crypto.randomUUID().slice(0, 12)
      : Math.random().toString(36).slice(2, 14);
  return `${prefix}-${random}`;
}

export function App() {
  const { theme, toggleTheme } = useTheme();
  const { apiKey, hasApiKey, saveApiKey, clearApiKey } = useApiKey();
  const { state, activeThread, dispatch, isThreadStreaming, clearAllThreads } = useChatStore();

  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [composerValue, setComposerValue] = useState("");
  const [healthState, setHealthState] = useState<HealthState>("checking");
  const [health, setHealth] = useState<HealthReadyResponse | null>(null);

  const [toolsOpen, setToolsOpen] = useState(false);
  const [tools, setTools] = useState<ToolInfo[]>([]);
  const [toolsLoading, setToolsLoading] = useState(false);
  const [toolsError, setToolsError] = useState<string | null>(null);

  const [apiKeyModalOpen, setApiKeyModalOpen] = useState(false);
  const [authError, setAuthError] = useState<string | null>(null);
  const [bannerError, setBannerError] = useState<BannerError | null>(null);

  const abortControllersRef = useRef<Map<string, AbortController>>(new Map());
  const pendingRetryRef = useRef<(() => void) | null>(null);

  const activeThreadId = activeThread?.id ?? null;
  const activeStreaming = isThreadStreaming(activeThreadId);

  const checkHealth = useCallback(async () => {
    try {
      const ready = await getHealthReady();
      setHealth(ready);
      setHealthState("ready");
    } catch {
      setHealth(null);
      setHealthState("unavailable");
    }
  }, []);

  useEffect(() => {
    void checkHealth();
  }, [checkHealth]);

  useEffect(() => {
    const controllers = abortControllersRef.current;
    return () => {
      for (const controller of controllers.values()) {
        controller.abort();
      }
      controllers.clear();
    };
  }, []);

  const loadTools = useCallback(
    async (keyOverride?: string | null) => {
      setToolsLoading(true);
      setToolsError(null);
      try {
        const result = await listTools(keyOverride !== undefined ? keyOverride : apiKey);
        setTools(result.tools);
      } catch (err) {
        if (err instanceof ApiError && err.status === 401) {
          setAuthError("Enter a valid X-API-Key to load registered tools.");
          setApiKeyModalOpen(true);
          pendingRetryRef.current = () => {
            void loadTools();
          };
          setToolsError("API key required.");
        } else {
          setToolsError(err instanceof Error ? err.message : "Failed to load tools.");
        }
      } finally {
        setToolsLoading(false);
      }
    },
    [apiKey],
  );

  const handleOpenTools = useCallback(() => {
    setToolsOpen(true);
    void loadTools();
  }, [loadTools]);

  const handleNewChat = useCallback(async () => {
    setBannerError(null);
    setSidebarOpen(false);
    try {
      const created = await createThread(apiKey);
      dispatch({ type: "CREATE_THREAD", threadId: created.thread_id });
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        setAuthError("Enter a valid X-API-Key to start a new conversation.");
        setApiKeyModalOpen(true);
        pendingRetryRef.current = () => {
          void handleNewChat();
        };
        return;
      }
      // Fall back to a client-generated thread ID so the user can retry sending once online.
      dispatch({ type: "CREATE_THREAD", threadId: makeId("thread") });
      setBannerError({
        message:
          err instanceof Error
            ? `Could not reach server (${err.message}). Created a local thread.`
            : "Could not reach server to create a thread.",
        requestId: err instanceof ApiError ? err.requestId : null,
      });
    }
  }, [apiKey, dispatch]);

  const sendMessage = useCallback(
    async (rawText: string, threadIdOverride?: string | null) => {
      const message = rawText.trim();
      if (!message) return;

      let targetThreadId = threadIdOverride ?? activeThreadId;
      if (targetThreadId && isThreadStreaming(targetThreadId)) {
        return;
      }

      setBannerError(null);

      if (!targetThreadId) {
        try {
          const created = await createThread(apiKey);
          targetThreadId = created.thread_id;
          dispatch({ type: "CREATE_THREAD", threadId: targetThreadId });
        } catch (err) {
          if (err instanceof ApiError && err.status === 401) {
            setAuthError("API authentication is enabled. Enter your X-API-Key to continue.");
            setApiKeyModalOpen(true);
            pendingRetryRef.current = () => {
              void sendMessage(message, null);
            };
            return;
          }
          setBannerError({
            message:
              err instanceof Error
                ? err.message
                : "Failed to reach the API server. Is it running?",
            requestId: err instanceof ApiError ? err.requestId : null,
            retryMessage: message,
          });
          return;
        }
      }

      const userMessageId = makeId("user");
      const assistantMessageId = makeId("asst");
      const controller = new AbortController();
      abortControllersRef.current.set(targetThreadId, controller);

      setComposerValue("");
      dispatch({
        type: "START_TURN",
        threadId: targetThreadId,
        userMessageId,
        assistantMessageId,
        content: message,
      });

      let sawTerminalEvent = false;
      try {
        await streamChat({
          message,
          threadId: targetThreadId,
          apiKey,
          signal: controller.signal,
          onEvent(event) {
            if (
              event.event_type === "agent_completed" ||
              event.event_type === "limit_reached" ||
              event.event_type === "agent_failed"
            ) {
              sawTerminalEvent = true;
            }
            dispatch({
              type: "APPLY_EVENT",
              threadId: targetThreadId!,
              assistantMessageId,
              event,
            });
          },
        });

        // Guard against streams that close unexpectedly without emitting a terminal event.
        if (!sawTerminalEvent) {
          dispatch({
            type: "CANCEL_TURN",
            threadId: targetThreadId,
            assistantMessageId,
          });
        }
      } catch (err) {
        if (controller.signal.aborted || (err instanceof DOMException && err.name === "AbortError")) {
          dispatch({
            type: "CANCEL_TURN",
            threadId: targetThreadId,
            assistantMessageId,
          });
          return;
        }

        if (err instanceof ApiError && err.status === 401) {
          dispatch({
            type: "FAIL_TURN",
            threadId: targetThreadId,
            assistantMessageId,
            errorMessage: "Authentication required (invalid or missing X-API-Key).",
            requestId: err.requestId,
          });
          setAuthError("Invalid or missing X-API-Key. Enter a valid key to continue.");
          setApiKeyModalOpen(true);
          return;
        }

        const errorMessage =
          err instanceof Error ? err.message : "Network error while streaming response.";
        const requestId = err instanceof ApiError ? err.requestId : null;
        dispatch({
          type: "FAIL_TURN",
          threadId: targetThreadId,
          assistantMessageId,
          errorMessage,
          requestId,
        });
        setBannerError({
          message: errorMessage,
          requestId,
          retryMessage: err instanceof ApiError && (err.status === 409 || err.status === 503) ? message : undefined,
        });
      } finally {
        if (abortControllersRef.current.get(targetThreadId) === controller) {
          abortControllersRef.current.delete(targetThreadId);
        }
      }
    },
    [activeThreadId, apiKey, dispatch, isThreadStreaming],
  );

  const handleSend = useCallback(() => {
    void sendMessage(composerValue);
  }, [composerValue, sendMessage]);

  const handleStop = useCallback(() => {
    if (!activeThreadId) return;
    const controller = abortControllersRef.current.get(activeThreadId);
    if (controller) {
      controller.abort();
    }
  }, [activeThreadId]);

  const handleDeleteThread = useCallback(
    (threadId: string) => {
      const controller = abortControllersRef.current.get(threadId);
      if (controller) {
        controller.abort();
        abortControllersRef.current.delete(threadId);
      }
      dispatch({ type: "DELETE_THREAD", threadId });
    },
    [dispatch],
  );

  const handleClearAll = useCallback(() => {
    for (const controller of abortControllersRef.current.values()) {
      controller.abort();
    }
    abortControllersRef.current.clear();
    clearAllThreads();
    setBannerError(null);
  }, [clearAllThreads]);

  const handleSaveApiKey = useCallback(
    (key: string) => {
      saveApiKey(key);
      setAuthError(null);
      setApiKeyModalOpen(false);
      const retry = pendingRetryRef.current;
      pendingRetryRef.current = null;
      if (retry) {
        retry();
      }
    },
    [saveApiKey],
  );

  return (
    <div className="app-shell">
      <Sidebar
        open={sidebarOpen}
        threads={state.threads}
        activeThreadId={activeThreadId}
        streamingThreadIds={state.streamingThreadIds}
        onClose={() => setSidebarOpen(false)}
        onNewChat={() => void handleNewChat()}
        onSelectThread={(threadId) => {
          dispatch({ type: "SELECT_THREAD", threadId });
          setSidebarOpen(false);
          setBannerError(null);
        }}
        onDeleteThread={handleDeleteThread}
        onClearAll={handleClearAll}
      />

      <main className="main-pane">
        <Header
          healthState={healthState}
          health={health}
          theme={theme}
          hasApiKey={hasApiKey}
          onToggleSidebar={() => setSidebarOpen((prev) => !prev)}
          onOpenTools={handleOpenTools}
          onOpenApiKey={() => {
            setAuthError(null);
            setApiKeyModalOpen(true);
          }}
          onToggleTheme={toggleTheme}
        />

        {bannerError ? (
          <div className="error-banner" role="alert">
            <div className="error-banner-body">
              <span>{bannerError.message}</span>
              {bannerError.requestId ? (
                <span className="error-banner-meta">request_id: {bannerError.requestId}</span>
              ) : null}
            </div>
            <div className="error-banner-actions">
              {bannerError.retryMessage ? (
                <button
                  type="button"
                  className="icon-btn"
                  onClick={() => {
                    const retry = bannerError.retryMessage;
                    setBannerError(null);
                    if (retry) void sendMessage(retry);
                  }}
                >
                  <RotateCcw size={13} aria-hidden="true" />
                  Retry
                </button>
              ) : null}
              <button
                type="button"
                className="icon-btn"
                aria-label="Dismiss error"
                onClick={() => setBannerError(null)}
              >
                <X size={13} />
              </button>
            </div>
          </div>
        ) : null}

        <MessageList
          messages={activeThread?.messages ?? []}
          onSelectPrompt={(prompt) => void sendMessage(prompt)}
        />

        <Composer
          value={composerValue}
          streaming={activeStreaming}
          onChange={setComposerValue}
          onSend={handleSend}
          onStop={handleStop}
        />
      </main>

      <ToolsPanel
        open={toolsOpen}
        tools={tools}
        loading={toolsLoading}
        error={toolsError}
        onClose={() => setToolsOpen(false)}
      />

      <ApiKeyModal
        key={apiKeyModalOpen ? "open" : "closed"}
        open={apiKeyModalOpen}
        initialKey={apiKey}
        authError={authError}
        onSave={handleSaveApiKey}
        onClear={() => {
          clearApiKey();
          setAuthError(null);
        }}
        onClose={() => {
          pendingRetryRef.current = null;
          setApiKeyModalOpen(false);
        }}
      />
    </div>
  );
}
