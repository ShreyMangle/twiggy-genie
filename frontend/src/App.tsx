import React, { useEffect, useRef, useState } from "react";
import {
  CloudSun,
  Flame,
  LogOut,
  MessageSquarePlus,
  Mic,
  MicOff,
  Send,
  ShieldCheck,
  Sparkles,
  Terminal,
  Volume2,
  VolumeX,
} from "lucide-react";
import { api, apiUrl, CartData, ChatMessage, ContextPrefs, OrderData, streamChatTurn, ToolTrace, UserProfile } from "./api";
import { AuthModal } from "./components/AuthModal";
import { GroupOrderPage } from "./components/GroupOrderPage";
import { ProfileAndMCPModal } from "./components/ProfileAndMCPModal";
import { RightPanel } from "./components/RightPanel";
import { ToolTraceList } from "./components/ToolTraceList";

interface SpeechRecLike {
  lang: string;
  interimResults: boolean;
  onresult: ((ev: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void) | null;
  onend: (() => void) | null;
  onerror: (() => void) | null;
  start: () => void;
  stop: () => void;
}

const QUICK_PROMPTS = [
  "Order something spicy under ₹300 that arrives in 30 minutes, no peanuts",
  "Kuch light aur jain lunch suggest karo under ₹300",
  "Your usual?",
  "Track my latest order",
];

function renderRichText(text: string): React.ReactNode {
  const parts = text.split(/(\*\*[^*]+\*\*|`[^`]+`)/g);
  return parts.map((part, idx) => {
    if (part.startsWith("**") && part.endsWith("**") && part.length > 4) {
      return (
        <strong key={idx} className="font-semibold text-stone-950">
          {part.slice(2, -2)}
        </strong>
      );
    }
    if (part.startsWith("`") && part.endsWith("`") && part.length > 2) {
      return (
        <code key={idx} className="font-mono text-xs bg-stone-200/70 px-1 py-0.5 rounded">
          {part.slice(1, -1)}
        </code>
      );
    }
    return <React.Fragment key={idx}>{part}</React.Fragment>;
  });
}

export function App() {
  const urlParams = new URLSearchParams(window.location.search);
  const pathGroupMatch = window.location.pathname.match(/^\/group\/([^/]+)$/);
  const groupParam = urlParams.get("group") || (pathGroupMatch ? pathGroupMatch[1] : null);

  if (groupParam) {
    return <GroupOrderPage groupId={groupParam} />;
  }

  return <GenieWorkspace />;
}

function GenieWorkspace() {
  const [token, setToken] = useState<string | null>(() => localStorage.getItem("twiggy_token"));
  const [user, setUser] = useState<UserProfile | null>(null);
  const [cart, setCart] = useState<CartData | null>(null);
  const [orders, setOrders] = useState<OrderData[]>([]);
  const [prefsCtx, setPrefsCtx] = useState<ContextPrefs | null>(null);

  const [sessionId, setSessionId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState("");
  const [streaming, setStreaming] = useState(false);
  const [showProfileModal, setShowProfileModal] = useState(false);
  const [profileModalTab, setProfileModalTab] = useState<"profile" | "mcp">("profile");

  const [listening, setListening] = useState(false);
  const [ttsEnabled, setTtsEnabled] = useState(false);
  const recognitionRef = useRef<SpeechRecLike | null>(null);
  const bottomRef = useRef<HTMLDivElement | null>(null);

  const refreshSidebarData = async (tok: string) => {
    try {
      const [c, o, p] = await Promise.all([
        api.getCart(tok),
        api.listOrders(tok),
        api.getPreferences(tok),
      ]);
      setCart(c);
      setOrders(o.orders);
      setPrefsCtx(p);
    } catch {
      // Ignore transient refresh failure
    }
  };

  useEffect(() => {
    if (!token) return;
    api
      .me(token)
      .then((res) => {
        setUser(res.user);
        refreshSidebarData(token);
      })
      .catch(() => {
        localStorage.removeItem("twiggy_token");
        setToken(null);
        setUser(null);
      });
  }, [token]);

  // Live SSE Order Tracking pushed straight into the chat & order panel (G3)
  useEffect(() => {
    if (!token || !user) return;
    const es = new EventSource(apiUrl(`/api/orders/stream?token=${encodeURIComponent(token)}`));
    es.addEventListener("order_status", (e: MessageEvent) => {
      try {
        const evt = JSON.parse(e.data);
        refreshSidebarData(token);
        setMessages((prev) => [
          ...prev,
          {
            id: `ord-${Date.now()}-${Math.random()}`,
            role: "system_order",
            content: `${evt.order_id} (${evt.restaurant_name || "Order"}): ${evt.status.replace(/_/g, " ")} — ${evt.note}`,
            order_event: evt,
          },
        ]);
      } catch {
        // Ignore malformed SSE event
      }
    });
    return () => es.close();
  }, [token, user?.id]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, streaming]);

  const speak = (text: string) => {
    if (!ttsEnabled || !("speechSynthesis" in window)) return;
    window.speechSynthesis.cancel();
    const utter = new SpeechSynthesisUtterance(text.replace(/[*_`#]/g, ""));
    utter.lang = "en-IN";
    window.speechSynthesis.speak(utter);
  };

  const toggleVoiceInput = () => {
    const Win = window as unknown as {
      SpeechRecognition?: new () => SpeechRecLike;
      webkitSpeechRecognition?: new () => SpeechRecLike;
    };
    const SR = Win.SpeechRecognition || Win.webkitSpeechRecognition;
    if (!SR) {
      alert("Speech recognition is not supported in this browser. Try Chrome or Edge.");
      return;
    }
    if (listening && recognitionRef.current) {
      recognitionRef.current.stop();
      setListening(false);
      return;
    }
    const rec = new SR();
    rec.lang = "en-IN";
    rec.interimResults = false;
    rec.onresult = (ev) => {
      const transcript = ev.results?.[0]?.[0]?.transcript || "";
      if (transcript) {
        setInput((prev) => (prev ? `${prev} ${transcript}` : transcript));
      }
    };
    rec.onend = () => setListening(false);
    rec.onerror = () => setListening(false);
    recognitionRef.current = rec;
    setListening(true);
    rec.start();
  };

  const sendMessage = async (textOverride?: string) => {
    const msgText = (textOverride ?? input).trim();
    if (!msgText || !token || streaming) return;
    if (!textOverride) setInput("");

    const userMsg: ChatMessage = { id: `u-${Date.now()}`, role: "user", content: msgText };
    const assistantId = `a-${Date.now()}`;
    const assistantMsg: ChatMessage = {
      id: assistantId,
      role: "assistant",
      content: "",
      tool_calls: [],
    };
    setMessages((prev) => [...prev, userMsg, assistantMsg]);
    setStreaming(true);

    try {
      await streamChatTurn(
        token,
        { message: msgText, session_id: sessionId },
        {
          onSession: (sid) => setSessionId(sid),
          onToolStart: (tool, args) => {
            setMessages((prev) =>
              prev.map((m) =>
                m.id === assistantId
                  ? {
                      ...m,
                      tool_calls: [...(m.tool_calls || []), { tool, args, status: "running" }],
                    }
                  : m
              )
            );
          },
          onToolResult: (trace: ToolTrace) => {
            setMessages((prev) =>
              prev.map((m) => {
                if (m.id !== assistantId) return m;
                const list = [...(m.tool_calls || [])];
                const idx = list.findIndex((t) => t.tool === trace.tool && t.status === "running");
                const doneTrace: ToolTrace = { ...trace, status: "done" };
                if (idx >= 0) list[idx] = doneTrace;
                else list.push(doneTrace);
                return { ...m, tool_calls: list };
              })
            );
          },
          onToken: (delta) => {
            setMessages((prev) =>
              prev.map((m) => (m.id === assistantId ? { ...m, content: m.content + delta } : m))
            );
          },
          onCartUpdated: (newCart) => setCart(newCart),
          onOrderUpdated: () => refreshSidebarData(token),
          onDone: (meta) => {
            setSessionId(meta.session_id);
            setCart(meta.cart);
            refreshSidebarData(token);
            setMessages((prev) =>
              prev.map((m) =>
                m.id === assistantId
                  ? {
                      ...m,
                      content: m.content || meta.text,
                      tool_calls: meta.tool_calls.map((t) => ({ ...t, status: "done" })),
                      latency_ms: meta.latency_ms,
                      cost_usd: meta.usage?.cost_usd,
                    }
                  : m
              )
            );
            if (meta.text) speak(meta.text);
          },
          onError: (errMsg) => {
            setMessages((prev) =>
              prev.map((m) => (m.id === assistantId ? { ...m, content: `Error: ${errMsg}` } : m))
            );
          },
        }
      );
    } catch (e) {
      setMessages((prev) =>
        prev.map((m) =>
          m.id === assistantId
            ? { ...m, content: `Error: ${e instanceof Error ? e.message : "Request failed"}` }
            : m
        )
      );
    } finally {
      setStreaming(false);
    }
  };

  if (!token || !user) {
    return (
      <AuthModal
        onSuccess={(tok, usr) => {
          localStorage.setItem("twiggy_token", tok);
          setToken(tok);
          setUser(usr);
        }}
      />
    );
  }

  const lastAssistant = [...messages].reverse().find((m) => m.role === "assistant");
  const awaitingConfirmation =
    !streaming &&
    cart &&
    !cart.empty &&
    lastAssistant?.tool_calls?.some((t) => t.tool === "preview_order" && !t.is_error) &&
    !lastAssistant?.tool_calls?.some((t) => t.tool === "place_order" && !t.is_error);

  return (
    <div className="min-h-screen bg-stone-50 flex flex-col">
      {/* Top Navbar */}
      <header className="sticky top-0 z-30 bg-white/95 backdrop-blur-md border-b border-stone-200 px-4 lg:px-8 py-3">
        <div className="max-w-7xl mx-auto flex items-center justify-between gap-3 flex-wrap">
          <div className="flex items-center gap-3">
            <div className="w-9 h-9 rounded-xl bg-gradient-to-br from-orange-500 to-amber-500 flex items-center justify-center text-white shadow-sm">
              <Flame className="w-5 h-5" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <span className="font-bold text-stone-900 tracking-tight">Twiggy Genie</span>
                <span className="text-[11px] font-mono bg-stone-100 text-stone-600 px-2 py-0.5 rounded-full">
                  MCP /mcp
                </span>
              </div>
              {prefsCtx && (
                <div className="text-[11px] text-stone-500 flex items-center gap-1.5">
                  <CloudSun className="w-3.5 h-3.5 text-amber-500" />
                  <span>
                    {user.city} • {prefsCtx.context.weather.temp_c}°C {prefsCtx.context.weather.condition} •{" "}
                    {prefsCtx.context.meal_slot}
                  </span>
                </div>
              )}
            </div>
          </div>

          <div className="flex items-center gap-2 flex-wrap">
            <button
              onClick={() => {
                setProfileModalTab("profile");
                setShowProfileModal(true);
              }}
              className="px-3 py-1.5 rounded-full bg-emerald-50 border border-emerald-200 text-emerald-800 text-xs font-semibold flex items-center gap-1.5 hover:bg-emerald-100 transition"
            >
              <ShieldCheck className="w-3.5 h-3.5 text-emerald-600" />
              <span className="uppercase">{user.diet}</span>
              {user.allergens.length > 0 && (
                <span className="text-red-700">• No {user.allergens.join(", ")}</span>
              )}
              <span className="text-stone-500">• ₹{user.default_budget}</span>
            </button>

            <button
              onClick={() => {
                setSessionId(null);
                setMessages([]);
              }}
              className="px-3 py-1.5 rounded-full bg-stone-100 hover:bg-stone-200 text-stone-700 text-xs font-medium flex items-center gap-1.5"
            >
              <MessageSquarePlus className="w-3.5 h-3.5" /> New Chat
            </button>

            <button
              onClick={() => {
                setProfileModalTab("mcp");
                setShowProfileModal(true);
              }}
              className="px-3 py-1.5 rounded-full bg-stone-900 text-white text-xs font-medium flex items-center gap-1.5 hover:bg-stone-800"
            >
              <Terminal className="w-3.5 h-3.5" /> MCP Config
            </button>

            <button
              onClick={() => {
                localStorage.removeItem("twiggy_token");
                setToken(null);
                setUser(null);
                setMessages([]);
                setSessionId(null);
              }}
              title="Log out"
              className="p-2 rounded-full hover:bg-stone-100 text-stone-500"
            >
              <LogOut className="w-4 h-4" />
            </button>
          </div>
        </div>
      </header>

      {/* Main Workspace */}
      <main className="flex-1 max-w-7xl w-full mx-auto px-4 lg:px-8 py-5 grid lg:grid-cols-12 gap-5 items-start">
        {/* Chat Column */}
        <section className="lg:col-span-8 bg-white rounded-3xl border border-stone-200/90 shadow-sm flex flex-col h-[calc(100vh-7.5rem)] min-h-[540px] overflow-hidden">
          <div className="flex-1 overflow-y-auto p-5 space-y-4">
            {messages.length === 0 && (
              <div className="py-10 text-center max-w-lg mx-auto space-y-4">
                <div className="w-12 h-12 rounded-2xl bg-orange-100 text-orange-600 flex items-center justify-center mx-auto">
                  <Sparkles className="w-6 h-6" />
                </div>
                <div>
                  <h2 className="text-lg font-bold text-stone-900">
                    Hey {user.name.split(" ")[0]}, what are you craving?
                  </h2>
                  <p className="text-xs text-stone-500 mt-1">
                    {prefsCtx?.context.weather.suggestion}. All orders enforce your{" "}
                    <b>{user.diet}</b> diet{user.allergens.length ? ` & zero ${user.allergens.join(", ")}` : ""} in code.
                  </p>
                </div>
                <div className="flex flex-wrap justify-center gap-2 pt-2">
                  {QUICK_PROMPTS.map((q) => (
                    <button
                      key={q}
                      onClick={() => sendMessage(q)}
                      className="px-3.5 py-2 rounded-2xl bg-stone-50 hover:bg-orange-50 border border-stone-200 hover:border-orange-200 text-xs font-medium text-stone-700 transition text-left"
                    >
                      {q}
                    </button>
                  ))}
                </div>
              </div>
            )}

            {messages.map((m) => {
              if (m.role === "system_order") {
                return (
                  <div key={m.id} className="flex justify-center">
                    <div className="px-3.5 py-1.5 rounded-full bg-emerald-50 border border-emerald-200 text-emerald-800 text-xs font-medium">
                      Live update • {m.content}
                    </div>
                  </div>
                );
              }
              if (m.role === "user") {
                return (
                  <div key={m.id} className="flex justify-end">
                    <div className="max-w-[80%] rounded-2xl rounded-tr-sm bg-stone-900 text-white px-4 py-2.5 text-sm shadow-xs">
                      {m.content}
                    </div>
                  </div>
                );
              }
              return (
                <div key={m.id} className="flex justify-start">
                  <div className="max-w-[92%] w-full space-y-1">
                    {m.tool_calls && m.tool_calls.length > 0 && <ToolTraceList traces={m.tool_calls} />}
                    <div className="rounded-2xl rounded-tl-sm bg-stone-100/80 border border-stone-200/70 px-4 py-3 text-sm text-stone-800 whitespace-pre-wrap leading-relaxed">
                      {m.content ? renderRichText(m.content) : streaming ? "Thinking..." : ""}
                    </div>
                    {m.latency_ms !== undefined && (
                      <div className="text-[10px] text-stone-400 font-mono pl-1">
                        {m.tool_calls?.length || 0} MCP calls • {m.latency_ms}ms
                        {m.cost_usd ? ` • $${m.cost_usd.toFixed(5)}` : ""}
                      </div>
                    )}
                  </div>
                </div>
              );
            })}
            <div ref={bottomRef} />
          </div>

          {awaitingConfirmation && (
            <div className="px-5 py-2.5 bg-orange-50 border-t border-orange-100 flex items-center justify-between gap-3">
              <span className="text-xs font-medium text-orange-900">
                Preview ready (₹{cart?.total}). Confirm to place?
              </span>
              <button
                onClick={() => sendMessage("yes")}
                className="px-4 py-1.5 rounded-xl bg-orange-500 hover:bg-orange-600 text-white text-xs font-bold shadow-xs"
              >
                Yes, Place Order
              </button>
            </div>
          )}

          {/* Composer */}
          <form
            onSubmit={(e) => {
              e.preventDefault();
              sendMessage();
            }}
            className="p-3.5 border-t border-stone-200 bg-white flex items-center gap-2"
          >
            <button
              type="button"
              onClick={toggleVoiceInput}
              title="Voice input"
              className={`p-2.5 rounded-xl border transition ${
                listening
                  ? "bg-red-50 border-red-300 text-red-600 animate-pulse"
                  : "border-stone-200 text-stone-500 hover:bg-stone-100"
              }`}
            >
              {listening ? <MicOff className="w-4 h-4" /> : <Mic className="w-4 h-4" />}
            </button>

            <button
              type="button"
              onClick={() => setTtsEnabled((v) => !v)}
              title="Toggle voice replies"
              className={`p-2.5 rounded-xl border transition ${
                ttsEnabled
                  ? "bg-orange-50 border-orange-200 text-orange-600"
                  : "border-stone-200 text-stone-500 hover:bg-stone-100"
              }`}
            >
              {ttsEnabled ? <Volume2 className="w-4 h-4" /> : <VolumeX className="w-4 h-4" />}
            </button>

            <input
              type="text"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              placeholder='Try "order something spicy under 300 in 30 mins" or "make it two"...'
              className="flex-1 px-4 py-2.5 rounded-xl border border-stone-200 text-sm focus:outline-none focus:ring-2 focus:ring-orange-400"
            />

            <button
              type="submit"
              disabled={streaming || !input.trim()}
              className="px-4 py-2.5 rounded-xl bg-orange-500 hover:bg-orange-600 text-white font-semibold text-sm flex items-center gap-1.5 disabled:opacity-50"
            >
              <Send className="w-4 h-4" />
              Send
            </button>
          </form>
        </section>

        {/* Right Sidebar */}
        <aside className="lg:col-span-4">
          <RightPanel
            token={token}
            city={user.city}
            cart={cart}
            orders={orders}
            onCartChange={setCart}
            onOrderChange={() => refreshSidebarData(token)}
            onQuickPrompt={(txt) => sendMessage(txt)}
          />
        </aside>
      </main>

      {showProfileModal && (
        <ProfileAndMCPModal
          token={token}
          user={user}
          initialTab={profileModalTab}
          onClose={() => setShowProfileModal(false)}
          onUpdated={(u) => {
            setUser(u);
            refreshSidebarData(token);
          }}
        />
      )}
    </div>
  );
}

export default App;
