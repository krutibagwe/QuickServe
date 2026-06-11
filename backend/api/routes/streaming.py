"""
WebSocket endpoint for real-time audio streaming.
Browser sends PCM audio chunks → server processes with Whisper + LLM + TTS

AUDIO FLOW:
- Whisper: final transcription after silence (high accuracy)
- LLM (OpenRouter): single call handles response, cart state, order confirmation

ECHO PREVENTION:
- Server sends "tts_start" before TTS audio → client pauses mic capture
- Server sends "tts_end" after TTS audio → client resumes mic capture
- Server ignores audio chunks while TTS is being generated
"""

import asyncio
import base64
import json
import logging
import os
import re
import uuid
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from starlette.websockets import WebSocketState
from services.audio_stream_service import audio_stream_service, StreamConfig

logger = logging.getLogger(__name__)

router = APIRouter()


from datetime import datetime

def _sanitize_for_json(obj):
    """Recursively convert datetime objects to ISO strings for JSON serialization."""
    if isinstance(obj, datetime):
        return obj.isoformat()
    elif isinstance(obj, dict):
        return {k: _sanitize_for_json(v) for k, v in obj.items()}
    elif isinstance(obj, list):
        return [_sanitize_for_json(i) for i in obj]
    return obj


def _ws_is_open(websocket: WebSocket) -> bool:
    """Check if WebSocket is still open."""
    return websocket.client_state == WebSocketState.CONNECTED


async def _safe_send_json(websocket: WebSocket, data: dict):
    """Send JSON to WebSocket, ignoring errors if connection is closed."""
    try:
        if _ws_is_open(websocket):
            await websocket.send_json(_sanitize_for_json(data)) 
    except Exception as e:
        logger.warning(f"_safe_send_json failed: {e}")


@router.websocket("/ws/audio-stream")
async def audio_stream_websocket(websocket: WebSocket):
    """
    WebSocket endpoint for real-time audio streaming.
    
    Whisper → LLM (via process_turn) → TTS

    Protocol
    --------
    Client → Server:
        1. JSON  {"type":"start", "session_id":"...", "config":{...}}
        2. Binary raw PCM chunks (16-bit, 16 kHz, mono)
        3. JSON  {"type":"stop"}

    Server → Client:
        "listening"          – ready for audio
        "processing"         – Whisper transcription starting
        "transcript"         – Whisper recognized text
        "ai_response"        – LLM response + order data
        "order_update"       – cart state sync
        "payment_required"   – payment details for popup/QR flow
        "tts_start"          – TTS audio about to play (client should pause mic)
        "tts_audio"          – TTS audio data (base64)
        "tts_end"            – TTS done (client should resume mic)
        "vad"                – voice-activity feedback
    """
    await websocket.accept()
    logger.info("WebSocket connection accepted")

    ws_session_id = None
    stream_session = None
    mongo_session_id = None
    tts_playing = False
    selected_language = "english"
    selected_tts_voice = None

    try:
        # ── Wait for start message ──
        init_raw = await websocket.receive_text()
        init_data = json.loads(init_raw)

        if init_data.get("type") != "start":
            await websocket.close(code=4000, reason="Expected start message")
            return

        mongo_session_id = init_data.get("session_id")
        selected_language = (init_data.get("language") or "english").strip().lower()
        selected_tts_voice = init_data.get("tts_voice")
        ws_session_id = str(uuid.uuid4())

        client_config = init_data.get("config", {})
        config = StreamConfig(
            sample_rate=client_config.get("sample_rate", 16000),
            channels=client_config.get("channels", 1),
            sample_width=client_config.get("sample_width", 2),
            silence_threshold=client_config.get("silence_threshold", 0.01),
            silence_duration=client_config.get("silence_duration", 0.8),
            min_speech_duration=client_config.get("min_speech_duration", 0.3),
        )

        stream_session = audio_stream_service.create_session(ws_session_id, config)

        # ── Create or retrieve MongoDB session ──
        if not mongo_session_id:
            try:
                from services.mongodb_session_manager import mongodb_session_manager
                from services.menu_service import menu_service
                menu_version = menu_service.get_cache_version()
                session = await mongodb_session_manager.get_or_create_session(None, menu_version)
                mongo_session_id = session["session_id"]
            except Exception as e:
                logger.warning(f"Could not create MongoDB session: {e}")
                mongo_session_id = ws_session_id

        # ── Send listening acknowledgement ──
        await _safe_send_json(websocket, {
            "type": "listening",
            "session_id": mongo_session_id,
            "ws_session_id": ws_session_id,
        })

        # ── Main message loop ──
        while True:
            message = await websocket.receive()

            # ── Text messages (JSON commands) ──
            if "text" in message:
                data = json.loads(message["text"])
                msg_type = data.get("type")

                if msg_type == "stop":
                    logger.info(f"Client requested stop for session {ws_session_id}")
                    # Process any remaining audio before closing — DO NOT break yet
                    if _ws_is_open(websocket):
                        tts_generated = await _process_and_respond(
                            websocket,
                            stream_session,
                            mongo_session_id,
                            language=selected_language,
                            tts_voice=selected_tts_voice,
                        )
                        if tts_generated:
                            tts_playing = True
                        await _safe_send_json(websocket, {"type": "stream_stopped"})
                    break

                elif msg_type == "client_tts_done":
                    tts_playing = False
                    logger.info(f"Client TTS done for session {ws_session_id}")
                    await _safe_send_json(websocket, {"type": "listening"})
                    continue

            # ── Binary messages (audio chunks) ──
            elif "bytes" in message:
                chunk = message["bytes"]

                if tts_playing:
                    continue

                # ─── VAD + Buffer accumulation for Whisper ───
                result = audio_stream_service.process_chunk(stream_session, chunk)

                # Throttled VAD feedback
                if stream_session.chunks_received % 5 == 0:
                    await _safe_send_json(websocket, {
                        "type": "vad",
                        "is_speaking": result.get("is_speaking", False),
                        "rms": result.get("rms", 0),
                        "buffer_duration": result.get("buffer_duration", 0),
                    })

                # Silence detected → trigger Whisper + AI pipeline
                should_process = result.get("action") == "transcribe" or result.get("should_process", False)
                if should_process and not tts_playing:
                    tts_generated = await _process_and_respond(
                        websocket,
                        stream_session,
                        mongo_session_id,
                        language=selected_language,
                        tts_voice=selected_tts_voice,
                    )
                    if tts_generated:
                        tts_playing = True

    except WebSocketDisconnect:
        logger.info(f"WebSocket disconnected: {ws_session_id}")
    except Exception as e:
        logger.error(f"WebSocket error for {ws_session_id}: {e}")
        try:
            await websocket.close(code=4500, reason=str(e)[:120])
        except Exception:
            pass
    finally:
        # ── Cleanup ──
        if ws_session_id:
            try:
                audio_stream_service.remove_session(ws_session_id)
            except Exception:
                pass

        logger.info(f"Session cleaned up: {ws_session_id}")


