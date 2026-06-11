"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  CheckCircle2,
  CreditCard,
  ExternalLink,
  Loader2,
  Mic,
  MicOff,
  Radio,
  ShoppingCart,
  Utensils,
  Wifi,
  WifiOff,
  Volume2,
  X,
} from "lucide-react";
import {
  useAudioStream,
  StreamTranscript,
  AiResponseData,
} from "../../hooks/use-audio-stream";
import { AnimatePresence, motion } from "framer-motion";

// ─── Types ────────────────────────────────────────────────────────────────────

type ConversationMessage = {
  role: "user" | "assistant" | "system";
  content: string;
  timestamp?: number;
};

type MenuItem = {
  id: number;
  name: string;
  price: number;
  description?: string;
  category: string;
  image_url?: string;
  popular?: boolean;
  spicy?: boolean;
  available?: boolean;
};

type OrderItem = {
  id: number;
  name: string;
  price: number;
  quantity: number;
  category?: string;
  image_url?: string;
};

type SessionData = {
  session_id: string;
  conversation_history: ConversationMessage[];
  current_order: { items: OrderItem[]; total: number };
  order_version?: number;
  last_activity?: string;
};

type MenuData = { [category: string]: MenuItem[] };
type SupportedLanguage = "english" | "hindi" | "marathi";

type PaymentRequest = {
  payment_id?: string;
  provider?: string;
  status?: string;
  amount?: number;
  currency?: string;
  checkout_url?: string | null;
  qr_code_url?: string | null;
  qr_payload?: string | null;
  [key: string]: any;
};

// ─── Sub-components ──────────────────────────────────────────────────────────

function StatusDot({ active, label }: { active: boolean; label: string }) {
  return (
    <div className="flex items-center gap-1.5">
      <span
        className={`w-2 h-2 rounded-full ${active ? "bg-emerald-400" : "bg-zinc-500"}`}
      />
      <span className="text-xs text-zinc-400 font-mono">{label}</span>
    </div>
  );
}


function buildFoodFallbackDataUri(label: string) {
  const normalized = (label || "food").replace(/[^a-zA-Z0-9 ]/g, "").toUpperCase();
  const shortLabel = normalized.slice(0, 14) || "FOOD";
  const svg = `
    <svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 320 220'>
      <defs>
        <linearGradient id='g' x1='0' y1='0' x2='1' y2='1'>
          <stop offset='0%' stop-color='#27272a' />
          <stop offset='100%' stop-color='#18181b' />
        </linearGradient>
      </defs>
      <rect width='320' height='220' fill='url(#g)' />
      <circle cx='258' cy='48' r='52' fill='#f97316' opacity='0.22' />
      <circle cx='52' cy='192' r='62' fill='#fb923c' opacity='0.18' />
      <text x='50%' y='52%' dominant-baseline='middle' text-anchor='middle'
            fill='#f4f4f5' font-family='Arial, sans-serif' font-size='22' font-weight='700'>
        ${shortLabel}
      </text>
    </svg>
  `;
  return `data:image/svg+xml;utf8,${encodeURIComponent(svg)}`;
}

// ─── Main Page ────────────────────────────────────────────────────────────────

