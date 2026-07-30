"use client";

import { AnimatePresence, motion } from "framer-motion";
import { MessageCircle, Send, Sparkles, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import { AiBadge, Spinner } from "@/components/ui";
import { api, type Role } from "@/lib/api";
import { cn } from "@/lib/utils";

interface Message {
  role: "user" | "assistant";
  text: string;
  source?: string;
}

interface AnswerResponse {
  answer: string;
  source: string;
  suggestions: string[];
}

const GREETING: Record<Role, string> = {
  HOUSE_OWNER:
    "Hello! I can tell you about your pickups, how to sort your waste, or help you report a problem.",
  VAN_DRIVER: "Ready when you are. Ask about your queue, capacity or remaining trips.",
  STS_MANAGER:
    "I can help with your station's fill level, inbound vans and when to request a truck.",
  LANDFILL_MANAGER:
    "Ask me which station needs a truck first, or which vehicles still have driving hours.",
  AREA_HEAD: "Ask about service levels, flagged trips or complaints in your area.",
  ADMIN: "Ask me anything about the city's waste operations.",
};

export function Assistant({ role }: { role: Role }) {
  const [open, setOpen] = useState(false);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [messages, setMessages] = useState<Message[]>([]);
  const [suggestions, setSuggestions] = useState<string[]>([]);
  const scrollRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (open && messages.length === 0) {
      setMessages([{ role: "assistant", text: GREETING[role] }]);
      api
        .get<{ suggestions: string[] }>("/ai/suggestions")
        .then((d) => setSuggestions(d.suggestions ?? []))
        .catch(() => setSuggestions([]));
    }
  }, [open, role, messages.length]);

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: "smooth" });
  }, [messages, busy]);

  const send = async (text: string) => {
    const question = text.trim();
    if (!question || busy) return;

    setMessages((m) => [...m, { role: "user", text: question }]);
    setInput("");
    setSuggestions([]);
    setBusy(true);

    try {
      const res = await api.post<AnswerResponse>("/ai/assistant", { question });
      setMessages((m) => [...m, { role: "assistant", text: res.answer, source: res.source }]);
      if (res.suggestions?.length) setSuggestions(res.suggestions);
    } catch {
      setMessages((m) => [
        ...m,
        {
          role: "assistant",
          text: "I could not reach the server just now. Please try again in a moment.",
          source: "fallback",
        },
      ]);
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <button
        onClick={() => setOpen((o) => !o)}
        className={cn(
          "fixed bottom-5 right-5 z-[60] grid h-13 w-13 place-items-center rounded-full bg-brand-600 text-white shadow-lift transition-all duration-200 ease-spring hover:bg-brand-700 hover:shadow-glow active:scale-95",
          "h-13 w-13 p-3.5",
        )}
        aria-label={open ? "Close assistant" : "Open assistant"}
        aria-expanded={open}
      >
        {open ? <X className="h-5 w-5" /> : <MessageCircle className="h-5 w-5" />}
      </button>

      <AnimatePresence>
        {open && (
          <motion.div
            initial={{ opacity: 0, y: 20, scale: 0.96 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0, y: 16, scale: 0.97 }}
            transition={{ duration: 0.24, ease: [0.22, 1, 0.36, 1] }}
            className="fixed bottom-24 right-5 z-[60] flex h-[min(30rem,calc(100vh-9rem))] w-[min(23rem,calc(100vw-2.5rem))] flex-col overflow-hidden card shadow-lift"
            role="dialog"
            aria-label="Nirmol assistant"
          >
            <div className="flex items-center gap-2.5 border-b bg-gradient-to-r from-brand-50 to-transparent px-4 py-3 dark:from-brand-500/10">
              <div className="grid h-8 w-8 place-items-center rounded-lg bg-brand-600 text-white">
                <Sparkles className="h-4 w-4" />
              </div>
              <div className="min-w-0 flex-1">
                <p className="text-sm font-bold">Nirmol Assistant</p>
                <p className="text-[10px] text-muted">Grounded in your live data</p>
              </div>
            </div>

            <div ref={scrollRef} className="scroll-thin flex-1 space-y-3 overflow-y-auto p-4">
              {messages.map((m, i) => (
                <div
                  key={i}
                  className={cn("flex", m.role === "user" ? "justify-end" : "justify-start")}
                >
                  <div
                    className={cn(
                      "max-w-[85%] rounded-2xl px-3.5 py-2.5 text-xs leading-relaxed",
                      m.role === "user"
                        ? "rounded-br-md bg-brand-600 text-white"
                        : "rounded-bl-md surface-2",
                    )}
                  >
                    <p className="whitespace-pre-wrap">{m.text}</p>
                    {m.role === "assistant" && m.source && (
                      <div className="mt-1.5">
                        <AiBadge source={m.source} />
                      </div>
                    )}
                  </div>
                </div>
              ))}

              {busy && (
                <div className="flex justify-start">
                  <div className="flex items-center gap-2 rounded-2xl rounded-bl-md surface-2 px-3.5 py-2.5">
                    <Spinner className="h-3 w-3" />
                    <span className="text-xs text-muted">Thinking…</span>
                  </div>
                </div>
              )}

              {!busy && suggestions.length > 0 && (
                <div className="space-y-1.5 pt-1">
                  {suggestions.slice(0, 3).map((s) => (
                    <button
                      key={s}
                      onClick={() => send(s)}
                      className="block w-full rounded-xl border px-3 py-2 text-left text-[11px] text-muted transition hover:border-brand-400 hover:text-brand-700 dark:hover:text-brand-300"
                    >
                      {s}
                    </button>
                  ))}
                </div>
              )}
            </div>

            <form
              onSubmit={(e) => {
                e.preventDefault();
                send(input);
              }}
              className="flex items-center gap-2 border-t p-3"
            >
              <input
                value={input}
                onChange={(e) => setInput(e.target.value)}
                placeholder="Ask a question…"
                className="input py-2 text-xs"
                aria-label="Your question"
                disabled={busy}
              />
              <button
                type="submit"
                disabled={busy || !input.trim()}
                className="btn-primary shrink-0 px-3 py-2"
                aria-label="Send"
              >
                <Send className="h-3.5 w-3.5" />
              </button>
            </form>
          </motion.div>
        )}
      </AnimatePresence>
    </>
  );
}
