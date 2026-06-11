"""
Deepgram-based streaming ASR service for real-time partial transcriptions.

Purpose:
- Provides ultra-low-latency live subtitles while user is speaking
- Emits partial (interim) and final transcripts for UI feedback
- NOT used for NLU/order processing (Whisper handles that)

Architecture:
- One Deepgram WebSocket connection created per client WebSocket connection
- Processes raw PCM bytes (mono, 16kHz, 16-bit) in small chunks
- Uses Deepgram Nova-3 model with multilingual support

Requires: deepgram-sdk>=6.0.0
"""

import os
import logging
import asyncio
from typing import Optional, Dict, Callable, Any

logger = logging.getLogger(__name__)

# ─── Deepgram SDK v6 imports ───
try:
    from deepgram import (
        DeepgramClient,
        DeepgramClientOptions,
        LiveTranscriptionEvents,
        LiveOptions,
    )
    DEEPGRAM_SDK_AVAILABLE = True
    logger.info("✅ Deepgram SDK v6 imported successfully")
except ImportError as e:
    DEEPGRAM_SDK_AVAILABLE = False
    logger.warning(f"⚠️ Deepgram SDK not available: {e}")


# ─── API Key ───
# Priority: environment variable → settings → hardcoded fallback
def _get_api_key() -> str:
    """Get Deepgram API key from available sources."""
    # 1. Environment variable
    key = os.environ.get("DEEPGRAM_API_KEY", "")
    if key:
        return key

    # 2. App settings (pydantic)
    try:
        from app.config import settings
        if hasattr(settings, "DEEPGRAM_API_KEY") and settings.DEEPGRAM_API_KEY:
            return settings.DEEPGRAM_API_KEY
    except Exception:
        pass

    return ""


DEEPGRAM_API_KEY = _get_api_key()


class DeepgramStreamSession:
    """
    Manages a single Deepgram streaming session for one WebSocket connection.

    Uses Deepgram SDK v6 async live transcription.
    """

    def __init__(
        self,
        session_id: str,
        sample_rate: int = 16000,
        on_partial: Optional[Callable] = None,
        on_final: Optional[Callable] = None,
        on_error: Optional[Callable] = None,
    ):
        self.session_id = session_id
        self.sample_rate = sample_rate
        self.on_partial = on_partial
        self.on_final = on_final
        self.on_error = on_error
        self._connection = None
        self._client = None
        self._is_connected = False

    async def connect(self):
        """Establish Deepgram live transcription connection using SDK v6."""
        if not DEEPGRAM_SDK_AVAILABLE:
            raise RuntimeError(
                "deepgram-sdk not installed. Run: pip install deepgram-sdk>=6.0.0"
            )

        api_key = DEEPGRAM_API_KEY
        if not api_key:
            raise RuntimeError(
                "DEEPGRAM_API_KEY not set. "
                "Set it in your .env file or as an environment variable."
            )

        try:
            # Create Deepgram client (SDK v6)
            config = DeepgramClientOptions(
                verbose=logging.WARNING,
            )
            self._client = DeepgramClient(api_key=api_key, config=config)

            # Create async live transcription connection
            self._connection = self._client.listen.asynclive.v("1")

            # ── Register event handlers ──

            async def on_open(self_conn, open_response, **kwargs):
                logger.info(f"🎤 Deepgram connection opened for session: {self.session_id}")
                self._is_connected = True

            async def on_transcript(self_conn, result, **kwargs):
                try:
                    # SDK v6: result is a LiveResultResponse object
                    channel = result.channel
                    if not channel or not channel.alternatives:
                        return

                    alternative = channel.alternatives[0]
                    transcript = alternative.transcript

                    if not transcript or not transcript.strip():
                        return

                    confidence = alternative.confidence if hasattr(alternative, 'confidence') else None

                    # Check if this is a final or interim result
                    is_final = result.is_final if hasattr(result, 'is_final') else False
                    speech_final = result.speech_final if hasattr(result, 'speech_final') else False

                    if is_final or speech_final:
                        # Final transcript (utterance boundary)
                        if self.on_final:
                            try:
                                self.on_final(transcript, confidence)
                            except Exception as cb_err:
                                logger.error(f"Error in on_final callback: {cb_err}")
                    else:
                        # Partial/interim transcript
                        if self.on_partial:
                            try:
                                self.on_partial(transcript)
                            except Exception as cb_err:
                                logger.error(f"Error in on_partial callback: {cb_err}")

                except Exception as e:
                    logger.error(f"Error processing Deepgram transcript: {e}")

            async def on_error(self_conn, error, **kwargs):
                logger.error(f"Deepgram error for {self.session_id}: {error}")
                if self.on_error:
                    try:
                        self.on_error(error)
                    except Exception:
                        pass

            async def on_close(self_conn, close_response, **kwargs):
                logger.info(f"🔌 Deepgram connection closed for session: {self.session_id}")
                self._is_connected = False

            # Register the event handlers
            self._connection.on(LiveTranscriptionEvents.Open, on_open)
            self._connection.on(LiveTranscriptionEvents.Transcript, on_transcript)
            self._connection.on(LiveTranscriptionEvents.Error, on_error)
            self._connection.on(LiveTranscriptionEvents.Close, on_close)

            # ── Configure live transcription options ──
            options = LiveOptions(
                model="nova-3",
                language="multi",
                smart_format=True,
                interim_results=True,
                endpointing=300,
                encoding="linear16",
                sample_rate=self.sample_rate,
                channels=1,
                punctuate=True,
            )

            # Start the connection
            result = await self._connection.start(options)

            if result is False:
                raise RuntimeError("Deepgram connection start returned False")

            # Give a moment for the open event to fire
            await asyncio.sleep(0.2)

            if not self._is_connected:
                # The on_open callback might not have fired yet — that's OK,
                # we'll set it optimistically
                self._is_connected = True

            logger.info(f"✅ Deepgram live session started for: {self.session_id}")

        except RuntimeError:
            raise
        except Exception as e:
            logger.error(f"Failed to connect Deepgram for {self.session_id}: {e}")
            import traceback
            logger.error(traceback.format_exc())
            self._is_connected = False
            raise RuntimeError(f"Deepgram connection failed: {e}")

    async def send_audio(self, audio_bytes: bytes):
        """Send raw PCM audio bytes to Deepgram for real-time transcription."""
        if self._connection and self._is_connected:
            try:
                await self._connection.send(audio_bytes)
            except Exception as e:
                logger.error(f"Error sending audio to Deepgram: {e}")
                self._is_connected = False

    async def close(self):
        """Close the Deepgram streaming connection."""
        self._is_connected = False
        if self._connection:
            try:
                await self._connection.finish()
            except Exception as e:
                logger.debug(f"Error closing Deepgram connection: {e}")
            self._connection = None
        self._client = None
        logger.info(f"🔌 Deepgram session closed: {self.session_id}")

    @property
    def is_connected(self) -> bool:
        """Check if Deepgram connection is active."""
        return self._is_connected and self._connection is not None


