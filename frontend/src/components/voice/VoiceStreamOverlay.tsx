"use client";

import React, { useCallback, useEffect } from "react";
import {
  useAudioStream,
  StreamTranscript,
  AiResponseData,
  StreamStatus,
} from "../../hooks/use-audio-stream";

/* ─── props ─── */
interface VoiceStreamOverlayProps {
  isOpen: boolean;
  onClose: () => void;
  sessionId?: string | null;
  onOrderUpdate?: (data: AiResponseData) => void;
  onTranscript?: (text: string) => void;
  onSessionCreated?: (sessionId: string) => void;
}

/* ─── sub-components ─── */

function PulseRing({ status, rms }: { status: StreamStatus; rms: number }) {
  const scale = 1 + Math.min(rms * 20, 1.5);
  const ringColor =
    status === "speaking"
      ? "bg-green-400"
      : status === "processing"
      ? "bg-yellow-400"
      : status === "error"
      ? "bg-red-400"
      : "bg-blue-400";

  return (
    <div className="relative flex items-center justify-center w-32 h-32">
      <div
        className={`absolute inset-0 rounded-full ${ringColor} opacity-20 transition-transform duration-150`}
        style={{ transform: `scale(${scale})` }}
      />
      <div
        className={`absolute inset-3 rounded-full ${ringColor} opacity-30 transition-transform duration-200`}
        style={{ transform: `scale(${Math.max(scale * 0.85, 1)})` }}
      />
      <div
        className={`relative z-10 flex items-center justify-center w-20 h-20 rounded-full ${
          status === "speaking"
            ? "bg-green-500"
            : status === "processing"
            ? "bg-yellow-500"
            : status === "error"
            ? "bg-red-500"
            : "bg-blue-500"
        } shadow-lg`}
      >
        <MicIcon status={status} />
      </div>
    </div>
  );
}

function MicIcon({ status }: { status: StreamStatus }) {
  if (status === "processing") {
    return (
      <svg className="w-8 h-8 text-white animate-spin" fill="none" viewBox="0 0 24 24">
        <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4" />
        <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4z" />
      </svg>
    );
  }

  return (
    <svg className="w-8 h-8 text-white" fill="currentColor" viewBox="0 0 24 24">
      <path d="M12 14c1.66 0 3-1.34 3-3V5c0-1.66-1.34-3-3-3S9 3.34 9 5v6c0 1.66 1.34 3 3 3z" />
      <path d="M17 11c0 2.76-2.24 5-5 5s-5-2.24-5-5H5c0 3.53 2.61 6.43 6 6.92V21h2v-3.08c3.39-.49 6-3.39 6-6.92h-2z" />
    </svg>
  );
}

function StatusLabel({ status }: { status: StreamStatus }) {
  const labels: Record<StreamStatus, string> = {
    idle: "Tap to start",
    connecting: "Connecting...",
    listening: "Listening — speak your order",
    speaking: "Hearing you...",
    processing: "Processing your order...",
    error: "Something went wrong",
  };

  return <p className="mt-4 text-sm font-medium text-gray-300">{labels[status]}</p>;
}

function TranscriptBubble({ label, text, variant }: { label: string; text: string; variant: "user" | "ai" }) {
  if (!text) return null;
  return (
    <div
      className={`w-full max-w-md rounded-xl px-4 py-3 text-sm ${
        variant === "user" ? "bg-white/10 text-white self-end" : "bg-orange-500/20 text-orange-200 self-start"
      }`}
    >
      <span className="block text-[10px] uppercase tracking-wider opacity-60 mb-1">{label}</span>
      {text}
    </div>
  );
}

function OrderSummary({ items, total }: { items: AiResponseData["orderItems"]; total?: number }) {
  if (!items || items.length === 0) return null;
  return (
    <div className="w-full max-w-md rounded-xl bg-white/10 px-4 py-3 text-sm text-white">
      <span className="block text-[10px] uppercase tracking-wider opacity-60 mb-2">Current Order</span>
      <ul className="space-y-1">
        {items.map((item, i) => (
          <li key={i} className="flex justify-between">
            <span>{item.quantity}× {item.name}</span>
            <span className="text-orange-300">${(item.price * item.quantity).toFixed(2)}</span>
          </li>
        ))}
      </ul>
      {total !== undefined && total > 0 && (
        <div className="mt-2 pt-2 border-t border-white/20 flex justify-between font-semibold">
          <span>Total</span>
          <span className="text-orange-300">${total.toFixed(2)}</span>
        </div>
      )}
    </div>
  );
}

/* ─── main overlay ─── */

