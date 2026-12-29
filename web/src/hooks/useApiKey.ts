import { useCallback, useState } from "react";

const SESSION_KEY = "agentic-loop.api_key";

function readSessionApiKey(): string | null {
  try {
    const value = window.sessionStorage.getItem(SESSION_KEY);
    return value && value.trim() ? value.trim() : null;
  } catch {
    return null;
  }
}

export function useApiKey() {
  const [apiKey, setApiKeyState] = useState<string | null>(() => readSessionApiKey());

  const saveApiKey = useCallback((value: string) => {
    const cleaned = value.trim();
    setApiKeyState(cleaned || null);
    try {
      if (cleaned) {
        window.sessionStorage.setItem(SESSION_KEY, cleaned);
      } else {
        window.sessionStorage.removeItem(SESSION_KEY);
      }
    } catch {
      // Fall back to in-memory state if sessionStorage is unavailable.
    }
  }, []);

  const clearApiKey = useCallback(() => {
    setApiKeyState(null);
    try {
      window.sessionStorage.removeItem(SESSION_KEY);
    } catch {
      // Ignore storage errors.
    }
  }, []);

  return {
    apiKey,
    hasApiKey: Boolean(apiKey),
    saveApiKey,
    clearApiKey,
  };
}
