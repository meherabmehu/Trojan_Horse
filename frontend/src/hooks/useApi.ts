"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { ApiError, api } from "@/lib/api";

interface State<T> {
  data: T | null;
  error: string | null;
  loading: boolean;
}

/**
 * Fetch a GET endpoint with loading/error state and optional polling.
 *
 * Polling is a safety net only — the primary update path is the WebSocket
 * feed, so intervals here are deliberately long.
 */
export function useApi<T>(
  path: string | null,
  options: { pollMs?: number; enabled?: boolean; deps?: unknown[] } = {},
) {
  const { pollMs, enabled = true, deps = [] } = options;
  const [state, setState] = useState<State<T>>({ data: null, error: null, loading: true });
  const mounted = useRef(true);

  const load = useCallback(
    async (quiet = false) => {
      if (!path || !enabled) {
        setState({ data: null, error: null, loading: false });
        return;
      }
      if (!quiet) setState((s) => ({ ...s, loading: true, error: null }));
      try {
        const data = await api.get<T>(path);
        if (mounted.current) setState({ data, error: null, loading: false });
      } catch (err) {
        if (!mounted.current) return;
        const message =
          err instanceof ApiError ? err.message : "Network unavailable. Check your connection.";
        setState((s) => ({ data: s.data, error: message, loading: false }));
      }
    },
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [path, enabled, ...deps],
  );

  useEffect(() => {
    mounted.current = true;
    load();
    return () => {
      mounted.current = false;
    };
  }, [load]);

  useEffect(() => {
    if (!pollMs || !enabled || !path) return;
    const id = setInterval(() => load(true), pollMs);
    return () => clearInterval(id);
  }, [pollMs, enabled, path, load]);

  return {
    ...state,
    refresh: useCallback(() => load(true), [load]),
    reload: useCallback(() => load(false), [load]),
    setData: useCallback((updater: (prev: T | null) => T | null) => {
      setState((s) => ({ ...s, data: updater(s.data) }));
    }, []),
  };
}

/** Wrap a mutating call with pending state and typed error handling. */
export function useMutation<TArgs extends unknown[], TResult>(
  fn: (...args: TArgs) => Promise<TResult>,
) {
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);

  const mutate = useCallback(
    async (...args: TArgs): Promise<TResult | null> => {
      setPending(true);
      setError(null);
      try {
        return await fn(...args);
      } catch (err) {
        setError(
          err instanceof ApiError
            ? err
            : new ApiError(0, "NETWORK_ERROR", "Could not reach the server."),
        );
        return null;
      } finally {
        setPending(false);
      }
    },
    [fn],
  );

  return { mutate, pending, error, clearError: () => setError(null) };
}