export default function VoiceStreamOverlay({
  isOpen,
  onClose,
  sessionId: externalSessionId,
  onOrderUpdate,
  onTranscript: onTranscriptProp,
  onSessionCreated,
}: VoiceStreamOverlayProps) {
  const handleTranscript = useCallback(
    (data: StreamTranscript) => {
      onTranscriptProp?.(data.text);
    },
    [onTranscriptProp]
  );

  const handleAiResponse = useCallback(
    (data: AiResponseData) => {
      onOrderUpdate?.(data);
    },
    [onOrderUpdate]
  );

  const handleError = useCallback((err: { message: string }) => {
    console.error("Stream error:", err.message);
  }, []);

  const handleSessionCreated = useCallback(
    (sid: string) => {
      onSessionCreated?.(sid);
    },
    [onSessionCreated]
  );

  const {
    status,
    isStreaming,
    vad,
    transcript,
    aiResponse,
    error,
    isTtsPlaying,
    startStreaming,
    stopStreaming,
  } = useAudioStream({
    sessionId: externalSessionId,
    onTranscript: handleTranscript,
    onAiResponse: handleAiResponse,
    onError: handleError,
    onSessionCreated: handleSessionCreated,
  });

  // Auto-start when overlay opens, stop when it closes
  useEffect(() => {
    if (isOpen && !isStreaming && status === "idle") {
      startStreaming();
    }
    if (!isOpen && isStreaming) {
      stopStreaming();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isOpen]);

  const handleClose = useCallback(() => {
    stopStreaming();
    onClose();
  }, [stopStreaming, onClose]);

  // Keyboard escape
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape" && isOpen) handleClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [isOpen, handleClose]);

  if (!isOpen) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center">
      {/* backdrop */}
      <div className="absolute inset-0 bg-black/70 backdrop-blur-sm" onClick={handleClose} />

      {/* panel */}
      <div className="relative z-10 flex flex-col items-center w-full max-w-lg mx-4 p-6 rounded-2xl bg-gray-900/90 border border-white/10 shadow-2xl gap-4 max-h-[85vh] overflow-y-auto">
        {/* close button */}
        <button
          onClick={handleClose}
          className="absolute top-3 right-3 p-2 rounded-full hover:bg-white/10 transition-colors"
          aria-label="Close voice assistant"
        >
          <svg className="w-5 h-5 text-gray-400" fill="none" viewBox="0 0 24 24" stroke="currentColor">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" />
          </svg>
        </button>

        {/* title */}
        <h2 className="text-lg font-semibold text-white">
          🎙️ Voice Ordering
          {isTtsPlaying && (
            <span className="ml-2 inline-block px-2 py-0.5 text-[10px] rounded-full bg-orange-500/30 text-orange-300 align-middle">
              🔊 Speaking
            </span>
          )}
        </h2>

        {/* pulse ring */}
        <PulseRing status={status} rms={vad.rms} />
        <StatusLabel status={status} />

        {/* RMS bar */}
        {isStreaming && (
          <div className="w-full max-w-xs h-1.5 bg-white/10 rounded-full overflow-hidden">
            <div
              className="h-full bg-green-400 rounded-full transition-all duration-100"
              style={{ width: `${Math.min(vad.rms * 500, 100)}%` }}
            />
          </div>
        )}

        {/* error */}
        {error && (
          <div className="w-full max-w-md rounded-lg bg-red-500/20 border border-red-500/30 px-4 py-2 text-sm text-red-300">
            {error}
          </div>
        )}

        {/* transcript + AI response */}
        <TranscriptBubble label="You said" text={transcript} variant="user" />
        <TranscriptBubble label="Assistant" text={aiResponse?.text || ""} variant="ai" />
        <OrderSummary items={aiResponse?.orderItems} total={aiResponse?.total} />

        {/* action buttons */}
        <div className="flex gap-3 mt-2">
          {!isStreaming ? (
            <button
              onClick={startStreaming}
              className="px-6 py-2.5 rounded-full bg-orange-500 hover:bg-orange-600 text-white font-medium text-sm transition-colors"
            >
              🎤 Start Ordering
            </button>
          ) : (
            <button
              onClick={stopStreaming}
              className="px-6 py-2.5 rounded-full bg-red-500 hover:bg-red-600 text-white font-medium text-sm transition-colors"
            >
              ⏹ Stop
            </button>
          )}
          <button
            onClick={handleClose}
            className="px-6 py-2.5 rounded-full bg-white/10 hover:bg-white/20 text-white font-medium text-sm transition-colors"
          >
            Done
          </button>
        </div>

        <p className="text-[11px] text-gray-500 text-center mt-1">
          Speak naturally — the assistant will respond when you pause.
          <br />
          Say things like &quot;I want two chicken burgers and a coke&quot;
        </p>
      </div>
    </div>
  );
}