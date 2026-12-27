import { useEffect, useRef, useState, type FormEvent } from "react";
import { streamChatTurn } from "../../lib/api";
import type { ChatMessage, SessionConstraints, ToolTrace } from "../../lib/types";

interface ChatPanelProps {
  token: string;
  onCartOrOrderChanged: () => void;
}

const SAMPLE_PROMPTS = [
  "Order something spicy under ₹300 that arrives in 30 minutes",
  "Bhai ek spicy veg dish bhej do, peanut mat dalna",
  "Make it two",
];

interface SpeechRecognitionAlternativeLike {
  transcript: string;
}

interface SpeechRecognitionResultLike {
  0: SpeechRecognitionAlternativeLike;
}

interface SpeechRecognitionEventLike {
  results: ArrayLike<SpeechRecognitionResultLike>;
}

interface SpeechRecognitionErrorEventLike {
  error: string;
}

interface SpeechRecognitionLike {
  lang: string;
  interimResults: boolean;
  continuous: boolean;
  onresult: ((event: SpeechRecognitionEventLike) => void) | null;
  onend: (() => void) | null;
  onerror: ((event: SpeechRecognitionErrorEventLike) => void) | null;
  start: () => void;
  stop: () => void;
}

type SpeechRecognitionCtor = new () => SpeechRecognitionLike;

function getSpeechRecognitionCtor(): SpeechRecognitionCtor | null {
  const win = window as unknown as {
    SpeechRecognition?: SpeechRecognitionCtor;
    webkitSpeechRecognition?: SpeechRecognitionCtor;
  };
  return win.SpeechRecognition ?? win.webkitSpeechRecognition ?? null;
}

