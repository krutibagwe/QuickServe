/**
 * Real-time audio streaming client using WebSocket.
 * Captures microphone audio and streams PCM chunks to the server.
 */

const STREAM_CONFIG = {
  sampleRate: 16000,
  channels: 1,
  sampleWidth: 2,
  chunkSize: 4096,
  wsUrl: "ws://localhost:8000/ws/audio-stream",
  language: "english",
  ttsVoice: null,
};

class AudioStreamClient {
  constructor(options = {}) {
    this.config = { ...STREAM_CONFIG, ...options };
    this.ws = null;
    this.audioContext = null;
    this.mediaStream = null;
    this.scriptProcessor = null;
    this.isStreaming = false;
    this.sessionId = options.sessionId || null;

    // Echo prevention
    this.isTtsPlaying = false;

    // Track if we sent stop and are waiting for server to finish
    this._waitingForServerDone = false;
    this._stopTimeout = null;

    // Callbacks
    this.onListening = options.onListening || (() => {});
    this.onVad = options.onVad || (() => {});
    this.onProcessing = options.onProcessing || (() => {});
    this.onTranscript = options.onTranscript || (() => {});
    this.onAiResponse = options.onAiResponse || (() => {});
    this.onOrderUpdate = options.onOrderUpdate || (() => {});
    this.onPaymentRequired = options.onPaymentRequired || (() => {});
    this.onTts = options.onTts || (() => {});
    this.onTtsStart = options.onTtsStart || (() => {});
    this.onTtsEnd = options.onTtsEnd || (() => {});
    this.onError = options.onError || (() => {});
    this.onStopped = options.onStopped || (() => {});
  }

  async start() {
    if (this.isStreaming) {
      console.warn("Already streaming");
      return;
    }

    this._waitingForServerDone = false;

    try {
      await this._connectWebSocket();

      this.mediaStream = await navigator.mediaDevices.getUserMedia({
        audio: {
          sampleRate: this.config.sampleRate,
          channelCount: this.config.channels,
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
        },
      });

      this.audioContext = new AudioContext({ sampleRate: this.config.sampleRate });
      const source = this.audioContext.createMediaStreamSource(this.mediaStream);

      this.scriptProcessor = this.audioContext.createScriptProcessor(
        this.config.chunkSize,
        1,
        1
      );

      this.scriptProcessor.onaudioprocess = (event) => {
        if (!this.isStreaming || this.isTtsPlaying || this._waitingForServerDone) return;
        if (!this.ws || this.ws.readyState !== WebSocket.OPEN) return;

        const inputData = event.inputBuffer.getChannelData(0);
        const pcmData = new Int16Array(inputData.length);
        for (let i = 0; i < inputData.length; i++) {
          const s = Math.max(-1, Math.min(1, inputData[i]));
          pcmData[i] = s < 0 ? s * 0x8000 : s * 0x7fff;
        }
        this.ws.send(pcmData.buffer);
      };

      source.connect(this.scriptProcessor);
      this.scriptProcessor.connect(this.audioContext.destination);

      this.isStreaming = true;
      console.log("🎙️ Audio streaming started");
    } catch (error) {
      console.error("Failed to start audio streaming:", error);
      this._cleanup();
      throw error;
    }
  }