async def _stream_tts_to_client(
    websocket: WebSocket,
    text: str,
    language: str = "english",
    tts_voice: Optional[str] = None,
) -> None:
    """Stream TTS audio chunks over WebSocket.

    Sends each chunk as ``tts_audio_chunk`` for progressive playback by new
    clients, then sends the combined audio as a single ``tts_audio`` message
    for backward compatibility with legacy clients.  Always finishes with
    ``tts_audio_end``.
    """
    try:
        from services.tts_service import tts_service

        if not tts_service.initialized:
            await tts_service.initialize()

        # Signal client to pause mic capture
        await _safe_send_json(websocket, {"type": "tts_start"})

        audio_buffer = bytearray()
        chunk_count = 0

        async for audio_chunk in tts_service.stream_speak_text(
            text, language, tts_voice
        ):
            if not _ws_is_open(websocket):
                logger.warning("WebSocket closed during TTS streaming")
                break

            audio_buffer.extend(audio_chunk)

            # Progressive chunk for new clients
            chunk_b64 = base64.b64encode(audio_chunk).decode("utf-8")
            await _safe_send_json(websocket, {
                "type": "tts_audio_chunk",
                "audio": chunk_b64,
                "seq": chunk_count,
                "format": "mp3",
            })
            chunk_count += 1

        # Backward compat: send combined audio as tts_audio (legacy clients)
        if audio_buffer and _ws_is_open(websocket):
            combined_b64 = base64.b64encode(bytes(audio_buffer)).decode("utf-8")
            await _safe_send_json(websocket, {
                "type": "tts_audio",
                "audio": combined_b64,
                "format": "mp3",
                "size": len(audio_buffer),
            })

        logger.info(
            "\U0001f50a TTS streaming complete: %d chunks, %d bytes total",
            chunk_count,
            len(audio_buffer),
        )

    except Exception as e:
        logger.error(f"TTS streaming error: {e}")
    finally:
        if _ws_is_open(websocket):
            await _safe_send_json(websocket, {
                "type": "tts_audio_end",
                "format": "mp3",
            })