export function ChatPanel({ token, onCartOrOrderChanged }: ChatPanelProps) {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState("");
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [constraints, setConstraints] = useState<SessionConstraints>({});
  const [awaitingConfirm, setAwaitingConfirm] = useState(false);
  const [awaitingHighValue, setAwaitingHighValue] = useState(false);
  const [streaming, setStreaming] = useState(false);
  const [listening, setListening] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const recognitionRef = useRef<SpeechRecognitionLike | null>(null);
  const speechCtor = getSpeechRecognitionCtor();

  useEffect(() => {
    return () => {
      recognitionRef.current?.stop();
    };
  }, []);

  const handleVoiceInput = () => {
    if (!speechCtor || streaming) return;
    if (listening) {
      recognitionRef.current?.stop();
      setListening(false);
      return;
    }

    setError(null);
    const rec = new speechCtor();
    rec.lang = "en-IN";
    rec.interimResults = true;
    rec.continuous = false;
    recognitionRef.current = rec;
    setListening(true);

    rec.onresult = (ev) => {
      const parts: string[] = [];
      for (let i = 0; i < ev.results.length; i += 1) {
        const text = ev.results[i]?.[0]?.transcript ?? "";
        if (text) parts.push(text);
      }
      const combined = parts.join(" ").trim();
      if (combined) {
        setInput(combined);
      }
    };
    rec.onerror = (ev) => {
      setListening(false);
      const code = ev.error;
      if (code === "not-allowed" || code === "service-not-allowed") {
        setError("Microphone permission was denied. Allow mic access in your browser.");
      } else if (code === "no-speech") {
        setError("No speech detected. Click the mic and speak clearly.");
      } else if (code !== "aborted") {
        setError(`Voice input error: ${code}`);
      }
    };
    rec.onend = () => {
      setListening(false);
      recognitionRef.current = null;
    };

    try {
      rec.start();
    } catch (err) {
      setListening(false);
      setError(err instanceof Error ? err.message : "Could not start voice input");
    }
  };

  const sendMessage = async (text: string) => {
    const trimmed = text.trim();
    if (!trimmed || streaming) return;

    setError(null);
    setStreaming(true);
    setInput("");

    const userMsg: ChatMessage = {
      id: `u_${Date.now()}`,
      role: "user",
      content: trimmed,
    };
    const assistantId = `a_${Date.now()}`;
    const assistantMsg: ChatMessage = {
      id: assistantId,
      role: "assistant",
      content: "",
      toolTraces: [],
    };
    setMessages((prev) => [...prev, userMsg, assistantMsg]);

    const traces: ToolTrace[] = [];

    try {
      await streamChatTurn(token, trimmed, sessionId, {
        onToolCall: (tool, args) => {
          traces.push({ tool, arguments: args, result: {}, status: "running" });
          setMessages((prev) =>
            prev.map((m) =>
              m.id === assistantId ? { ...m, toolTraces: [...traces] } : m
            )
          );
        },
        onToolResult: (tool, result) => {
          const idx = traces.findIndex(
            (t) => t.tool === tool && t.status === "running"
          );
          const hasError = "error" in result;
          if (idx !== -1) {
            traces[idx] = {
              ...traces[idx],
              result,
              status: hasError ? "error" : "done",
            };
          } else {
            traces.push({
              tool,
              arguments: {},
              result,
              status: hasError ? "error" : "done",
            });
          }
          setMessages((prev) =>
            prev.map((m) =>
              m.id === assistantId ? { ...m, toolTraces: [...traces] } : m
            )
          );
          if (
            ["add_to_cart", "preview_order", "place_order", "cancel_order"].includes(
              tool
            )
          ) {
            onCartOrOrderChanged();
          }
        },
        onMessage: (replyText) => {
          setMessages((prev) =>
            prev.map((m) =>
              m.id === assistantId ? { ...m, content: replyText } : m
            )
          );
        },
        onDone: (done) => {
          setSessionId(done.session_id);
          setConstraints(done.session_constraints);
          setAwaitingConfirm(done.awaiting_confirmation);
          setAwaitingHighValue(done.awaiting_high_value_confirmation);
          onCartOrOrderChanged();
        },
        onError: (detail) => {
          setError(detail);
        },
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to reach Genie");
    } finally {
      setStreaming(false);
    }
  };

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    void sendMessage(input);
  };

  return (
    <section className="flex flex-col h-[calc(100vh-8rem)] rounded-2xl border border-slate-800 bg-slate-900/70 overflow-hidden">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 px-4 py-3">
        <div>
          <h2 className="text-sm font-semibold text-white">Genie Ordering Chat</h2>
          <p className="text-xs text-slate-400">
            Streaming MCP tool calls · policy-enforced in Python
          </p>
        </div>
        <div className="flex flex-wrap gap-1.5">
          {constraints.diet && (
            <span className="rounded-full bg-emerald-500/15 border border-emerald-500/30 px-2.5 py-0.5 text-xs text-emerald-300">
              diet: {constraints.diet}
            </span>
          )}
          {constraints.allergens?.map((a) => (
            <span
              key={a}
              className="rounded-full bg-rose-500/15 border border-rose-500/30 px-2.5 py-0.5 text-xs text-rose-300"
            >
              no {a}
            </span>
          ))}
          {constraints.max_budget && (
            <span className="rounded-full bg-amber-500/15 border border-amber-500/30 px-2.5 py-0.5 text-xs text-amber-300">
              ≤ ₹{constraints.max_budget}
            </span>
          )}
        </div>
      </div>

      <div className="flex-1 overflow-y-auto p-4 space-y-4">
        {messages.length === 0 && (
          <div className="rounded-xl border border-dashed border-slate-800 p-5 text-center">
            <p className="text-sm text-slate-300">
              Ask Genie to find dishes, edit your cart, or place an order.
            </p>
            <div className="mt-3 flex flex-wrap justify-center gap-2">
              {SAMPLE_PROMPTS.map((p) => (
                <button
                  key={p}
                  type="button"
                  onClick={() => void sendMessage(p)}
                  className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-slate-300 hover:border-emerald-500/60"
                >
                  “{p}”
                </button>
              ))}
            </div>
          </div>
        )}

        {messages.map((m) => (
          <div
            key={m.id}
            className={`flex flex-col ${
              m.role === "user" ? "items-end" : "items-start"
            }`}
          >
            {m.toolTraces && m.toolTraces.length > 0 && (
              <div className="mb-2 w-full max-w-xl space-y-1.5">
                {m.toolTraces.map((trace, idx) => (
                  <details
                    key={`${trace.tool}-${idx}`}
                    className={`rounded-lg border px-3 py-2 text-xs ${
                      trace.status === "error"
                        ? "border-rose-500/40 bg-rose-950/30 text-rose-200"
                        : "border-slate-800 bg-slate-950/80 text-slate-300"
                    }`}
                  >
                    <summary className="cursor-pointer font-mono flex items-center justify-between">
                      <span>
                        {trace.status === "running"
                          ? "⏳"
                          : trace.status === "error"
                            ? "⛔"
                            : "✓"}{" "}
                        {trace.tool}({JSON.stringify(trace.arguments)})
                      </span>
                    </summary>
                    <pre className="mt-2 max-h-40 overflow-auto text-[11px] text-slate-400">
                      {JSON.stringify(trace.result, null, 2)}
                    </pre>
                  </details>
                ))}
              </div>
            )}

            <div
              className={`max-w-xl rounded-2xl px-4 py-2.5 text-sm whitespace-pre-wrap ${
                m.role === "user"
                  ? "bg-emerald-500 text-slate-950 font-medium"
                  : "bg-slate-800 text-slate-100"
              }`}
            >
              {m.content || (streaming ? "Thinking..." : "")}
            </div>
          </div>
        ))}
      </div>

      {error && (
        <div className="mx-4 mb-2 rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-xs text-rose-300">
          {error}
        </div>
      )}

      {awaitingConfirm && (
        <div className="mx-4 mb-2 flex items-center justify-between rounded-xl border border-emerald-500/40 bg-emerald-500/10 px-4 py-2.5">
          <span className="text-xs font-medium text-emerald-200">
            {awaitingHighValue
              ? "Order exceeds ₹2,000 — extra confirmation required."
              : "Order preview ready — confirm to place."}
          </span>
          <button
            type="button"
            disabled={streaming}
            onClick={() => void sendMessage("yes")}
            className="rounded-lg bg-emerald-500 px-3 py-1.5 text-xs font-semibold text-slate-950 hover:bg-emerald-400 disabled:opacity-50"
          >
            Yes, place order
          </button>
        </div>
      )}

      <form
        onSubmit={handleSubmit}
        className="flex gap-2 border-t border-slate-800 bg-slate-950/60 p-3"
      >
        <input
          type="text"
          value={input}
          disabled={streaming}
          onChange={(e) => setInput(e.target.value)}
          placeholder="Message Genie (English or Hinglish)..."
          className="flex-1 rounded-xl border border-slate-700 bg-slate-950 px-3.5 py-2 text-sm text-white focus:border-emerald-500 focus:outline-none disabled:opacity-50"
        />
        {speechCtor && (
          <button
            type="button"
            disabled={streaming}
            onClick={handleVoiceInput}
            title="Voice input"
            className={`rounded-xl border px-3 py-2 text-xs font-medium ${
              listening
                ? "border-rose-500 bg-rose-500/20 text-rose-200"
                : "border-slate-700 bg-slate-950 text-slate-300 hover:border-slate-500"
            }`}
          >
            {listening ? "Listening..." : "🎙️"}
          </button>
        )}
        <button
          type="submit"
          disabled={streaming || !input.trim()}
          className="rounded-xl bg-emerald-500 px-4 py-2 text-sm font-semibold text-slate-950 hover:bg-emerald-400 disabled:opacity-50"
        >
          {streaming ? "..." : "Send"}
        </button>
      </form>
    </section>
  );
}
