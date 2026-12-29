import { useCallback, useEffect, useReducer, useRef } from "react";
import { chatReducer } from "../state/chatReducer";
import {
  clearStoredChatState,
  loadChatState,
  saveChatState,
} from "../state/storage";
import type { ChatThread } from "../state/types";

export function useChatStore() {
  const [state, dispatch] = useReducer(chatReducer, undefined, loadChatState);
  const saveTimerRef = useRef<number | null>(null);

  useEffect(() => {
    if (saveTimerRef.current !== null) {
      window.clearTimeout(saveTimerRef.current);
    }
    saveTimerRef.current = window.setTimeout(() => {
      saveChatState(state);
      saveTimerRef.current = null;
    }, 120);
    return () => {
      if (saveTimerRef.current !== null) {
        window.clearTimeout(saveTimerRef.current);
      }
    };
  }, [state]);

  const activeThread: ChatThread | null =
    state.threads.find((t) => t.id === state.activeThreadId) ?? null;

  const isThreadStreaming = useCallback(
    (threadId: string | null) =>
      threadId !== null && state.streamingThreadIds.includes(threadId),
    [state.streamingThreadIds],
  );

  const clearAllThreads = useCallback(() => {
    clearStoredChatState();
    dispatch({ type: "CLEAR_ALL" });
  }, []);

  return {
    state,
    activeThread,
    dispatch,
    isThreadStreaming,
    clearAllThreads,
  };
}