export default function OrderPage() {
  const [baseUrl] = useState<string>(
    process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8000",
  );
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [session, setSession] = useState<SessionData | null>(null);
  const [currentOrder, setCurrentOrder] = useState<{
    items: OrderItem[];
    total: number;
  }>({ items: [], total: 0 });

  const [menuLoading, setMenuLoading] = useState(true);
  const [mounted, setMounted] = useState(false);
  const [activeCategory, setActiveCategory] = useState<string>("all");
  const [selectedLanguage, setSelectedLanguage] =
    useState<SupportedLanguage>("english");
  const [menuData, setMenuData] = useState<MenuData>({});
  const [transcriptHistory, setTranscriptHistory] = useState<
    ConversationMessage[]
  >([]);
  const [paymentStatus, setPaymentStatus] = useState<
    "idle" | "processing" | "paid"
  >("idle");
  const [paymentRequest, setPaymentRequest] = useState<PaymentRequest | null>(null);
  const [paymentPopupOpen, setPaymentPopupOpen] = useState(false);
  const [paymentError, setPaymentError] = useState<string | null>(null);
  const [pendingFreshSessionStart, setPendingFreshSessionStart] = useState(false);
  const [orderRef, setOrderRef] = useState<string | null>(null);
  const [wakeWordListening, setWakeWordListening] = useState(false);
  const [suggestedItems, setSuggestedItems] = useState<MenuItem[]>([]);
  const [suggestionLabel, setSuggestionLabel] = useState<string>("");
  const [clock, setClock] = useState("");

  const pollTimerRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const transcriptEndRef = useRef<HTMLDivElement>(null);
  const wakeRecognitionRef = useRef<any>(null);
  const lastOrderVersionRef = useRef<number>(0);  // Track order version to prevent duplicate updates

  // Clock
  useEffect(() => {
    const update = () =>
      setClock(
        new Date().toLocaleTimeString("en-US", {
          hour: "2-digit",
          minute: "2-digit",
          hour12: true,
        }),
      );
    update();
    const t = setInterval(update, 1000);
    return () => clearInterval(t);
  }, []);

  // Mount
  useEffect(() => {
    setMounted(true);
    try {
      localStorage.removeItem("qs_session_id");
    } catch {}
    setSessionId(null);
    setSession(null);
  }, []);

  // Fetch menu
  useEffect(() => {
    if (!mounted) return;
    const fetchMenu = async () => {
      try {
        setMenuLoading(true);
        const res = await fetch(`${baseUrl}/api/menu`);
        if (res.ok) {
          const data = await res.json();
          setMenuData(data.menu || {});
        }
      } catch (e) {
        console.error("Failed to fetch menu:", e);
      } finally {
        setMenuLoading(false);
      }
    };
    fetchMenu();
  }, [mounted, baseUrl]);

  // Fetch session
  const fetchSession = useCallback(
    async (sid: string) => {
      if (!sid) { setSession(null); return; }
      try {
        const res = await fetch(`${baseUrl}/api/session/${sid}?t=${Date.now()}`);
        if (!res.ok) {
          if (res.status === 404) {
            setSession(null);
            setSessionId(null);
            try { localStorage.removeItem("qs_session_id"); } catch {}
          }
          return;
        }
        const data = await res.json();
        if (data.success && data.session) {
          setSession(data.session as SessionData);
          if (data.session.conversation_history)
            setTranscriptHistory(data.session.conversation_history);
        }
      } catch (e) {
        console.error("Failed to fetch session:", e);
      }
    },
    [baseUrl],
  );

  useEffect(() => {
    if (!mounted || !sessionId) return;
    fetchSession(sessionId);
    return () => { if (pollTimerRef.current) clearInterval(pollTimerRef.current); };
  }, [mounted, sessionId, fetchSession]);

  // Price parser
  const parsePriceValue = useCallback(
    (raw: unknown, itemName?: string): number => {
      if (typeof raw === "number" && Number.isFinite(raw)) return raw;
      if (raw && typeof raw === "object" && "$numberDecimal" in (raw as any)) {
        const v = Number((raw as any)["$numberDecimal"]);
        if (Number.isFinite(v)) return v;
      }
      if (typeof raw === "string") {
        const n = raw.trim().toLowerCase();
        if (!n.includes("xxx")) {
          const p = Number(n.replace(/[^0-9.-]/g, ""));
          if (Number.isFinite(p)) return p;
        }
      }
      if (itemName) {
        const found = Object.values(menuData)
          .flat()
          .find((m) => m.name.toLowerCase() === itemName.toLowerCase());
        if (found && Number.isFinite(found.price)) return found.price;
      }
      return 0;
    },
    [menuData],
  );

  const resolveImageUrl = useCallback(
    (rawItem: any, itemName?: string): string | undefined => {
      const direct =
        typeof rawItem?.image_url === "string"
          ? rawItem.image_url.trim()
          : "";
      if (direct) return direct;

      const allItems = Object.values(menuData).flat();
      const rawId = Number(rawItem?.id);
      if (Number.isFinite(rawId)) {
        const byId = allItems.find((m) => m.id === rawId);
        if (byId?.image_url) return byId.image_url;
      }

      if (itemName) {
        const byName = allItems.find(
          (m) => m.name.toLowerCase() === itemName.toLowerCase(),
        );
        if (byName?.image_url) return byName.image_url;
      }

      return undefined;
    },
    [menuData],
  );

  // Map raw items
  const mapItems = useCallback(
    (rawItems: any[]): OrderItem[] =>
      rawItems.map((item, idx) => {
        const name = item.name || `Item ${idx + 1}`;
        return {
          id: item.id ?? idx + 1,
          name,
          price: parsePriceValue(item.price, name),
          quantity: Math.max(1, Number(item.quantity) || 1),
          category: item.category,
          image_url: resolveImageUrl(item, name),
        };
      }),
    [parsePriceValue, resolveImageUrl],
  );

  // Stream callbacks
  const handleSessionCreated = useCallback(
    (sid: string) => {
      if (sid && sid !== sessionId) {
        setSessionId(sid);
        try { localStorage.setItem("qs_session_id", sid); } catch {}
      }
    },
    [sessionId],
  );

  const handleStreamTranscript = useCallback((data: StreamTranscript) => {
    if (paymentPopupOpen) return;
    if (!data.text) return;
    setTranscriptHistory((prev) => [
      ...prev,
      { role: "user", content: data.text, timestamp: Date.now() },
    ]);
  }, [paymentPopupOpen]);

  const openPaymentSheet = useCallback((payment: PaymentRequest) => {
    if (!payment) return;
    if (!paymentPopupOpen || payment.payment_id !== paymentRequest?.payment_id) {
      setPaymentRequest(payment);
      setPaymentPopupOpen(true);
    }
    setPaymentStatus("idle");
    setPaymentError(null);
  }, [paymentPopupOpen, paymentRequest?.payment_id]);

  const ensurePaymentSheet = useCallback(
    async (sid: string, incoming?: PaymentRequest | null) => {
      if (!sid) return;

      const incomingStatus = String(incoming?.status || "").toLowerCase();
      if (incoming && ["pending", "created"].includes(incomingStatus)) {
        openPaymentSheet(incoming);
        return;
      }

      try {
        const sessionRes = await fetch(`${baseUrl}/api/payment/session/${sid}?t=${Date.now()}`);
        if (sessionRes.ok) {
          const sessionData = await sessionRes.json();
          const sessionPayment = sessionData?.payment as PaymentRequest | undefined;
          const status = String(sessionPayment?.status || "").toLowerCase();
          if (sessionPayment && ["pending", "created"].includes(status)) {
            openPaymentSheet(sessionPayment);
            return;
          }
        }

        const createRes = await fetch(`${baseUrl}/api/payment/create/${sid}`, {
          method: "POST",
        });
        if (createRes.ok) {
          const createData = await createRes.json();
          const createdPayment = createData?.payment as PaymentRequest | undefined;
          const status = String(createdPayment?.status || "").toLowerCase();
          if (createdPayment && ["pending", "created"].includes(status)) {
            openPaymentSheet(createdPayment);
          }
        }
      } catch (err) {
        console.error("Failed to ensure payment modal:", err);
      }
    },
    [baseUrl, openPaymentSheet],
  );

  const handleStreamOrderUpdate = useCallback(
    (data: AiResponseData) => {
      if (paymentPopupOpen && !(data as any).payment) {
        return;
      }

      // Add transcript to history if present
      if (data.text?.trim()) {
        setTranscriptHistory((prev) => [
          ...prev,
          { role: "assistant", content: data.text!, timestamp: Date.now() },
        ]);
      }

      const payment = (data as any).payment as PaymentRequest | undefined;
      const sid = (data as any).session_id || sessionId;
      const assistantText = String(data.text || "").toLowerCase();
      const paymentHintInText =
        assistantText.includes("payment window") ||
        assistantText.includes("complete payment") ||
        assistantText.includes("ready to pay");

      if (sid && (payment || paymentHintInText)) {
        void ensurePaymentSheet(sid, payment || null);
      }

      // Extract order version to prevent duplicate updates
      const orderVersion = (data as any).order?.order_version ?? (data as any).order_version;
      if (typeof orderVersion === 'number' && orderVersion > 0) {
        // Skip if we've already processed this version
        if (orderVersion <= lastOrderVersionRef.current) {
          console.log(`Skipping duplicate order update (version ${orderVersion} <= ${lastOrderVersionRef.current})`);
          return;
        }
        lastOrderVersionRef.current = orderVersion;
      }

      const rawItems = Array.isArray(data.orderItems)
        ? data.orderItems
        : Array.isArray((data as any).order?.items)
          ? (data as any).order.items
          : null;

      if (rawItems) {
        const mappedItems = mapItems(rawItems);
        const computedTotal = mappedItems.reduce(
          (s, i) => s + i.price * i.quantity, 0,
        );
        const resolvedTotal =
          typeof data.total === "number" && Number.isFinite(data.total)
            ? data.total
            : typeof (data as any).order?.total === "number" &&
                Number.isFinite((data as any).order?.total)
              ? (data as any).order.total
              : computedTotal;

        setCurrentOrder({ items: mappedItems, total: resolvedTotal });
        setSession((prev) => ({
          ...(prev || {
            session_id: sessionId || "",
            conversation_history: [],
            current_order: { items: [], total: 0 },
          }),
          current_order: { items: mappedItems, total: resolvedTotal },
          order_version: orderVersion,
        }) as SessionData);

        if (mappedItems.length === 0) {
          if (sid) fetchSession(sid);
        }
      } else {
        if (sid) fetchSession(sid);
      }
    },
    [sessionId, fetchSession, mapItems, paymentPopupOpen, ensurePaymentSheet],
  );

  const handlePaymentRequired = useCallback((payload: any) => {
    const payment = (payload?.payment || payload) as PaymentRequest;
    const sid = String(payload?.session_id || sessionId || "");
    if (!sid) return;
    void ensurePaymentSheet(sid, payment || null);
  }, [ensurePaymentSheet, sessionId]);

  const handleStreamError = useCallback(
    (err: { message: string }) => console.error("Stream error:", err.message),
    [],
  );

  // Sync session → currentOrder
  useEffect(() => {
    if (!session?.current_order) return;
    const items = Array.isArray(session.current_order.items)
      ? session.current_order.items : [];
    const mapped = mapItems(items);
    const computed = mapped.reduce((s, i) => s + i.price * i.quantity, 0);
    setCurrentOrder({
      items: mapped,
      total: Number.isFinite(session.current_order.total)
        ? session.current_order.total
        : computed,
    });
  }, [session, mapItems]);

  // Audio stream
  const {
    status,
    isStreaming,
    vad,
    partialTranscript,
    finalTranscripts,
    aiResponse,
    error,
    isTtsPlaying,
    startStreaming,
    stopStreaming,
  } = useAudioStream({
    sessionId,
    language: selectedLanguage,
    onTranscript: handleStreamTranscript,
    onAiResponse: handleStreamOrderUpdate,
    onOrderUpdate: handleStreamOrderUpdate,
    onPaymentRequired: handlePaymentRequired,
    onError: handleStreamError,
    onSessionCreated: handleSessionCreated,
  });

  // Wake word
  useEffect(() => {
    if (!mounted) return;
    if (paymentPopupOpen) {
      if (wakeRecognitionRef.current) {
        try { wakeRecognitionRef.current.stop(); } catch {}
        wakeRecognitionRef.current = null;
      }
      setWakeWordListening(false);
      return;
    }
    if (isStreaming) {
      if (wakeRecognitionRef.current) {
        try { wakeRecognitionRef.current.stop(); } catch {}
        wakeRecognitionRef.current = null;
        setWakeWordListening(false);
      }
      return;
    }
    const SR =
      (window as any).webkitSpeechRecognition ||
      (window as any).SpeechRecognition;
    if (!SR) return;

    const rec = new SR();
    rec.continuous = true;
    rec.interimResults = true;
    rec.lang = { english: "en-US", hindi: "hi-IN", marathi: "mr-IN" }[selectedLanguage];
    rec.onstart = () => setWakeWordListening(true);
    rec.onresult = (e: any) => {
      for (let i = e.resultIndex; i < e.results.length; i++) {
        const t = e.results[i][0].transcript.toLowerCase().trim();
        if (["hello", "hey", "hi there", "hey there"].some((w) => t.includes(w))) {
          try { rec.stop(); } catch {}
          wakeRecognitionRef.current = null;
          setWakeWordListening(false);
          setTimeout(() => startStreaming(), 300);
          return;
        }
      }
    };
    rec.onerror = (e: any) => {
      if (e.error !== "no-speech" && e.error !== "aborted")
        console.log("Wake word error:", e.error);
    };
    rec.onend = () => {
      setWakeWordListening(false);
      if (!isStreaming && wakeRecognitionRef.current === rec)
        setTimeout(() => { if (wakeRecognitionRef.current === rec) rec.start(); }, 500);
    };
    wakeRecognitionRef.current = rec;
    try { rec.start(); } catch {}
    return () => {
      if (wakeRecognitionRef.current) {
        try { wakeRecognitionRef.current.stop(); } catch {}
        wakeRecognitionRef.current = null;
        setWakeWordListening(false);
      }
    };
  }, [mounted, isStreaming, startStreaming, selectedLanguage, paymentPopupOpen]);

  // Hard mic lock while payment sheet is active
  useEffect(() => {
    if (!paymentPopupOpen) return;
    if (isStreaming) {
      stopStreaming();
    }
  }, [paymentPopupOpen, isStreaming, stopStreaming]);

  // Derived state
  const orderItems = useMemo(() => currentOrder.items, [currentOrder]);
  const orderTotal = useMemo(() => currentOrder.total || 0, [currentOrder]);
  const subtotal = orderTotal;
  const tax = subtotal * 0.08;
  const grandTotal = subtotal + tax;

  const categories = useMemo(
    () => ["all", ...Object.keys(menuData)],
    [menuData],
  );
  const filteredMenuItems = useMemo(
    () =>
      activeCategory === "all"
        ? Object.values(menuData).flat()
        : menuData[activeCategory] || [],
    [menuData, activeCategory],
  );

  // Suggestions
  useEffect(() => {
    if (!orderItems.length) { setSuggestedItems([]); setSuggestionLabel(""); return; }
    const all = Object.values(menuData).flat();
    if (!all.length) return;
    const cats = new Set<string>();
    orderItems.forEach((item) => {
      if (item.category) cats.add(item.category);
      const found = all.find(
        (m) => m.name.toLowerCase() === item.name.toLowerCase(),
      );
      if (found) cats.add(found.category);
    });
    let suggested: MenuItem[] = [];
    cats.forEach((cat) => {
      const sorted = [...(menuData[cat] || [])].sort(
        (a, b) => (b.popular ? 1 : 0) - (a.popular ? 1 : 0),
      );
      suggested.push(...sorted.slice(0, 3));
    });
    const seen = new Set<number>();
    suggested = suggested.filter((i) => !seen.has(i.id) && seen.add(i.id));
    setSuggestedItems(suggested);
    setSuggestionLabel("Based on your order");
  }, [orderItems, menuData]);

  const displayMenuItems = useMemo(() => {
    if (suggestedItems.length) return suggestedItems;
    const all = Object.values(menuData).flat();
    const pop = all.filter((i) => i.popular);
    return pop.length >= 3 ? pop.slice(0, 6) : all.slice(0, 6);
  }, [suggestedItems, menuData]);

  const menuSectionTitle = useMemo(
    () => suggestionLabel || (suggestedItems.length ? "Suggested" : "Menu"),
    [suggestionLabel, suggestedItems],
  );

  // Auto-scroll transcript
  useEffect(() => {
    transcriptEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [transcriptHistory]);

  // Payment
  const handlePay = useCallback(() => {
    if (!paymentRequest) return;
    setPaymentStatus("processing");
    setPaymentError(null);

    if (paymentRequest.checkout_url) {
      window.open(paymentRequest.checkout_url, "_blank", "noopener,noreferrer");
    }

    // Payment completion is confirmed by backend webhook/poll flow.
    setTimeout(() => setPaymentStatus("idle"), 300);
  }, [paymentRequest]);

  const beginNextOrderSession = useCallback(() => {
    const previousSessionId = sessionId;

    if (isStreaming) {
      stopStreaming();
    }

    if (previousSessionId) {
      void fetch(`${baseUrl}/api/session/${previousSessionId}`, {
        method: "DELETE",
      }).catch((err) => {
        console.warn("Unable to end previous session cleanly:", err);
      });
    }

    setPaymentStatus("idle");
    setPaymentRequest(null);
    setPaymentPopupOpen(false);
    setPaymentError(null);
    setOrderRef(null);

    setSessionId(null);
    setSession(null);
    setCurrentOrder({ items: [], total: 0 });
    lastOrderVersionRef.current = 0;

    try {
      localStorage.removeItem("qs_session_id");
    } catch {}

    setTranscriptHistory([]);
    setPendingFreshSessionStart(true);
  }, [baseUrl, isStreaming, sessionId, stopStreaming]);

  useEffect(() => {
    if (!pendingFreshSessionStart) return;
    if (sessionId !== null) return;

    const timer = setTimeout(() => {
      setPendingFreshSessionStart(false);
      startStreaming();
    }, 450);

    return () => clearTimeout(timer);
  }, [pendingFreshSessionStart, sessionId, startStreaming]);

  const handleMockPaymentConfirm = useCallback(async () => {
    if (!sessionId) return;
    try {
      setPaymentStatus("processing");
      setPaymentError(null);

      const response = await fetch(`${baseUrl}/api/payment/mock-confirm/${sessionId}`, {
        method: "POST",
      });

      if (!response.ok) {
        const err = await response.text();
        throw new Error(err || "Payment confirmation failed");
      }

      const data = await response.json();
      setPaymentStatus("paid");
      setPaymentPopupOpen(false);
      setPaymentRequest(data.payment || paymentRequest);

      const orderId = data.order_id;
      if (orderId) {
        setOrderRef(String(orderId));
      } else {
        setOrderRef(`ORD-${sessionId.slice(-6).toUpperCase()}-${Date.now().toString().slice(-4)}`);
      }

      setTimeout(() => {
        beginNextOrderSession();
      }, 500);
    } catch (err) {
      console.error("Mock payment confirm failed:", err);
      setPaymentStatus("idle");
      setPaymentError(
        err instanceof Error ? err.message : "Unable to confirm payment right now."
      );
    }
  }, [baseUrl, paymentRequest, sessionId, beginNextOrderSession]);

  // Status label
  const statusLabel = {
    idle: "STANDBY",
    connecting: "CONNECTING",
    listening: "LISTENING",
    speaking: "VOICE INPUT",
    processing: "PROCESSING",
    error: "ERROR",
  }[status];

  const statusColor = {
    idle: "text-[#78716c]",
    connecting: "text-[#d97706]",
    listening: "text-[#15803d]",
    speaking: "text-[#15803d]",
    processing: "text-[#2563eb]",
    error: "text-[#dc2626]",
  }[status];

  // ─── Render ────────────────────────────────────────────────────────────────

  return (
    <div
      className="min-h-screen bg-[#f7f6f6] text-[#1a1c1c] lg:h-screen lg:overflow-hidden"
      style={{ fontFamily: "'Geist', 'DM Sans', sans-serif" }}
    >
      <div className="grid min-h-screen grid-cols-1 lg:h-full lg:min-h-0 lg:grid-cols-[360px_minmax(0,1fr)_320px]">
        <aside className="flex flex-col border-b border-[#ecebea] lg:h-full lg:min-h-0 lg:overflow-hidden lg:border-b-0 lg:border-r lg:border-[#ecebea]">
          {/* ── Zone 1: Controls — shrink-0, all dynamic content uses visibility toggling ── */}
          <div className="relative shrink-0 px-6 pb-4 pt-5 md:px-7 md:pt-6">
            <div className="mb-5 flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <div className="flex h-8 w-8 items-center justify-center rounded-xl bg-[#b60020] text-white">
                  <Utensils className="h-4 w-4" />
                </div>
                <div>
                  <p className="text-md font-bold tracking-[0.15em] text-[#242323]">Quickserve</p>
                  <p className="text-xs font-semibold text-[#1a1c1c]">{sessionId ? `SES-${sessionId.slice(-8).toUpperCase()}` : "New Session"}</p>
                </div>
              </div>
              <div className="flex items-center gap-2 rounded-full border border-[#ecebea] bg-white px-3 py-1.5 text-xs">
                <Radio className="h-3.5 w-3.5 text-[#b60020]" />
                <span className={`font-semibold ${statusColor}`}>{statusLabel}</span>
              </div>
            </div>
            <p className="text-center text-sm text-[#78716c]">
              Say &quot;Add a Zinger Box&quot; or &quot;Show me sides&quot;
            </p>

            {/* Mic button — always h-28/h-32, never shrinks */}
            <div className="mt-2 flex items-center justify-center">
              <button
                onClick={isStreaming ? stopStreaming : startStreaming}
                disabled={status === "connecting" || paymentPopupOpen}
                className="relative flex h-22 w-22 items-center justify-center rounded-full bg-gradient-to-br from-[#b60020] to-[#e4002b] shadow-[0_20px_60px_rgba(182,0,32,0.28)] transition-transform duration-200 hover:scale-[1.02] disabled:cursor-not-allowed disabled:opacity-50 md:h-25 md:w-25"
              >
                {isStreaming && status !== "processing" && (
                  <span className="absolute -inset-4 rounded-full bg-[#b60020]/20 animate-pulse" />
                )}
                {status === "connecting" || status === "processing" ? (
                  <Loader2 className="h-10 w-10 animate-spin text-white" />
                ) : isStreaming ? (
                  <Mic className="h-10 w-10 text-white" />
                ) : (
                  <MicOff className="h-10 w-10 text-white" />
                )}
              </button>
            </div>

            {/* Status labels — fixed 3-row height; AI Speaking always takes space via opacity */}
            <div className="mt-3 flex flex-col items-center gap-1 text-xs text-[#78716c]">
              <p className="h-[18px] leading-[18px]">{isStreaming ? "Speak your order, tap mic to pause" : "Tap mic to start"}</p>
              <span className="h-[16px] text-[11px] font-semibold uppercase tracking-[0.12em] text-[#a8a29e] leading-[16px]">{clock}</span>
              <div
                className={`h-[26px] inline-flex items-center gap-1.5 rounded-full bg-[#fff1f2] px-3 text-[#b60020] transition-opacity duration-200 ${
                  isTtsPlaying ? "opacity-100" : "pointer-events-none opacity-0"
                }`}
              >
                <Volume2 className="h-3.5 w-3.5 animate-pulse" />
                <span>AI Speaking</span>
              </div>
            </div>

            {/* Language select — fixed height */}
            <div className="flex items-center justify-center">
              <select
                value={selectedLanguage}
                onChange={(e) => setSelectedLanguage(e.target.value as SupportedLanguage)}
                disabled={isStreaming}
                className="rounded-full border border-[#e7e5e4] bg-white px-4 py-2 text-xs font-semibold uppercase tracking-[0.08em] text-[#44403c] outline-none transition disabled:opacity-50"
              >
                <option value="english">English</option>
                <option value="hindi">Hindi</option>
                <option value="marathi">Marathi</option>
              </select>
            </div>


            {/* Error — absolute overlay, zero impact on layout height */}
            {error && (
              <div className="absolute inset-x-6 top-full z-10 mt-1 rounded-2xl border border-[#fecaca] bg-[#fff1f2] px-4 py-3 text-xs text-[#b91c1c] shadow-lg">
                {error}
              </div>
            )}
          </div>

          {/* ── Zone 2: Transcript — fixed height, auto scrolls internally ── */}
          <div className="px-5 pb-3 pt-0 md:px-6 shrink-0">
            <div className="flex h-[200px] flex-col rounded-[28px] bg-[#f0eeee] px-5 pb-4 pt-4 shadow-inner">
              <div className="mb-3 flex shrink-0 items-center gap-2">
                <span className="h-2 w-2 rounded-full bg-[#b60020] animate-pulse" />
                <span className="text-xs font-extrabold uppercase tracking-[0.18em] text-[#b60020]">Live Chat</span>
              </div>
              
              <div className="flex flex-col gap-3 overflow-y-auto pr-2 [&::-webkit-scrollbar]:w-1.5 [&::-webkit-scrollbar-thumb]:rounded-full [&::-webkit-scrollbar-thumb]:bg-[#d6d3d1] hover:[&::-webkit-scrollbar-thumb]:bg-[#xa8a29e] [&::-webkit-scrollbar-track]:bg-transparent scroll-smooth mb-1">
                {transcriptHistory.length === 0 && !partialTranscript && finalTranscripts.length === 0 && (
                  <div className="flex flex-col items-center justify-center h-full opacity-50 space-y-3 mt-8">
                    <Mic className="w-8 h-8 text-[#78716c]" />
                    <p className="text-sm font-medium text-[#78716c] text-center">
                      Say <b>&quot;Add a Zinger Burger&quot;</b><br /> to get started
                    </p>
                  </div>
                )}
                
                {transcriptHistory.slice(-6).map((msg, i) => (
                  <div key={i} className={`flex w-full ${msg.role === "user" ? "justify-end" : "justify-start"}`}>
                    <div className={`max-w-[85%] shrink-0 rounded-2xl px-3.5 py-2.5 shadow-sm ${
                      msg.role === "user" 
                        ? "bg-[#b60020] text-white rounded-br-sm" 
                        : "bg-white border border-[#e5e5e5] text-[#1a1c1c] rounded-bl-sm"
                    }`}>
                      <p className={`text-[9px] font-bold uppercase tracking-[0.12em] mb-1 opacity-70 ${
                        msg.role === "user" ? "text-white text-right" : "text-[#78716c]"
                      }`}>
                        {msg.role === "user" ? "You" : "Assistant"}
                      </p>
                      <p className="text-[13px] leading-5">{msg.content}</p>
                    </div>
                  </div>
                ))}
                
                {finalTranscripts.length > 0 && (
                  <div className="flex w-full justify-end">
                    <div className="max-w-[85%] shrink-0 rounded-2xl rounded-br-sm bg-[#b60020] px-3.5 py-2.5 text-white shadow-sm">
                       <p className="text-[9px] font-bold uppercase tracking-[0.12em] mb-1 text-white text-right opacity-70">You</p>
                       <p className="text-[13px] leading-5">{finalTranscripts[finalTranscripts.length - 1]}</p>
                    </div>
                  </div>
                )}
                
                {partialTranscript && (
                  <div className="flex w-full justify-end">
                    <div className="max-w-[85%] shrink-0 rounded-2xl rounded-br-sm bg-[#fde9eb] border border-[#fbd3d9] px-3.5 py-2 text-[#b60020] shadow-sm flex items-center gap-2">
                       <div className="w-1.5 h-1.5 rounded-full bg-[#b60020] animate-bounce" />
                       <p className="text-[13px] italic ">{partialTranscript}...</p>
                    </div>
                  </div>
                )}
                <div ref={transcriptEndRef} className="h-1 shrink-0" />
              </div>
            </div>
          </div>

          {/* ── Zone 3: Commands — shrink-0, anchored at the bottom ── */}
          <div className="shrink-0 px-5 pb-5 pt-3 md:px-6 md:pb-6">
            <div className="rounded-[28px] bg-[#f0eeee] px-5 py-4">
              <div className="mb-2 flex items-center gap-2">
                <span className="h-2 w-2 rounded-full bg-[#b60020]" />
                <span className="text-xs font-extrabold uppercase tracking-[0.18em] text-[#b60020]">Commands</span>
              </div>
              <ol className="space-y-1.5 text-[10px] leading-4 text-[#57534e]">
                <li>
                  To confirm and pay say:
                  <span className="font-bold text-[#b60020]"> &quot;That&apos;s it. I would like to confirm and pay.&quot;</span>
                </li>
                <li>
                  To restart say:
                  <span className="font-bold text-[#b60020]"> &quot;I would like to start again.&quot;</span>
                </li>
                <li>
                  To get help say:
                  <span className="font-bold text-[#b60020]"> &quot;Please help me complete my order.&quot;</span>
                </li>
              </ol>
              <p className="mt-3 text-[11px] text-[#78716c]">
                Processing note: Please be <span className="font-bold text-[#b60020]">patient</span> while the assistant updates your order.
              </p>
            </div>
          </div>
        </aside>

        <section className="flex flex-col border-b border-[#ecebea] bg-white lg:h-full lg:min-h-0 lg:border-b-0 lg:border-r lg:border-[#ecebea]">
          <div className="border-b border-[#f1f0ef] px-6 py-5 md:px-8">
            <div className="flex flex-wrap items-start justify-between gap-4">
              <div>
                <h2 className="text-3xl font-black tracking-[-0.03em] text-[#1a1c1c] md:text-[25px]">Digital Menu</h2>
                <div className="mt-3 flex flex-wrap gap-2">
                  {categories.map((cat) => (
                    <button
                      key={cat}
                      onClick={() => setActiveCategory(cat)}
                      className={`rounded-full px-4 py-1.5 text-xs font-bold capitalize transition ${
                        activeCategory === cat
                          ? "bg-[#b60020] text-white"
                          : "bg-[#e8e6e6] text-[#57534e] hover:bg-[#dddada]"
                      }`}
                    >
                      {cat}
                    </button>
                  ))}
                </div>
              </div>
            </div>

            {suggestedItems.length > 0 && (
              <div className="mt-4 flex items-center justify-between rounded-2xl border border-[#fee2e2] bg-[#fff5f6] px-4 py-2.5">
                <p className="text-xs font-semibold uppercase tracking-[0.08em] text-[#b60020]">{menuSectionTitle}</p>
                <button
                  onClick={() => {
                    setSuggestedItems([]);
                    setSuggestionLabel("");
                  }}
                  className="text-xs font-bold text-[#b60020] hover:underline"
                >
                  Show all items
                </button>
              </div>
            )}
          </div>

          <div className="p-5 md:p-6 lg:flex-1 lg:min-h-0 lg:overflow-y-auto">
            {menuLoading ? (
              <div className="flex h-full items-center justify-center gap-3">
                <Loader2 className="h-5 w-5 animate-spin text-[#b60020]" />
                <span className="text-sm text-[#78716c]">Loading menu...</span>
              </div>
            ) : (suggestedItems.length === 0 ? filteredMenuItems : displayMenuItems).length === 0 ? (
              <div className="flex h-full flex-col items-center justify-center gap-2">
                <Utensils className="h-8 w-8 text-[#a8a29e]" />
                <p className="text-sm text-[#78716c]">No items available</p>
              </div>
            ) : (
              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-3">
                {(suggestedItems.length > 0 ? displayMenuItems : filteredMenuItems).map((item) => (
                  <div
                    key={item.id}
                    className="group overflow-hidden rounded-[30px] border border-[#f3f2f1] bg-white p-1 shadow-[0_16px_35px_rgba(15,23,42,0.05)] transition hover:-translate-y-0.5 hover:shadow-[0_20px_45px_rgba(15,23,42,0.1)]"
                  >
                    <div className="relative overflow-hidden rounded-[24px]">
                      <img
                        src={item.image_url || buildFoodFallbackDataUri(item.category)}
                        alt={item.name}
                        loading="lazy"
                        onError={(e) => {
                          e.currentTarget.src = buildFoodFallbackDataUri(item.category);
                        }}
                        className="h-40 w-full object-cover transition duration-300 group-hover:scale-105"
                      />

                      <div className="absolute left-3 top-3 flex flex-wrap gap-1.5">
                        {item.popular && (
                          <span className="rounded-sm bg-[#b60020] px-2 py-0.5 text-[10px] font-bold uppercase tracking-[0.08em] text-white">
                            Popular
                          </span>
                        )}
                        {item.spicy && (
                          <span className="rounded-sm bg-[#ff5722] px-2 py-0.5 text-[10px] font-bold uppercase tracking-[0.08em] text-white">
                            Spicy
                          </span>
                        )}
                      </div>
                    </div>

                    <div className="px-4 pb-4 pt-3">
                      <div className="mb-1 flex items-start justify-between gap-2">
                        <h4 className="text-base font-bold leading-5 text-[#1a1c1c]">{item.name}</h4>
                        <span className="text-sm font-bold text-[#b60020]">₹{item.price.toFixed(0)}</span>
                      </div>

                      {item.description && (
                        <p className="line-clamp-2 text-xs leading-4 text-[#78716c]">{item.description}</p>
                      )}

                      <div className="mt-3 inline-flex rounded-full bg-[#f1f0ef] px-2.5 py-1 text-[10px] font-bold uppercase tracking-[0.08em] text-[#78716c]">
                        {item.category}
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </section>

        <aside className="flex flex-col bg-[#f7f6f6] px-5 py-5 md:px-6 md:py-6 lg:h-full lg:min-h-0 lg:overflow-hidden">
          <div className="mb-4 flex items-center justify-between">
            <h3 className="text-[20px] font-black tracking-[-0.03em] text-[#1a1c1c] md:text-[25px]">Your Order</h3>
            <span className="rounded-full bg-[#f7e7eb] px-4 py-1 text-xs font-bold text-[#b60020]">
              {orderItems.length} item{orderItems.length === 1 ? "" : "s"}
            </span>
          </div>

          <div className="flex-1 lg:min-h-0 lg:overflow-y-auto">
            {orderItems.length === 0 ? (
              <div className="flex min-h-[190px] flex-col items-center justify-center rounded-[30px] border-[1.5px] border-dashed border-[#ddd6d3] bg-white/60 px-6 text-center">
                <ShoppingCart className="h-10 w-10 text-[#a8a29e]" />
                <p className="mt-3 text-sm text-[#78716c]">
                  Order is empty.
                  <br />
                  Speak to add items.
                </p>
              </div>
            ) : (
              <div className="space-y-4">
                {orderItems.map((item, index) => (
                  <div key={`${item.id}-${index}`} className="flex items-start gap-4">
                    <img
                      src={item.image_url || buildFoodFallbackDataUri(item.category || "food")}
                      alt={item.name}
                      loading="lazy"
                      onError={(e) => {
                        e.currentTarget.src = buildFoodFallbackDataUri(item.category || "food");
                      }}
                      className="h-14 w-14 rounded-[18px] object-cover"
                    />

                    <div className="min-w-0 flex-1">
                      <p className="truncate text-base font-bold leading-6 text-[#1a1c1c]">{item.name}</p>
                      <p className="text-sm capitalize text-[#a8a29e]">{item.category || "Chef Special"}</p>
                      <div className="mt-1.5 flex items-center justify-between">
                        <p className="text-sm font-semibold text-[#57534e]">Qty: {item.quantity}</p>
                        <p className="text-lg font-bold text-[#1a1c1c]">₹{(item.price * item.quantity).toFixed(0)}</p>
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>

          <div className="mt-4 border-t border-[#ecebea] pt-4">
            <div className="space-y-2 text-[#78716c]">
              <div className="flex items-center justify-between text-base md:text-md">
                <span>Subtotal</span>
                <span className="font-semibold">₹{subtotal.toFixed(0)}</span>
              </div>
              <div className="flex items-center justify-between text-base md:text-mg">
                <span>Tax (8%)</span>
                <span className="font-semibold">₹{tax.toFixed(0)}</span>
              </div>
              <div className="flex items-center justify-between pt-2 text-[16px] font-black leading-tight md:text-[20px]">
                <span className="text-[#1a1c1c]">Total Payable</span>
                <span className="text-[#b60020]">₹{grandTotal.toFixed(0)}</span>
              </div>
            </div>

            {paymentStatus === "paid" ? (
              <div className="mt-4 rounded-lg border border-[#86efac] bg-[#ecfdf3] p-4">
                <div className="flex items-center gap-2 text-[#15803d]">
                  <CheckCircle2 className="h-5 w-5" />
                  <span className="font-semibold">Payment Complete</span>
                </div>
                {orderRef && <p className="mt-1 text-xs text-[#166534]">{orderRef}</p>}
              </div>
            ) : (
              <button
                onClick={handlePay}
                disabled={!sessionId || !paymentRequest || paymentStatus === "processing"}
                className="mt-3 flex w-full items-center justify-center gap-2 rounded-lg bg-gradient-to-r from-[#b60020] to-[#e4002b] px-5 py-3 text-base font-bold text-white shadow-[0_18px_35px_rgba(182,0,32,0.25)] transition hover:brightness-105 disabled:cursor-not-allowed disabled:opacity-50"
              >
                {paymentStatus === "processing" ? (
                  <>
                    <Loader2 className="h-5 w-5 animate-spin" />
                    Processing...
                  </>
                ) : (
                  <>
                    <CreditCard className="h-5 w-5" />
                    {paymentRequest ? "Place Order" : "Say 'confirm order' to pay"}
                  </>
                )}
              </button>
            )}

            <p className="mt-5 text-center text-[11px] font-bold uppercase tracking-[0.2em] text-[#a8a29e]">
             Enjoy Your Meal!
            </p>
          </div>
        </aside>
      </div>

      <AnimatePresence>
        {paymentPopupOpen && paymentRequest && (
          <>
            <motion.div
              className="fixed inset-0 z-40 bg-black/60 backdrop-blur-[1px]"
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={{ opacity: 0 }}
              transition={{ duration: 0.2 }}
              onClick={() => setPaymentPopupOpen(false)}
            />

            <motion.div
              className="fixed inset-x-0 bottom-0 z-50 h-[84vh] w-full overflow-hidden rounded-t-[28px] border-x border-t border-[#f0e7e8] bg-[#fffaf9] shadow-[0_-24px_80px_rgba(0,0,0,0.25)]"
              initial={{ y: "100%" }}
              animate={{ y: 0 }}
              exit={{ y: "100%" }}
              transition={{ type: "spring", stiffness: 210, damping: 26 }}
            >
              <div className="mx-auto flex h-full w-full max-w-7xl flex-col px-4 pb-[max(1rem,env(safe-area-inset-bottom))] pt-3 sm:px-6">
                <div className="mb-3 flex items-center justify-between">
                  <div className="mx-auto h-1.5 w-16 rounded-full bg-[#d6d3d1]" />
                </div>

                <div className="mb-4 flex items-center justify-between border-b border-[#f0e7e8] pb-4">
                  <div>
                    <p className="text-xs uppercase tracking-[0.25em] text-[#b60020]">Payment Gateway</p>
                    <h2 className="mt-1 text-3xl font-black tracking-tight text-[#1a1c1c]">QuickServe</h2>
                    <p className="mt-1 text-sm text-[#78716c]">Complete payment to place your order</p>
                  </div>
                  <button
                    onClick={() => setPaymentPopupOpen(false)}
                    className="rounded-md p-2 text-[#78716c] transition-colors hover:bg-[#f1eceb] hover:text-[#1a1c1c]"
                    aria-label="Close payment popup"
                  >
                    <X className="h-5 w-5" />
                  </button>
                </div>

                <div className="grid min-h-0 flex-1 gap-4 md:grid-cols-[1.2fr_0.8fr]">
                  <div className="min-h-0 overflow-y-auto rounded-2xl border border-[#f0e7e8] bg-white p-4">
                    <div className="mb-3 flex items-center justify-between">
                      <h3 className="text-lg font-semibold text-[#1a1c1c]">Order Summary</h3>
                      <span className="rounded-full border border-[#e7dfdf] px-3 py-1 text-xs uppercase text-[#78716c]">
                        {orderItems.length} item{orderItems.length === 1 ? "" : "s"}
                      </span>
                    </div>

                    <div className="space-y-2">
                      {orderItems.map((item, index) => (
                        <motion.div
                          key={`${item.id}-${index}`}
                          initial={{ opacity: 0, y: 8 }}
                          animate={{ opacity: 1, y: 0 }}
                          transition={{ delay: index * 0.04 }}
                          className="flex items-start justify-between gap-3 rounded-lg border border-[#f1eceb] bg-[#fffaf9] px-3 py-2"
                        >
                          <img
                            src={item.image_url || buildFoodFallbackDataUri(item.category || "food")}
                            alt={item.name}
                            loading="lazy"
                            onError={(e) => {
                              e.currentTarget.src = buildFoodFallbackDataUri(item.category || "food");
                            }}
                            className="h-10 w-10 rounded object-cover"
                          />

                          <div className="min-w-0 flex-1">
                            <p className="text-sm font-medium text-[#1a1c1c]">{item.name}</p>
                            <p className="text-xs text-[#78716c]">Qty {item.quantity}</p>
                          </div>
                          <p className="text-sm font-semibold text-[#1a1c1c]">₹{(item.price * item.quantity).toFixed(2)}</p>
                        </motion.div>
                      ))}
                    </div>

                    <div className="mt-4 rounded-xl border border-[#f9d2da] bg-[#fff3f5] p-4">
                      <div className="flex items-center justify-between">
                        <span className="text-sm text-[#57534e]">Total Payable</span>
                        <span className="text-2xl font-bold tracking-tight text-[#b60020]">
                          {(paymentRequest.currency || "INR").toUpperCase()} {Number(paymentRequest.amount || 0).toFixed(2)}
                        </span>
                      </div>
                    </div>
                  </div>

                  <div className="flex min-h-0 flex-col rounded-2xl border border-[#f0e7e8] bg-white p-4">
                    <div className="mb-3 flex items-center justify-between">
                      <p className="text-sm text-[#78716c]">Provider</p>
                      <p className="text-sm font-semibold uppercase text-[#1a1c1c]">{paymentRequest.provider || "gateway"}</p>
                    </div>

                    <div className="mb-4 flex flex-1 items-center justify-center rounded-2xl border border-[#f1eceb] bg-[#fffaf9] p-3">
                      {paymentRequest.qr_code_url ? (
                        <img
                          src={paymentRequest.qr_code_url}
                          alt="Payment QR code"
                          className="h-56 w-56 rounded-xl bg-white p-2 shadow-lg"
                        />
                      ) : (
                        <p className="text-sm text-[#78716c]">QR unavailable</p>
                      )}
                    </div>

                    {paymentError && (
                      <div className="mb-3 rounded-md border border-[#fecaca] bg-[#fff1f2] px-3 py-2 text-xs text-[#b91c1c]">
                        {paymentError}
                      </div>
                    )}

                    {String(paymentRequest.mode || "").toLowerCase() === "mock" && (
                      <div className="mb-3 rounded-md border border-[#fde68a] bg-[#fffbeb] px-3 py-2 text-xs text-[#92400e]">
                        Mock payment mode is active. Do not send real money. Use the I have paid button for simulation.
                      </div>
                    )}

                    <div className="mt-auto grid gap-2">
                      <button
                        onClick={handlePay}
                        className="flex items-center justify-center gap-2 rounded-md bg-gradient-to-r from-[#b60020] to-[#e4002b] px-4 py-3 text-sm font-semibold text-white transition hover:brightness-105"
                      >
                        <ExternalLink className="h-4 w-4" />
                        {String(paymentRequest.mode || "").toLowerCase() === "mock" ? "Open Mock Checkout" : "Open Checkout"}
                      </button>
                      <button
                        onClick={handleMockPaymentConfirm}
                        disabled={paymentStatus === "processing"}
                        className="flex items-center justify-center gap-2 rounded-md border border-[#e7dfdf] px-4 py-3 text-sm font-semibold text-[#1a1c1c] transition-colors hover:bg-[#f1eceb] disabled:cursor-not-allowed disabled:opacity-70"
                      >
                        {paymentStatus === "processing" ? (
                          <>
                            <Loader2 className="h-4 w-4 animate-spin" />
                            Confirming...
                          </>
                        ) : (
                          <>
                            <CheckCircle2 className="h-4 w-4" />
                            I have paid
                          </>
                        )}
                      </button>
                    </div>
                  </div>
                </div>
              </div>
            </motion.div>
          </>
        )}
      </AnimatePresence>

    </div>
  );
}