"use client";

import { useState, useRef, useCallback, useEffect } from "react";
// @ts-ignore — JS module without type declarations
import AudioStreamClient from "../services/audioStreamClient";

export interface VadState {
  isSpeaking: boolean;
  rms: number;
  bufferDuration: number;
}

export interface StreamTranscript {
  text: string;
  language?: string;
  confidence?: number;
  timestamp: number;
}

export interface AiResponseData {
  text?: string;
  orderItems?: any[];       // HTTP endpoint shape
  order?: {                 // WebSocket shape
    items: any[];
    total: number;
  };
  total?: number;
  session_id?: string;
  payment?: any;
  [key: string]: any;
}

export interface UseAudioStreamOptions {
  sessionId?: string | null;
  serverUrl?: string;
  silenceDuration?: number;
  language?: "english" | "hindi" | "marathi";
  onTranscript?: (data: StreamTranscript) => void;
  onAiResponse?: (data: AiResponseData) => void;
  onOrderUpdate?: (data: AiResponseData) => void;
  onPaymentRequired?: (data: any) => void;
  onError?: (error: { message: string }) => void;
  onSessionCreated?: (sessionId: string) => void;
}

export type StreamStatus =
  | "idle"
  | "connecting"
  | "listening"
  | "speaking"
  | "processing"
  | "error";

