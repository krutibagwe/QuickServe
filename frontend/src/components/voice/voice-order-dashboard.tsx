"use client";

import { useEffect, useMemo, useState, useCallback } from "react";
import { motion } from "framer-motion";
import { Check, CreditCard, Loader2, MessageSquare, ReceiptText } from "lucide-react";
import { VoiceRecorder } from "./voice-recorder";
import { useVoiceRecorder } from "../../hooks/use-voice-recorder";

type SessionInfo = {
  success: boolean;
  session_id: string;
  conversation_history: { role: string; content: string }[];
  current_order?: any;
  order_summary?: {
    items?: { id?: number; name: string; price?: number; quantity?: number }[];
    total?: number;
  };
  created_at?: string;
  last_activity?: string;
  conversation_length?: number;
};

type SessionApiResponse = SessionInfo | { success?: boolean; session?: SessionInfo };

export default function VoiceOrderDashboard() {
  const [sessionId, setSessionId] = useState<string | null>(
    typeof window !== "undefined" ? localStorage.getItem("qs_session_id") : null
  );
  const [session, setSession] = useState<SessionInfo | null>(null);
  const [loading, setLoading] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [paymentStatus, setPaymentStatus] = useState<"idle" | "processing" | "paid">("idle");
  const [orderRef, setOrderRef] = useState<string | null>(null);
  const [baseUrl, setBaseUrl] = useState<string>("http://localhost:8000");

  // Use hook pipeline for confirm (no recording/transcript; backend TTS handles audio)
  const { sendChatMessage } = useVoiceRecorder({ useWebSocket: false });

  // Listen for session id broadcasts from the hook
  useEffect(() => {
    const handler = (e: Event) => {
      const ce = e as CustomEvent<{ sessionId: string }>;
      if (ce?.detail?.sessionId) {
        setSessionId(ce.detail.sessionId);
        try {
          localStorage.setItem("qs_session_id", ce.detail.sessionId);
        } catch {}
      }
    };
    window.addEventListener("qs:session", handler);
    return () => window.removeEventListener("qs:session", handler);
  }, []);

  // Try health endpoints once to pick a base URL
  useEffect(() => {
    let cancelled = false;
    (async () => {
      const candidates = ["http://localhost:8000", "http://127.0.0.1:8000"];
      for (const url of candidates) {
        try {
          const r = await fetch(`${url}/api/health`, { method: "GET" });
          if (!cancelled && r.ok) {
            setBaseUrl(url);
            break;
          }
        } catch {}
      }
    })();
    return () => { cancelled = true; };
  }, []);

  // Poll session data when we have a session id
  useEffect(() => {
    if (!sessionId) return;
    let cancelled = false;

    const fetchSession = async () => {
      try {
        setLoading(true);
        const r = await fetch(`${baseUrl}/api/session/${sessionId}`);
        if (!r.ok) return;
        const data = (await r.json()) as SessionApiResponse;

        const normalized: SessionInfo =
          (data as { session?: SessionInfo })?.session
            ? {
                ...((data as { session: SessionInfo }).session || ({} as SessionInfo)),
                success: typeof (data as { success?: boolean }).success === "boolean"
                  ? !!(data as { success?: boolean }).success
                  : true,
              }
            : (data as SessionInfo);

        if (!cancelled) setSession(normalized);
      } catch (e) {
        // ignore
      } finally {
        if (!cancelled) setLoading(false);
      }
    };

    // initial + poll
    fetchSession();
    const t = setInterval(fetchSession, 2000);
    return () => {
      cancelled = true;
      clearInterval(t);
    };
  }, [sessionId, baseUrl]);

  const orderItems = useMemo(() => {
    const summaryItems = session?.order_summary?.items;
    if (Array.isArray(summaryItems) && summaryItems.length > 0) return summaryItems;

    const currentItems = session?.current_order?.items;
    return Array.isArray(currentItems) ? currentItems : [];
  }, [session]);

  const total = useMemo(() => {
    if (session?.order_summary?.total != null) return Number(session.order_summary.total) || 0;
    if (session?.current_order?.total != null) return Number(session.current_order.total) || 0;

    return orderItems.reduce((sum, it) => {
      const rawPrice = (it as any).price;
      const p = typeof rawPrice === "number"
        ? rawPrice
        : rawPrice && typeof rawPrice === "object" && "$numberDecimal" in rawPrice
          ? Number(rawPrice.$numberDecimal)
          : 0;
      const q = typeof (it as any).quantity === "number" ? (it as any).quantity : 1;
      return sum + p * q;
    }, 0);
  }, [session, orderItems]);

  const handleConfirm = useCallback(async () => {
    if (!sessionId) return;
    setConfirming(true);
    try {
      await sendChatMessage(
        "Finish my order. I am ready to pay. Lead me to drive through.",
        { sessionId }
      );
    } catch (e) {
      console.error("Confirm error", e);
    } finally {
      setConfirming(false);
    }
  }, [sessionId, sendChatMessage]);

  const handlePay = useCallback(async () => {
    // Simple client-side payment simulation
    if (!sessionId) return;
    setPaymentStatus("processing");
    setTimeout(() => {
      setPaymentStatus("paid");
      const ref = `ORD-${sessionId.slice(-6)}-${Date.now().toString().slice(-6)}`;
      setOrderRef(ref);
    }, 1200);
  }, [sessionId]);

  return (
    <div className="max-w-7xl mx-auto py-8 px-4">
      {/* Header */}
      <div className="flex items-center justify-between mb-6">
        <div>
          <h1 className="text-2xl font-bold">Voice Order</h1>
          <p className="text-sm text-neutral-400">
            {sessionId ? `Session: ${sessionId}` : "Start speaking to create a session"}
          </p>
        </div>
        <div className="text-right">
          <p className="text-sm text-neutral-400">Total</p>
          <p className="text-xl font-bold text-violet-400">₹{total.toFixed(2)}</p>
        </div>
      </div>

      <div className="grid lg:grid-cols-3 gap-8">
        {/* Left: Recorder + status */}
        <div className="lg:col-span-1">
          <div className="p-6 rounded-xl border border-neutral-800 bg-neutral-900/50">
            <VoiceRecorder />
            {loading && (
              <div className="mt-4 flex items-center gap-2 text-neutral-400 text-sm">
                <Loader2 className="w-4 h-4 animate-spin" />
                Syncing session…
              </div>
            )}
          </div>

          {/* Payment box */}
          <div className="mt-6 p-6 rounded-xl border border-neutral-800 bg-neutral-900/50">
            <h3 className="text-lg font-semibold mb-3">Payment</h3>
            {!sessionId ? (
              <p className="text-sm text-neutral-400">Create a session by recording first.</p>
           
            ) : paymentStatus === "paid" ? (
              <div className="text-green-400 flex items-center gap-2">
                <Check className="w-5 h-5" />
                Payment successful
              </div>
            ) : (
              <div className="flex gap-2">
                <button
                  onClick={handleConfirm}
                  disabled={confirming}
                  className="flex-1 flex items-center justify-center gap-2 py-2 rounded-lg border border-neutral-700 text-neutral-200 hover:bg-neutral-800 transition-colors"
                >
                  {confirming ? <Loader2 className="w-4 h-4 animate-spin" /> : <ReceiptText className="w-4 h-4" />}
                  Confirm Order
                </button>
                <button
                  onClick={handlePay}
                  disabled={paymentStatus === "processing"}
                  className="flex-1 flex items-center justify-center gap-2 py-2 rounded-lg bg-violet-600 hover:bg-violet-700 text-white transition-colors"
                >
                  {paymentStatus === "processing" ? (
                    <Loader2 className="w-4 h-4 animate-spin" />
                  ) : (
                    <CreditCard className="w-4 h-4" />
                  )}
                  Pay
                </button>
              </div>
            )}

            {orderRef && (
              <div className="mt-3 text-sm">
                <div className="text-neutral-400">Order Reference</div>
                <div className="font-mono text-white">{orderRef}</div>
              </div>
            )}
          </div>
        </div>

        {/* Middle: Conversation */}
        <div className="lg:col-span-1">
          <div className="p-6 rounded-xl border border-neutral-800 bg-neutral-900/50 h-full">
            <h3 className="text-lg font-semibold mb-4 flex items-center gap-2">
              <MessageSquare className="w-5 h-5 text-violet-400" />
              Conversation
            </h3>
            <div className="space-y-3 max-h-[60vh] overflow-auto pr-1">
              {!session?.conversation_history?.length ? (
                <p className="text-sm text-neutral-400">No transcript yet. Start speaking.</p>
              ) : (
                session.conversation_history.map((m, idx) => (
                  <div
                    key={idx}
                    className={`p-3 rounded-lg ${
                      m.role === "user"
                        ? "bg-neutral-800/60 border border-neutral-700"
                        : "bg-violet-500/10 border border-violet-700/30"
                    }`}
                  >
                    <div className="text-xs uppercase tracking-wide mb-1 text-neutral-400">
                      {m.role}
                    </div>
                    <div className="text-neutral-100 leading-relaxed">{m.content}</div>
                  </div>
                ))
                )}
            </div>
          </div>
        </div>

        {/* Right: Order summary (menu-display style) */}
        <div className="lg:col-span-1">
          <div className="p-6 rounded-xl border border-neutral-800 bg-neutral-900/50 h-full">
            <h3 className="text-lg font-semibold mb-4">Order Summary</h3>
            {!orderItems.length ? (
              <p className="text-neutral-400 text-sm">No items in order yet.</p>
            ) : (
              <>
                <div className="space-y-3 mb-6">
                  {orderItems.map((item, i) => {
                    const qty = typeof item.quantity === "number" ? item.quantity : 1;
                    const price = typeof item.price === "number"
                      ? item.price
                      : item.price && typeof item.price === "object" && "$numberDecimal" in item.price
                        ? Number((item.price as any).$numberDecimal)
                        : 0;
                    return (
                      <div key={`${item.id ?? item.name}-${i}`} className="flex justify-between text-sm">
                        <span className="text-neutral-300">
                          {item.name} x{qty}
                        </span>
                        <span className="text-white">₹{(price * qty).toFixed(2)}</span>
                      </div>
                    );
                  })}
                </div>

                <div className="border-t border-neutral-700 pt-4">
                  <div className="flex justify-between font-semibold">
                    <span>Total</span>
                    <span className="text-violet-400">₹{total.toFixed(2)}</span>
                  </div>
                </div>
              </>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}