  /**
   * Stop streaming: sends stop command and waits for the server to finish
   * processing (Whisper + AI + TTS) before closing the WebSocket.
   */
  stop() {
    if (!this.isStreaming && !this.ws) {
      return;
    }

    console.log("🛑 Stopping audio stream...");

    // Stop capturing audio immediately (no more chunks sent)
    this._stopAudioCapture();
    this.isStreaming = false;

    // Send stop command — but keep WebSocket OPEN for the server's response
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      try {
        this.ws.send(JSON.stringify({ type: "stop" }));
        this._waitingForServerDone = true;
        console.log("📤 Stop sent, waiting for server to finish processing...");

        // Safety timeout: force-close if server doesn't respond within 45s
        // (Whisper can take 10-15s, AI 2-5s, TTS 3-5s)
        this._stopTimeout = setTimeout(() => {
          console.warn("⏱️ Server response timeout, force closing");
          this._forceClose();
        }, 300000); // 5 minutes
      } catch (e) {
        console.error("Error sending stop:", e);
        this._forceClose();
      }
    } else {
      this._forceClose();
    }
  }

  /** Immediate close without waiting for server. */
  cancel() {
    this._forceClose();
  }

  _forceClose() {
    if (this._stopTimeout) {
      clearTimeout(this._stopTimeout);
      this._stopTimeout = null;
    }
    this._waitingForServerDone = false;
    this._stopAudioCapture();

    if (this.ws) {
      try {
        this.ws.close();
      } catch (e) {
        // ignore
      }
      this.ws = null;
    }

    this.isStreaming = false;
    this.onStopped();
  }

  _stopAudioCapture() {
    if (this.scriptProcessor) {
      try {
        this.scriptProcessor.disconnect();
      } catch (e) {
        // ignore
      }
      this.scriptProcessor = null;
    }

    if (this.mediaStream) {
      this.mediaStream.getTracks().forEach((track) => track.stop());
      this.mediaStream = null;
    }

    if (this.audioContext && this.audioContext.state !== "closed") {
      try {
        this.audioContext.close();
      } catch (e) {
        // ignore
      }
      this.audioContext = null;
    }
  }

  _connectWebSocket() {
    return new Promise((resolve, reject) => {
      this.ws = new WebSocket(this.config.wsUrl);

      this.ws.onopen = () => {
        console.log("🔌 WebSocket connected");
        const language = this.config.language || "english";
        const ttsVoice =
          this.config.ttsVoice ||
          (language === "hindi"
            ? "hi-IN-SwaraNeural"
            : language === "marathi"
              ? "mr-IN-AarohiNeural"
              : "en-US-AriaNeural");

        this.ws.send(
          JSON.stringify({
            type: "start",
            session_id: this.sessionId,
            language,
            tts_voice: ttsVoice,
            config: {
              sample_rate: this.config.sampleRate,
              channels: this.config.channels,
              sample_width: this.config.sampleWidth,
            },
          })
        );
      };

      this.ws.onmessage = (event) => {
        try {
          const data = JSON.parse(event.data);
          this._handleMessage(data);

          if (data.type === "listening" && !this.isStreaming) {
            this.sessionId = data.session_id;
            resolve();
          }
        } catch (e) {
          console.error("Failed to parse WS message:", e);
        }
      };

      this.ws.onerror = (error) => {
        console.error("WebSocket error:", error);
        this.onError({ message: "WebSocket connection error" });
        reject(error);
      };

      this.ws.onclose = (event) => {
        console.log("🔌 WebSocket closed:", event.code, event.reason);
        if (this._stopTimeout) {
          clearTimeout(this._stopTimeout);
          this._stopTimeout = null;
        }
        this.isStreaming = false;
        this._waitingForServerDone = false;
        this.onStopped();
      };

      setTimeout(() => {
        if (this.ws && this.ws.readyState === WebSocket.CONNECTING) {
          this.ws.close();
          reject(new Error("WebSocket connection timeout"));
        }
      }, 10000);
    });
  }

  _handleMessage(data) {
    switch (data.type) {
      case "listening":
        this.onListening(data);
        break;

      case "vad":
        this.onVad(data);
        break;

      case "processing":
        this.onProcessing(data);
        break;

      case "transcript":
        this.onTranscript(data);
        break;

      case "ai_response":
        this.onAiResponse(data);
        break;

      case "order_update":
        this.onOrderUpdate(data);
        break;

      case "payment_required":
        this.onPaymentRequired(data);
        break;

      case "payment_status":
        this.onPaymentRequired(data);
        break;

      case "tts_start":
        this.isTtsPlaying = true;
        console.log("🔇 TTS starting — mic paused");
        this.onTtsStart(data);
        break;

      case "tts_audio":
        console.log("🔊 TTS audio received");
        this.onTts(data);
        this._playTtsAudio(data.audio, data.format || "mp3");
        break;

      case "tts_end":
        this.isTtsPlaying = false;
        console.log("🔊 TTS ended (no audio)");
        this.onTtsEnd(data);
        // If we were stopping, close now
        if (this._waitingForServerDone) {
          this._forceClose();
        }
        break;

      case "stream_stopped":
        // Server confirmed it finished processing after our stop command.
        // If TTS is playing, wait for it to finish; otherwise close now.
        console.log("✅ Server finished processing");
        if (!this.isTtsPlaying) {
          this._forceClose();
        }
        // If TTS is still playing, _playTtsAudio.onended will call _forceClose
        break;

      case "error":
        this.onError(data);
        break;

      default:
        console.log("Unknown message type:", data.type);
    }
  }

  async _playTtsAudio(base64Audio, format = "mp3") {
    try {
      const binaryStr = atob(base64Audio);
      const bytes = new Uint8Array(binaryStr.length);
      for (let i = 0; i < binaryStr.length; i++) {
        bytes[i] = binaryStr.charCodeAt(i);
      }

      const audioCtx = new AudioContext();
      const audioBuffer = await audioCtx.decodeAudioData(bytes.buffer);
      const sourceNode = audioCtx.createBufferSource();
      sourceNode.buffer = audioBuffer;
      sourceNode.connect(audioCtx.destination);

      sourceNode.onended = () => {
        console.log("🔊 TTS playback finished — resuming mic");
        this.isTtsPlaying = false;
        this.onTtsEnd({});

        // Tell server playback is done
        if (this.ws && this.ws.readyState === WebSocket.OPEN) {
          this.ws.send(JSON.stringify({ type: "client_tts_done" }));
        }

        // If we were stopping, now we can close
        if (this._waitingForServerDone) {
          this._forceClose();
        }

        audioCtx.close().catch(() => {});
      };

      sourceNode.start();
      console.log("🔊 Playing TTS audio...");
    } catch (e) {
      console.error("Failed to play TTS audio:", e);
      this.isTtsPlaying = false;
      this.onTtsEnd({});

      if (this.ws && this.ws.readyState === WebSocket.OPEN) {
        this.ws.send(JSON.stringify({ type: "client_tts_done" }));
      }

      if (this._waitingForServerDone) {
        this._forceClose();
      }
    }
  }

  _cleanup() {
    this._stopAudioCapture();
    if (this.ws) {
      try { this.ws.close(); } catch (e) { /* ignore */ }
      this.ws = null;
    }
  }
}

export default AudioStreamClient;