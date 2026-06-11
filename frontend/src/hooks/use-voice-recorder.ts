import { useState, useRef, useCallback, useEffect } from "react";

interface VoiceRecorderState {
  isRecording: boolean;
  isProcessing: boolean;
  isConnected: boolean;
  transcription: string | null;
  liveTranscript: string;
  confidence: number | null;
  error: string | null;
  orderItems: any[];
  aiResponse: string | null;
  isAiSpeaking: boolean;
  isConversationActive: boolean;
  autoRestartRecording: boolean;
  conversationState: string | null;
}

interface VoiceRecorderConfig {
  useWebSocket?: boolean;
  apiEndpoint?: string;
  wsEndpoint?: string;
  onTranscriptionComplete?: (data: any) => void;
  onOrderUpdate?: (orderItems: any[]) => void;
}

export function useVoiceRecorder(config: VoiceRecorderConfig = {}) {
  const baseUrl = process.env.NEXT_PUBLIC_API_BASE_URL || "http://127.0.0.1:8000";
  const wsBaseUrl = process.env.NEXT_PUBLIC_WS_BASE_URL || "ws://127.0.0.1:8000";
  
  const {
    useWebSocket = false,
    apiEndpoint = `${baseUrl}/api/process-voice-order`,
    wsEndpoint = `${wsBaseUrl}/ws/voice-stream`,
    onTranscriptionComplete,
    onOrderUpdate,
  } = config;

  const [state, setState] = useState<VoiceRecorderState>({
    isRecording: false,
    isProcessing: false,
    isConnected: false,
    transcription: null,
    liveTranscript: "",
    confidence: null,
    error: null,
    orderItems: [],
    aiResponse: null,
    isAiSpeaking: false,
    isConversationActive: false, // NEW
    autoRestartRecording: true, // NEW: Default to auto-restart
    conversationState: null, // NEW
  });

  // Add conversation timer ref
  const conversationTimerRef = useRef<NodeJS.Timeout | null>(null);
  const autoRestartTimerRef = useRef<NodeJS.Timeout | null>(null);

  // Refs for WebSocket and media recording
  const wsRef = useRef<WebSocket | null>(null);
  const mediaRecorderRef = useRef<MediaRecorder | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  // Session ID stored in memory (dies on reload)
  const sessionIdRef = useRef<string | null>(null);
  const currentAudioRef = useRef<HTMLAudioElement | null>(null);

  // Play AI response audio
  const playAiResponse = useCallback(
    async (audioUrl: string) => {
      try {
        console.log("🎵 Playing AI response:", audioUrl);

        // Stop any currently playing audio
        if (currentAudioRef.current) {
          currentAudioRef.current.pause();
          currentAudioRef.current = null;
        }

        setState((prev) => ({ ...prev, isAiSpeaking: true }));

        const fullUrl = audioUrl.startsWith("http")
          ? audioUrl
          : `http://localhost:8000${audioUrl}`;
        const audio = new Audio(fullUrl);
        currentAudioRef.current = audio;

        audio.onended = () => {
          console.log("🎵 AI finished speaking");
          setState((prev) => ({ ...prev, isAiSpeaking: false }));
          currentAudioRef.current = null;

          // Auto-restart recording after AI finishes speaking (if conversation is active)
          if (
            state.isConversationActive &&
            state.autoRestartRecording &&
            state.conversationState !== "completed" &&
            state.conversationState !== "checkout"
          ) {
            autoRestartTimerRef.current = setTimeout(() => {
              console.log("🎤 Auto-restarting recording...");
              startRecording();
            }, 1000); // Wait 1 second after AI finishes
          }
        };

        audio.onerror = (e) => {
          console.error("🎵 Audio error:", e);
          setState((prev) => ({ ...prev, isAiSpeaking: false }));
          currentAudioRef.current = null;
        };

        await audio.play();
      } catch (error) {
        console.error("🎵 Error playing AI response:", error);
        setState((prev) => ({ ...prev, isAiSpeaking: false }));
      }
    },
    [
      state.isConversationActive,
      state.autoRestartRecording,
      state.conversationState,
    ]
  );

  // Stop AI response audio
  const stopAiResponse = useCallback(() => {
    if (currentAudioRef.current) {
      currentAudioRef.current.pause();
      currentAudioRef.current = null;
      setState((prev) => ({ ...prev, isAiSpeaking: false }));
    }
  }, []);

  // Stop recording
  const stopRecording = useCallback(() => {
    if (mediaRecorderRef.current && state.isRecording) {
      mediaRecorderRef.current.stop();
      setState((prev) => ({
        ...prev,
        isRecording: false,
        isProcessing: !useWebSocket || !state.isConnected,
      }));

      // Stop all tracks
      if (streamRef.current) {
        streamRef.current.getTracks().forEach((track) => track.stop());
      }
    }
  }, [state.isRecording, useWebSocket, state.isConnected]);

  // Start conversation (continuous mode)
  const startConversation = useCallback(async () => {
    try {
      setState((prev) => ({
        ...prev,
        isConversationActive: true,
        autoRestartRecording: true,
        error: null,
      }));

      console.log("🗣️ Starting continuous conversation...");
      await startRecording();
    } catch (error) {
      setState((prev) => ({
        ...prev,
        error: "Failed to start conversation",
        isConversationActive: false,
      }));
    }
  }, []);

  // Stop conversation
  const stopConversation = useCallback(() => {
    setState((prev) => ({
      ...prev,
      isConversationActive: false,
      autoRestartRecording: false,
    }));

    // Clear timers
    if (conversationTimerRef.current) {
      clearTimeout(conversationTimerRef.current);
    }
    if (autoRestartTimerRef.current) {
      clearTimeout(autoRestartTimerRef.current);
    }

    // Stop current recording
    if (state.isRecording) {
      stopRecording();
    }

    // Stop AI audio
    stopAiResponse();

    console.log("🗣️ Conversation stopped");
  }, [state.isRecording, stopRecording, stopAiResponse]);

  // Initialize WebSocket connection
  const connectWebSocket = useCallback(() => {
    if (!useWebSocket) return;

    try {
      const sessionId = `session_${Date.now()}_${Math.random()
        .toString(36)
        .substr(2, 9)}`;
      sessionIdRef.current = sessionId;

      wsRef.current = new WebSocket(`${wsEndpoint}/${sessionId}`);

      wsRef.current.onopen = () => {
        setState((prev) => ({ ...prev, isConnected: true, error: null }));
        console.log("WebSocket connected");
      };

      wsRef.current.onclose = () => {
        setState((prev) => ({ ...prev, isConnected: false }));
        console.log("WebSocket disconnected");
      };

      wsRef.current.onerror = (error) => {
        setState((prev) => ({
          ...prev,
          isConnected: false,
          error: "WebSocket connection failed. Using HTTP mode.",
        }));
        console.error("WebSocket error:", error);
      };

      wsRef.current.onmessage = (event) => {
        try {
          const message = JSON.parse(event.data);
          handleWebSocketMessage(message);
        } catch (error) {
          console.error("Error parsing WebSocket message:", error);
        }
      };
    } catch (error) {
      setState((prev) => ({
        ...prev,
        error: "Failed to establish WebSocket connection",
        isConnected: false,
      }));
    }
  }, [useWebSocket, wsEndpoint]);

  // Handle WebSocket messages
  const handleWebSocketMessage = useCallback(
    (message: any) => {
      switch (message.type) {
        case "connection_established":
          console.log("WebSocket connection established:", message);
          break;

        case "partial_transcription":
          setState((prev) => ({
            ...prev,
            liveTranscript: message.data.text,
            confidence: message.data.confidence,
            error: null,
          }));
          break;

        case "transcription_processed":
          setState((prev) => ({
            ...prev,
            transcription: message.data.transcription,
            liveTranscript: message.data.transcription,
            confidence: message.data.intent?.confidence || null,
            isProcessing: false,
          }));

          // Call callback if provided
          if (onTranscriptionComplete) {
            onTranscriptionComplete(message.data);
          }
          break;

        case "live_order_update":
          setState((prev) => ({
            ...prev,
            orderItems: message.data.items,
          }));

          // Call callback if provided
          if (onOrderUpdate) {
            onOrderUpdate(message.data.items);
          }
          break;

        case "ai_response":
          setState((prev) => ({
            ...prev,
            aiResponse: message.data.text,
          }));

          // Auto-play AI response if audio URL provided
          if (message.data.audio_url) {
            playAiResponse(message.data.audio_url);
          }
          break;

        case "recording_started":
          console.log("Recording started on server");
          break;

        case "recording_stopped":
          setState((prev) => ({ ...prev, isProcessing: true }));
          break;

        case "order_confirmed":
          console.log("Order confirmed:", message.data);
          break;

        case "error":
          setState((prev) => ({
            ...prev,
            error: message.message,
            isProcessing: false,
          }));
          break;

        default:
          console.log("Unknown WebSocket message:", message);
      }
    },
    [onTranscriptionComplete, onOrderUpdate, playAiResponse]
  );

  // Send WebSocket command
  const sendWebSocketCommand = useCallback((command: any) => {
    if (wsRef.current?.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify(command));
    }
  }, []);

  // Start recording (WebSocket or HTTP mode)
  const startRecording = useCallback(async () => {
    try {
      setState((prev) => ({
        ...prev,
        error: null,
        liveTranscript: "",
        transcription: null,
        aiResponse: null,
      }));

      // Stop any playing AI audio
      stopAiResponse();

      // Request microphone access
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          echoCancellation: true,
          noiseSuppression: true,
          sampleRate: 16000,
        },
      });

      streamRef.current = stream;

      if (useWebSocket && state.isConnected) {
        // WebSocket mode - real-time streaming
        await startWebSocketRecording(stream);
      } else {
        // HTTP mode - traditional recording
        await startHttpRecording(stream);
      }

      setState((prev) => ({ ...prev, isRecording: true }));
    } catch (error) {
      setState((prev) => ({
        ...prev,
        error: "Failed to access microphone. Please check permissions.",
      }));
    }
  }, [useWebSocket, state.isConnected, stopAiResponse]);

  // WebSocket recording
  const startWebSocketRecording = useCallback(
    async (stream: MediaStream) => {
      try {
        // Send start recording command
        sendWebSocketCommand({ type: "start_recording" });

        // Create MediaRecorder for streaming
        const mediaRecorder = new MediaRecorder(stream, {
          mimeType: "audio/webm;codecs=opus",
        });

        mediaRecorder.ondataavailable = (event) => {
          if (
            event.data.size > 0 &&
            wsRef.current?.readyState === WebSocket.OPEN
          ) {
            wsRef.current.send(event.data);
          }
        };

        mediaRecorder.onstop = () => {
          sendWebSocketCommand({ type: "stop_recording" });
        };

        mediaRecorderRef.current = mediaRecorder;
        mediaRecorder.start(250); // Send chunks every 250ms
      } catch (error) {
        console.error("WebSocket recording error:", error);
        throw error;
      }
    },
    [sendWebSocketCommand]
  );

  // HTTP recording (fallback)
  const startHttpRecording = useCallback(async (stream: MediaStream) => {
    try {
      chunksRef.current = [];

      const mediaRecorder = new MediaRecorder(stream, {
        mimeType: "audio/webm;codecs=opus",
      });

      mediaRecorder.ondataavailable = (event) => {
        if (event.data.size > 0) {
          chunksRef.current.push(event.data);
        }
      };

      mediaRecorder.onstop = async () => {
        const audioBlob = new Blob(chunksRef.current, { type: "audio/webm" });
        await processAudioBlob(audioBlob);
      };

      mediaRecorderRef.current = mediaRecorder;
      mediaRecorder.start();
    } catch (error) {
      console.error("HTTP recording error:", error);
      throw error;
    }
  }, []);

  // Process audio blob (HTTP mode) with session management
  const processAudioBlob = useCallback(
    async (audioBlob: Blob) => {
      try {
        console.log("🎤 Processing audio blob:", audioBlob.size, "bytes");
        console.log("🎤 API Endpoint:", apiEndpoint);

        // First, check if backend is running
        const backendUrls = [
          "http://localhost:8000",
          "http://127.0.0.1:8000",
          "http://0.0.0.0:8000"
        ];

        let workingUrl = null;
        for (const url of backendUrls) {
          try {
            const healthResponse = await fetch(`${url}/api/health`, {
              method: "GET",
              signal: AbortSignal.timeout(3000)
            });
            if (healthResponse.ok) {
              workingUrl = url;
              console.log(`✅ Backend found at: ${url}`);
              break;
            }
          } catch (e) {
            console.log(`❌ Backend not accessible at: ${url}`);
          }
        }

        if (!workingUrl) {
          throw new Error("Backend server is not running. Please start the backend server first.");
        }

        // Use the working URL for the actual request
        const endpoint = `${workingUrl}/api/process-voice-order`;
        console.log("🎤 Using endpoint:", endpoint);

        const formData = new FormData();
        formData.append("audio", audioBlob, "recording.webm");
        // Attach session ID if available
        if (sessionIdRef.current) {
          formData.append("session_id", sessionIdRef.current);
        }

        const response = await fetch(endpoint, {
          method: "POST",
          body: formData,
          signal: AbortSignal.timeout(600000),
        });

        if (!response.ok) {
          const errorText = await response.text();
          throw new Error(`HTTP ${response.status}: ${errorText}`);
        }

        const result = await response.json();
        console.log("🎤 Voice processing result:", result);

        // Store session ID from response if present
        if (result.session_id && result.session_id !== sessionIdRef.current) {
          sessionIdRef.current = result.session_id;
          console.log("Session ID updated:", result.session_id);

          // NEW: broadcast session id so other components can subscribe
          try {
            window.dispatchEvent(
              new CustomEvent("qs:session", { detail: { sessionId: result.session_id } })
            );
            // Optional: persist for page reload
            localStorage.setItem("qs_session_id", result.session_id);
          } catch {}
        }

        setState((prev) => ({
          ...prev,
          isProcessing: false,
          transcription: result.transcription,
          liveTranscript: result.transcription,
          confidence: result.confidence,
          aiResponse: result.ai_response,
          orderItems: result.order_items || [],
          conversationState: result.conversation_state,
          error: null,
        }));

        // Call callbacks
        if (onTranscriptionComplete) {
          onTranscriptionComplete(result);
        }
        if (onOrderUpdate && result.order_items) {
          onOrderUpdate(result.order_items);
        }

        // Auto-play AI response
        if (result.ai_audio_url) {
          console.log("🎵 AI audio URL received:", result.ai_audio_url);
          const fullAudioUrl = `${workingUrl}${result.ai_audio_url}`;
          await playAiResponse(fullAudioUrl);
        }

        // Check if conversation should end
        if (result.conversation_state === "completed") {
          setState((prev) => ({ ...prev, isConversationActive: false }));
        }
      } catch (error) {
        console.error("🎤 Audio processing error:", error);
        let errorMessage = "Unknown error";
        if (error instanceof Error) {
          if (error.message.includes("Failed to fetch") || error.message.includes("CONNECTION_REFUSED")) {
            errorMessage = "❌ Cannot connect to backend server.\n\nPlease:\n1. Start the backend server: cd backend && python main_demo.py\n2. Check if running on http://localhost:8000";
          } else if (error.name === "AbortError") {
            errorMessage = "Request timed out. Please try again.";
          } else {
            errorMessage = error.message;
          }
        }
        setState((prev) => ({
          ...prev,
          isProcessing: false,
          error: errorMessage,
        }));
      }
    },
    [apiEndpoint, onTranscriptionComplete, onOrderUpdate, playAiResponse]
  );

  // Reset recording state
  const resetRecording = useCallback(() => {
    // Stop any playing audio
    stopAiResponse();

    setState((prev) => ({
      ...prev,
      isRecording: false,
      isProcessing: false,
      transcription: null,
      liveTranscript: "",
      confidence: null,
      error: null,
      orderItems: [],
      aiResponse: null,
      isAiSpeaking: false,
    }));

    // Clear audio chunks
    chunksRef.current = [];
  }, [stopAiResponse]);

  // Confirm order (WebSocket mode)
  const confirmOrder = useCallback(async () => {
    try {
      setState((prev) => ({ ...prev, isProcessing: true }));

      // Find working backend URL
      const backendUrls = ["http://localhost:8000", "http://127.0.0.1:8000"];
      let workingUrl = null;
      
      for (const url of backendUrls) {
        try {
          const healthResponse = await fetch(`${url}/api/health`, {
            method: "GET",
            signal: AbortSignal.timeout(3000)
          });
          
          if (healthResponse.ok) {
            workingUrl = url;
            break;
          }
        } catch (e) {
          console.log(`Confirm: Backend not accessible at: ${url}`);
        }
      }

      if (!workingUrl) {
        throw new Error("Backend server is not running");
      }

      // Send confirmation to API
      const response = await fetch(`${workingUrl}/api/chat`, {
        method: "POST",
        headers: { "Content-Type": "application/x-www-form-urlencoded" },
        body: new URLSearchParams({
          message: "yes confirm my order",
          session_id: "voice_demo_session",
        }),
        signal: AbortSignal.timeout(15000),
      });

      if (response.ok) {
        const result = await response.json();
        setState((prev) => ({
          ...prev,
          isProcessing: false,
          aiResponse: result.ai_response,
          conversationState: "completed",
          isConversationActive: false,
        }));

        // Play confirmation response
        if (result.ai_response) {
          // Generate TTS for confirmation
          const ttsResponse = await fetch(`${workingUrl}/api/text-to-speech`, {
            method: "POST",
            headers: {
              "Content-Type": "application/json",
            },
            body: JSON.stringify({ text: result.ai_response }),
            signal: AbortSignal.timeout(15000),
          });

          if (ttsResponse.ok) {
            const audioBlob = await ttsResponse.blob();
            const audioUrl = URL.createObjectURL(audioBlob);
            await playAiResponse(audioUrl);
          }
        }
      } else {
        const errorText = await response.text();
        throw new Error(`Confirmation failed: ${response.status} - ${errorText}`);
      }
    } catch (error) {
      console.error("Order confirmation error:", error);
      setState((prev) => ({
        ...prev,
        isProcessing: false,
        error: `Failed to confirm order: ${error instanceof Error ? error.message : "Unknown error"}`,
      }));
    }
  }, [playAiResponse]);

  // Clear order (WebSocket mode)
  const clearOrder = useCallback(() => {
    if (useWebSocket && state.isConnected) {
      sendWebSocketCommand({ type: "clear_order" });
    }
    setState((prev) => ({
      ...prev,
      orderItems: [],
      liveTranscript: "",
      transcription: null,
      aiResponse: null,
    }));
  }, [useWebSocket, state.isConnected, sendWebSocketCommand]);

  // Test TTS function
  const testTTS = useCallback(
    async (text: string = "Hello! This is a test of the voice assistant.") => {
      try {
        setState((prev) => ({ ...prev, isProcessing: true }));

        // Check backend availability first
        const backendUrls = [
          "http://localhost:8000",
          "http://127.0.0.1:8000"
        ];

        let workingUrl = null;
        for (const url of backendUrls) {
          try {
            const healthResponse = await fetch(`${url}/api/health`, {
              method: "GET",
              signal: AbortSignal.timeout(3000)
            });
            
            if (healthResponse.ok) {
              workingUrl = url;
              break;
            }
          } catch (e) {
            console.log(`TTS: Backend not accessible at: ${url}`);
          }
        }

        if (!workingUrl) {
          throw new Error("Backend server is not running");
        }

        const response = await fetch(`${workingUrl}/api/text-to-speech`, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
          },
          body: JSON.stringify({ text }),
          signal: AbortSignal.timeout(15000), // 15 second timeout
        });

        if (response.ok) {
          const audioBlob = await response.blob();
          const audioUrl = URL.createObjectURL(audioBlob);
          await playAiResponse(audioUrl);
        } else {
          const errorText = await response.text();
          throw new Error(`TTS failed: ${response.status} - ${errorText}`);
        }
      } catch (error) {
        console.error("TTS test error:", error);
        setState((prev) => ({
          ...prev,
          error: `TTS test failed: ${error instanceof Error ? error.message : "Unknown error"}`,
        }));
      } finally {
        setState((prev) => ({ ...prev, isProcessing: false }));
      }
    },
    [playAiResponse]
  );

  // Send a chat message via backend and play TTS provided by backend (no recording/transcription)
  const sendChatMessage = useCallback(
    async (message: string, opts?: { sessionId?: string }) => {
      try {
        setState((prev) => ({ ...prev, isProcessing: true, error: null }));

        // Find working backend URL (same as normal flow)
        const backendUrls = ["http://localhost:8000", "http://127.0.0.1:8000", "http://0.0.0.0:8000"];
        let workingUrl: string | null = null;
        for (const url of backendUrls) {
          try {
            const healthResponse = await fetch(`${url}/api/health`, {
              method: "GET",
              signal: AbortSignal.timeout(3000),
            });
            if (healthResponse.ok) {
              workingUrl = url;
              break;
            }
          } catch {
            // try next
          }
        }
        if (!workingUrl) throw new Error("Backend server is not running");

        // Resolve session id
        const sid =
          opts?.sessionId ||
          sessionIdRef.current ||
          (typeof window !== "undefined" ? localStorage.getItem("qs_session_id") : null);

        if (!sid) throw new Error("Missing session id for chat");

        // Send message to backend; backend will hit OpenRouter and its own TTS, then return ai_audio_url
        const response = await fetch(`${workingUrl}/api/chat`, {
          method: "POST",
          headers: { "Content-Type": "application/x-www-form-urlencoded" },
          body: new URLSearchParams({ message, session_id: sid }),
          signal: AbortSignal.timeout(15000),
        });
        if (!response.ok) {
          const errorText = await response.text();
          throw new Error(`Chat failed: ${response.status} - ${errorText}`);
        }

        const chat = await response.json().catch(() => ({} as any));

        // Persist session id if backend returns/updates it
        if (chat.session_id && chat.session_id !== sessionIdRef.current) {
          sessionIdRef.current = chat.session_id;
          try {
            localStorage.setItem("qs_session_id", chat.session_id);
            window.dispatchEvent(new CustomEvent("qs:session", { detail: { sessionId: chat.session_id } }));
          } catch {}
        }

        // Update AI response (no transcription)
        setState((prev) => ({
          ...prev,
          aiResponse: chat.ai_response ?? prev.aiResponse,
        }));

        // Play backend-provided audio URL exactly like normal flow
        if (chat.ai_audio_url) {
          const fullAudioUrl =
            String(chat.ai_audio_url).startsWith("http")
              ? String(chat.ai_audio_url)
              : `${workingUrl}${String(chat.ai_audio_url)}`;
          await playAiResponse(fullAudioUrl);
        }

        setState((prev) => ({ ...prev, isProcessing: false }));
        return chat;
      } catch (error) {
        setState((prev) => ({
          ...prev,
          isProcessing: false,
          error: error instanceof Error ? error.message : "Chat error",
        }));
        throw error;
      }
    },
    [playAiResponse]
  );

  // Initialize WebSocket on mount
  useEffect(() => {
    if (useWebSocket) {
      connectWebSocket();
    }

    // Cleanup on unmount
    return () => {
      if (wsRef.current) {
        wsRef.current.close();
      }
      if (streamRef.current) {
        streamRef.current.getTracks().forEach((track) => track.stop());
      }
      if (currentAudioRef.current) {
        currentAudioRef.current.pause();
      }
    };
  }, [useWebSocket, connectWebSocket]);

  // Auto-reconnect WebSocket
  useEffect(() => {
    if (
      useWebSocket &&
      !state.isConnected &&
      wsRef.current?.readyState === WebSocket.CLOSED
    ) {
      const reconnectTimer = setTimeout(() => {
        console.log("Attempting to reconnect WebSocket...");
        connectWebSocket();
      }, 3000);

      return () => clearTimeout(reconnectTimer);
    }
  }, [useWebSocket, state.isConnected, connectWebSocket]);

  return {
    // State
    ...state,
    // Actions
    startRecording,
    stopRecording,
    resetRecording,
    confirmOrder,
    clearOrder,
    playAiResponse,
    stopAiResponse,
    testTTS,
    // Connection management
    connectWebSocket,
    // Utilities
    isWebSocketMode: useWebSocket && state.isConnected,
    isHttpMode: !useWebSocket || !state.isConnected,
    // NEW: Conversation controls
    startConversation,
    stopConversation,
    // NEW: Expose session id read-only
    getSessionId: () => sessionIdRef.current,
    // NEW: Chat pipeline without recording/transcription
    sendChatMessage,
  };
}

export type { VoiceRecorderState, VoiceRecorderConfig };