export function useAudioStream(options: UseAudioStreamOptions = {}) {
  const {
    sessionId: initialSessionId = null,
    serverUrl,
    silenceDuration = 1.5,
    language = "english",
    onTranscript,
    onAiResponse,
    onOrderUpdate,
    onPaymentRequired,
    onError,
    onSessionCreated,
  } = options;

  const [status, setStatus] = useState<StreamStatus>("idle");
  const [isStreaming, setIsStreaming] = useState(false);
  const [vad, setVad] = useState<VadState>({
    isSpeaking: false,
    rms: 0,
    bufferDuration: 0,
  });
  const [partialTranscript, setPartialTranscript] = useState<string>("");  // Browser SpeechRecognition interim text (live captions)
  const [finalTranscripts, setFinalTranscripts] = useState<string[]>([]);  // Whisper committed lines
  const [transcript, setTranscript] = useState<string>("");                // latest Whisper output
  const [interimTranscripts, setInterimTranscripts] = useState<StreamTranscript[]>([]);
  const [aiResponse, setAiResponse] = useState<AiResponseData | null>(null);
  const [sessionId, setSessionId] = useState<string | null>(initialSessionId);
  const [error, setError] = useState<string | null>(null);
  const [isTtsPlaying, setIsTtsPlaying] = useState(false);
  const clientRef = useRef<any>(null);
  const ttsAudioRef = useRef<AudioContext | null>(null);
  const isProcessingRef = useRef(false);
  const liveRecRef = useRef<any>(null);   // Browser SpeechRecognition for live captions

  // Keep callback refs stable
  const onTranscriptRef = useRef(onTranscript);
  const onAiResponseRef = useRef(onAiResponse);
  const onOrderUpdateRef = useRef(onOrderUpdate);
  const onPaymentRequiredRef = useRef(onPaymentRequired);
  const onErrorRef = useRef(onError);
  const onSessionCreatedRef = useRef(onSessionCreated);

  useEffect(() => { onTranscriptRef.current = onTranscript; }, [onTranscript]);
  useEffect(() => { onAiResponseRef.current = onAiResponse; }, [onAiResponse]);
  useEffect(() => { onOrderUpdateRef.current = onOrderUpdate; }, [onOrderUpdate]);
  useEffect(() => { onPaymentRequiredRef.current = onPaymentRequired; }, [onPaymentRequired]);
  useEffect(() => { onErrorRef.current = onError; }, [onError]);
  useEffect(() => { onSessionCreatedRef.current = onSessionCreated; }, [onSessionCreated]);

  // Cleanup on unmount
  useEffect(() => {
    return () => {
      if (clientRef.current) {
        clientRef.current.stop();
        clientRef.current = null;
      }
      if (ttsAudioRef.current) {
        ttsAudioRef.current.close().catch(() => {});
      }
      if (liveRecRef.current) {
        try { liveRecRef.current.abort(); } catch {}
        liveRecRef.current = null;
      }
    };
  }, []);

  // ── Browser SpeechRecognition for real-time live captions ──────────────
  const startLiveRecognition = useCallback((lang: string) => {
    // Stop any existing instance
    if (liveRecRef.current) {
      try { liveRecRef.current.abort(); } catch {}
      liveRecRef.current = null;
    }

    const SR = (window as any).webkitSpeechRecognition || (window as any).SpeechRecognition;
    if (!SR) return;  // Browser doesn't support it

    const rec = new SR();
    rec.continuous = true;
    rec.interimResults = true;
    rec.maxAlternatives = 1;
    rec.lang = { english: "en-US", hindi: "hi-IN", marathi: "mr-IN" }[lang] || "en-US";

    rec.onresult = (e: any) => {
      // Collect all interim results into a single string
      let interim = "";
      for (let i = e.resultIndex; i < e.results.length; i++) {
        const text = e.results[i][0].transcript;
        if (e.results[i].isFinal) {
          // Don't use final results from browser SR — Whisper is authoritative
          continue;
        }
        interim += text;
      }
      if (interim) {
        setPartialTranscript(interim);
      }
    };

    rec.onerror = (e: any) => {
      if (e.error !== "no-speech" && e.error !== "aborted") {
        console.log("Live recognition error:", e.error);
      }
    };

    rec.onend = () => {
      // Auto-restart if we're still streaming
      if (liveRecRef.current === rec) {
        try { rec.start(); } catch {}
      }
    };

    liveRecRef.current = rec;
    try { rec.start(); } catch (err) {
      console.warn("Failed to start live recognition:", err);
    }
  }, []);

  const stopLiveRecognition = useCallback(() => {
    if (liveRecRef.current) {
      try { liveRecRef.current.abort(); } catch {}
      liveRecRef.current = null;
    }
    setPartialTranscript("");
  }, []);

  const playTtsAudio = useCallback(async (base64Audio: string) => {
    try {
      setIsTtsPlaying(true);

      const binaryStr = atob(base64Audio);
      const bytes = new Uint8Array(binaryStr.length);
      for (let i = 0; i < binaryStr.length; i++) {
        bytes[i] = binaryStr.charCodeAt(i);
      }

      // Use Audio element instead of AudioContext.decodeAudioData
      // because decodeAudioData can fail with some MP3 formats
      const blob = new Blob([bytes], { type: "audio/mpeg" });
      const url = URL.createObjectURL(blob);
      const audio = new Audio(url);

      audio.onended = () => {
        setIsTtsPlaying(false);
        URL.revokeObjectURL(url);
      };

      audio.onerror = () => {
        console.error("Failed to play TTS audio via Audio element");
        setIsTtsPlaying(false);
        URL.revokeObjectURL(url);
      };

      await audio.play();
    } catch (e) {
      console.error("Failed to play TTS audio:", e);
      setIsTtsPlaying(false);
    }
  }, []);

  const startStreaming = useCallback(async () => {
    if (clientRef.current) {
      clientRef.current.stop();
      clientRef.current = null;
    }

    setStatus("connecting");
    setError(null);
    setPartialTranscript("");
    setFinalTranscripts([]);
    setTranscript("");
    setAiResponse(null);
    setInterimTranscripts([]);
    isProcessingRef.current = false;

    const wsHost = serverUrl || window.location.hostname;
    const wsUrl = `ws://${wsHost}:8000/ws/audio-stream`;

    const client = new AudioStreamClient({
      sessionId: initialSessionId,
      wsUrl,
      silenceDuration,
      language,

      onListening: (data: { session_id?: string }) => {
        setStatus("listening");
        setIsStreaming(true);
        isProcessingRef.current = false;
        setIsTtsPlaying(false); // Echo prevention: TTS finished, back to listening
        if (data.session_id) {
          setSessionId(data.session_id);
          onSessionCreatedRef.current?.(data.session_id);
        }
      },

      onVad: (data: { is_speaking: boolean; rms: number; buffer_duration: number }) => {
        setVad({
          isSpeaking: data.is_speaking,
          rms: data.rms,
          bufferDuration: data.buffer_duration,
        });
        if (!isProcessingRef.current) {
          setStatus(data.is_speaking ? "speaking" : "listening");
        }
      },

      onProcessing: () => {
        setStatus("processing");
        isProcessingRef.current = true;
        setVad((prev) => ({ ...prev, isSpeaking: false }));
      },

      // Whisper final transcription — shown in the voice panel and used for NLU
      onTranscript: (data: { text: string; language?: string; confidence?: number }) => {
        const entry: StreamTranscript = {
          text: data.text,
          language: data.language,
          confidence: data.confidence,
          timestamp: Date.now(),
        };
        if (data.text) {
          setTranscript(data.text);
          // Whisper result replaces any live interim text
          setPartialTranscript("");
          // Populate finalTranscripts so the voice panel shows what the user said
          setFinalTranscripts((prev) => [...prev, data.text]);
          setInterimTranscripts((prev) => [...prev, entry]);
          onTranscriptRef.current?.(entry);
        }
      },

      onAiResponse: (data: {
        text: string;
        order?: { items?: AiResponseData["orderItems"]; total?: number };
        order_items?: AiResponseData["orderItems"];
        total?: number;
        action?: string;
        session_id?: string;
      }) => {
        const orderItems = data.order?.items ?? data.order_items;
        const total = data.order?.total ?? data.total;
        const orderVersion = (data as any).order?.order_version ?? (data as any).order_version;
        const response: AiResponseData = {
          text: data.text,
          order: {
            items: Array.isArray(orderItems) ? orderItems : [],
            total: Number.isFinite(total as number) ? (total as number) : 0,
          },
          // Server sends order.items; fall back to legacy order_items field
          orderItems,
          total,
          order_version: orderVersion,
          action: data.action,
          session_id: data.session_id,
          payment: (data as any).payment,
        };

        if (data.session_id) {
          setSessionId(data.session_id);
          onSessionCreatedRef.current?.(data.session_id);
        }

        setAiResponse(response);
        isProcessingRef.current = false;
        // Don't set status to listening yet — wait for TTS to finish
        onAiResponseRef.current?.(response);

        const payment = (data as any).payment;
        if (payment && ["created", "pending"].includes(String(payment.status || "").toLowerCase())) {
          onPaymentRequiredRef.current?.({
            type: "payment_required",
            payment,
            session_id: data.session_id,
            order: (data as any).order,
          });
        }
      },

      onOrderUpdate: (data: {
        order?: { items?: AiResponseData["orderItems"]; total?: number; order_version?: number };
        order_items?: AiResponseData["orderItems"];
        order_version?: number;
        total?: number;
        action?: string;
        session_id?: string;
        payment?: any;
      }) => {
        const orderItems = data.order?.items ?? data.order_items ?? [];
        const total = data.order?.total ?? data.total;
        const orderVersion = data.order?.order_version ?? data.order_version;
        const response: AiResponseData = {
          text: "",
          order: {
            items: Array.isArray(orderItems) ? orderItems : [],
            total: Number.isFinite(total as number) ? (total as number) : 0,
          },
          orderItems,
          total,
          order_version: orderVersion,
          action: data.action ?? "order_update",
          session_id: data.session_id,
        };

        if (data.session_id) {
          setSessionId(data.session_id);
          onSessionCreatedRef.current?.(data.session_id);
        }

        onOrderUpdateRef.current?.(response);
      },

      // Echo prevention: TTS is starting, mic is paused by the client
      onTtsStart: () => {
        setIsTtsPlaying(true);
        setStatus("processing"); // Show user we're in TTS mode
        // Pause live recognition during TTS to prevent echo
        if (liveRecRef.current) {
          try { liveRecRef.current.abort(); } catch {}
        }
      },

      // TTS audio is being played (client handles playback internally with echo prevention)
      onTts: (data: { audio: string }) => {
        // Client's _playTtsAudio now handles this with onended callback
        // that sends client_tts_done to resume mic
        console.log("TTS audio received, client is playing...");
      },

      // Echo prevention: TTS audio sent, client will resume mic after playback
      onTtsEnd: () => {
        // Actual resume happens when client sends client_tts_done after audio.onended
        console.log("TTS audio sent to client, waiting for playback to finish...");
        // Resume live recognition after TTS
        const langMap: Record<string, string> = { english: "en-US", hindi: "hi-IN", marathi: "mr-IN" };
        if (liveRecRef.current) {
          const rec = liveRecRef.current;
          rec.lang = langMap[language] || "en-US";
          try { rec.start(); } catch {}
        }
      },

      onPaymentRequired: (data: any) => {
        onPaymentRequiredRef.current?.(data);
      },

      onError: (data: { message: string }) => {
        setError(data.message);
        setStatus("error");
        isProcessingRef.current = false;
        setIsTtsPlaying(false);
        onErrorRef.current?.(data);
      },

      onStopped: () => {
        setIsStreaming(false);
        setStatus("idle");
        isProcessingRef.current = false;
        setIsTtsPlaying(false);
        setVad({ isSpeaking: false, rms: 0, bufferDuration: 0 });
      },
    });

    clientRef.current = client;

    try {
      await client.start();
      // Start browser-native live recognition for instant captions
      startLiveRecognition(language);
    } catch (err: unknown) {
      const message = err instanceof Error ? err.message : "Failed to start streaming";
      setError(message);
      setStatus("error");
      setIsStreaming(false);
      onErrorRef.current?.({ message });
    }
  }, [initialSessionId, serverUrl, silenceDuration, language, playTtsAudio, startLiveRecognition]);

  const stopStreaming = useCallback(() => {
    if (clientRef.current) {
      clientRef.current.stop();
      clientRef.current = null;
    }

    setIsStreaming(false);
    setStatus("idle");
    isProcessingRef.current = false;
    setVad({ isSpeaking: false, rms: 0, bufferDuration: 0 });
    setPartialTranscript("");
    stopLiveRecognition();
  }, [stopLiveRecognition]);

  const cancelCurrent = useCallback(() => {
    if (clientRef.current) {
      clientRef.current.cancel();
    }
  }, []);

  return {
    status,
    isStreaming,
    vad,
    partialTranscript,      // Live interim captions from browser SpeechRecognition
    finalTranscripts,       // Whisper committed transcript lines
    transcript,             // latest Whisper output
    interimTranscripts,
    aiResponse,
    sessionId,
    error,
    isTtsPlaying,
    startStreaming,
    stopStreaming,
    cancelCurrent,
  };
};