class DeepgramStreamService:
    """
    Manages Deepgram streaming sessions for all active WebSocket connections.

    Lifecycle:
    1. Service initialized once at app startup
    2. WebSocket connects → create_session()
    3. Audio chunks arrive → session.send_audio() → partial/final transcripts via callbacks
    4. WebSocket disconnects → remove_session()
    """

    def __init__(self):
        self._sessions: Dict[str, DeepgramStreamSession] = {}
        self._initialized = True
        logger.info("🔊 Deepgram Stream Service initialized")

    async def create_session(
        self,
        session_id: str,
        sample_rate: int = 16000,
        on_partial: Optional[Callable] = None,
        on_final: Optional[Callable] = None,
        on_error: Optional[Callable] = None,
    ) -> DeepgramStreamSession:
        """Create a new Deepgram streaming session."""
        # Remove existing session if any
        if session_id in self._sessions:
            await self.remove_session(session_id)

        session = DeepgramStreamSession(
            session_id=session_id,
            sample_rate=sample_rate,
            on_partial=on_partial,
            on_final=on_final,
            on_error=on_error,
        )

        await session.connect()
        self._sessions[session_id] = session
        return session

    async def remove_session(self, session_id: str):
        """Close and remove a Deepgram streaming session."""
        session = self._sessions.pop(session_id, None)
        if session:
            await session.close()
            logger.info(f"🗑️ Deepgram session removed: {session_id}")

    async def send_audio(self, session_id: str, audio_bytes: bytes):
        """Send audio to a specific session."""
        session = self._sessions.get(session_id)
        if session and session.is_connected:
            await session.send_audio(audio_bytes)

    @property
    def is_initialized(self) -> bool:
        return self._initialized

    @property
    def active_sessions(self) -> int:
        return len(self._sessions)


# ─── Singleton ───
_deepgram_service: Optional[DeepgramStreamService] = None


def get_deepgram_service() -> DeepgramStreamService:
    """Get or create the global Deepgram service instance."""
    global _deepgram_service

    if _deepgram_service is None:
        if not DEEPGRAM_SDK_AVAILABLE:
            raise RuntimeError(
                "deepgram-sdk not installed. Run: pip install deepgram-sdk>=6.0.0"
            )
        if not DEEPGRAM_API_KEY:
            raise RuntimeError(
                "DEEPGRAM_API_KEY not set. "
                "Set it in your .env file or as an environment variable."
            )
        _deepgram_service = DeepgramStreamService()

    return _deepgram_service