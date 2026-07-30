"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { WS_URL, tokens } from "@/lib/api";

export interface RealtimeEvent<T = Record<string, unknown>> {
  event: string;
  topic: string | null;
  data: T;
  ts: string;
}

type Handler = (e: RealtimeEvent) => void;

/**
 * Single shared WebSocket for the whole app.
 *
 * This is what removes page refreshes: components register a handler for the
 * events they care about and the connection is reused, reconnecting with
 * exponential backoff if the network drops.
 */
class RealtimeClient {
  private socket: WebSocket | null = null;
  private handlers = new Set<Handler>();
  private statusHandlers = new Set<(s: Status) => void>();
  private attempt = 0;
  private timer: ReturnType<typeof setTimeout> | null = null;
  private closing = false;
  status: Status = "connecting";

  connect() {
    if (typeof window === "undefined") return;
    if (this.socket && (this.socket.readyState === 0 || this.socket.readyState === 1)) return;

    const token = tokens.access;
    if (!token) return;

    this.closing = false;
    this.setStatus(this.attempt === 0 ? "connecting" : "reconnecting");

    try {
      const ws = new WebSocket(`${WS_URL}/ws?token=${encodeURIComponent(token)}`);
      this.socket = ws;

      ws.onopen = () => {
        this.attempt = 0;
        this.setStatus("connected");
      };

      ws.onmessage = (raw) => {
        try {
          const payload = JSON.parse(raw.data) as RealtimeEvent;
          if (payload.event === "ping") {
            ws.send(JSON.stringify({ action: "pong" }));
            return;
          }
          this.handlers.forEach((h) => h(payload));
        } catch {
          /* ignore malformed frames */
        }
      };

      ws.onclose = () => {
        this.socket = null;
        if (this.closing) {
          this.setStatus("disconnected");
          return;
        }
        this.setStatus("reconnecting");
        this.scheduleReconnect();
      };

      ws.onerror = () => ws.close();
    } catch {
      this.scheduleReconnect();
    }
  }

  private scheduleReconnect() {
    if (this.timer) clearTimeout(this.timer);
    this.attempt = Math.min(this.attempt + 1, 6);
    const delay = Math.min(1000 * 2 ** (this.attempt - 1), 20_000);
    this.timer = setTimeout(() => this.connect(), delay);
  }

  private setStatus(s: Status) {
    this.status = s;
    this.statusHandlers.forEach((h) => h(s));
  }

  subscribe(topic: string) {
    if (this.socket?.readyState === 1) {
      this.socket.send(JSON.stringify({ action: "subscribe", topic }));
    }
  }

  on(handler: Handler) {
    this.handlers.add(handler);
    return () => {
      this.handlers.delete(handler);
    };
  }

  onStatus(handler: (s: Status) => void) {
    this.statusHandlers.add(handler);
    handler(this.status);
    return () => {
      this.statusHandlers.delete(handler);
    };
  }

  disconnect() {
    this.closing = true;
    if (this.timer) clearTimeout(this.timer);
    this.socket?.close();
    this.socket = null;
  }
}

export type Status = "connecting" | "connected" | "reconnecting" | "disconnected";

let client: RealtimeClient | null = null;
function getClient() {
  if (!client) client = new RealtimeClient();
  return client;
}

/**
 * Listen for realtime events.
 *
 * @param events  event names to react to (empty = all)
 * @param onEvent handler; keep it stable or accept re-subscription
 */
export function useRealtime(events: string[], onEvent: (e: RealtimeEvent) => void) {
  const [status, setStatus] = useState<Status>("connecting");
  const handlerRef = useRef(onEvent);
  handlerRef.current = onEvent;

  const key = events.join("|");

  useEffect(() => {
    const c = getClient();
    c.connect();
    const offStatus = c.onStatus(setStatus);
    const off = c.on((e) => {
      if (events.length === 0 || events.includes(e.event)) handlerRef.current(e);
    });
    return () => {
      off();
      offStatus();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);

  const subscribe = useCallback((topic: string) => getClient().subscribe(topic), []);

  return { status, subscribe };
}

export function useRealtimeStatus() {
  const [status, setStatus] = useState<Status>("connecting");
  useEffect(() => {
    const c = getClient();
    c.connect();
    const off = c.onStatus(setStatus);
    return () => {
      off();
    };
  }, []);
  return status;
}

export function disconnectRealtime() {
  client?.disconnect();
  client = null;
}