async def _process_and_respond(
    websocket: WebSocket,
    stream_session,
    session_id: str,
    language: str = "english",
    tts_voice: Optional[str] = None,
) -> bool:
    """
    Extract audio → Whisper → process_turn (LLM-first) → TTS → send back.

    Returns True if TTS was generated (caller should set tts_playing = True).
    """
    stream_session.is_processing = True
    tts_was_generated = False

    try:
        if not _ws_is_open(websocket):
            logger.warning("WebSocket closed before processing could start")
            stream_session.is_processing = False
            return False

        # Step 1: Show processing state
        await _safe_send_json(websocket, {"type": "processing"})

        audio_path = audio_stream_service.extract_audio_for_transcription(stream_session)
        if not audio_path:
            stream_session.is_processing = False
            await _safe_send_json(websocket, {"type": "listening"})
            return False

        try:
            # Step 2: Transcribe with Whisper
            from whisper_service import transcribe_with_code_switching

            loop = asyncio.get_event_loop()
            transcription = await loop.run_in_executor(
                None,
                transcribe_with_code_switching,
                audio_path,
                language,
            )

            text = transcription.get("text", "").strip()
            confidence = transcription.get("confidence", 0)
            detected_languages = transcription.get("detected_languages", ["english"])

            if not _ws_is_open(websocket):
                logger.warning("WebSocket closed during Whisper transcription")
                stream_session.is_processing = False
                return False

            if not text:
                await _safe_send_json(websocket, {
                    "type": "transcript",
                    "text": "",
                    "message": "No speech detected",
                })
                stream_session.is_processing = False
                await _safe_send_json(websocket, {"type": "listening"})
                return False

            # Step 3: Send Whisper transcript to client
            await _safe_send_json(websocket, {
                "type": "transcript",
                "text": text,
                "language": detected_languages[0] if detected_languages else "english",
                "confidence": confidence,
            })

            logger.info(
                f"🎯 Whisper transcript: '{text}' "
                f"(conf: {confidence}, langs: {detected_languages})"
            )

            # Step 4: Process with LLM via shared orchestrator
            # Uses LLM streaming + callback to start TTS as early as possible
            tts_task = None

            async def _on_response_ready(response_text):
                """Fired by LLM streaming when response text is extracted."""
                nonlocal tts_task, tts_was_generated
                if _ws_is_open(websocket) and response_text:
                    tts_was_generated = True
                    tts_task = asyncio.create_task(
                        _stream_tts_to_client(
                            websocket, response_text, language, tts_voice
                        )
                    )

            try:
                from services.conversation_service import process_turn

                turn = await process_turn(
                    user_message=text,
                    session_id=session_id,
                    language=detected_languages[0] if detected_languages else language,
                    channel="voice_stream",
                    on_response_ready=_on_response_ready,
                )

                ai_response = turn["ai_response"]
                current_order = turn["current_order"]
                order_finalized = turn.get("order_finalized", False)
                ai_action = turn.get("ai_action", "general")
                payment_payload = turn.get("payment", None)

                if not _ws_is_open(websocket):
                    logger.warning("WebSocket closed before AI response could be sent")
                    stream_session.is_processing = False
                    return False

                # Step 5: Push order snapshot for UI sync
                await _safe_send_json(websocket, {
                    "type": "order_update",
                    "order": current_order,
                    "session_id": turn["session_id"],
                    "order_version": current_order.get("order_version", 0),
                })

                # Step 6: Send AI response
                await _safe_send_json(websocket, {
                    "type": "ai_response",
                    "text": ai_response,
                    "order": current_order,
                    "action": ai_action,
                    "session_id": turn["session_id"],
                    "payment": payment_payload,
                    "language": turn.get("language_detected", "en"),
                    "order_finalized": order_finalized,
                })

                # Step 6b: Send payment_required message if applicable
                if payment_payload and str(payment_payload.get("status") or "").lower() in {"created", "pending"}:
                    await _safe_send_json(websocket, {
                        "type": "payment_required",
                        "session_id": turn["session_id"],
                        "payment": payment_payload,
                        "order": current_order,
                    })

            except Exception as ai_err:
                logger.error(f"AI processing error: {ai_err}")
                import traceback
                logger.error(f"AI traceback: {traceback.format_exc()}")
                ai_response = "Sorry, I had trouble processing that. Could you repeat?"
                await _safe_send_json(websocket, {
                    "type": "ai_response",
                    "text": ai_response,
                    "error": str(ai_err),
                })

            # Step 7: Wait for TTS task (started early by LLM callback)
            if tts_task:
                try:
                    await tts_task
                except Exception as tts_err:
                    logger.error(f"TTS streaming task error: {tts_err}")

            # Step 7b: Fallback — start TTS now if callback didn't fire
            if not tts_was_generated and ai_response and _ws_is_open(websocket):
                try:
                    tts_was_generated = True
                    await _stream_tts_to_client(
                        websocket, ai_response, language, tts_voice
                    )
                except Exception as tts_err:
                    logger.error(f"TTS fallback error: {tts_err}")
                    await _safe_send_json(websocket, {"type": "tts_end"})

        finally:
            if audio_path and os.path.exists(audio_path):
                try:
                    os.remove(audio_path)
                except Exception:
                    pass

    except Exception as e:
        logger.error(f"Process and respond error: {e}")
    finally:
        stream_session.is_processing = False
        if not tts_was_generated:
            await _safe_send_json(websocket, {"type": "listening"})

    return tts_was_generated
