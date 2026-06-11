from contextlib import asynccontextmanager
import os
import logging
import time
import tempfile
import asyncio
from typing import Any, Dict, List, Optional
from fastapi import FastAPI, File, UploadFile, HTTPException, Form
from fastapi.responses import FileResponse, JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from starlette.middleware.gzip import GZipMiddleware
import re
from difflib import SequenceMatcher
from app.config import settings

# MongoDB and Menu Service imports
from db.mongodb import connect_db, get_db, create_indexes, close_db
from services.menu_service import menu_service
from services.mongodb_session_manager import mongodb_session_manager

# Import conversation services — LLM-first (no Rasa)
from services.tts_service import tts_service  # Use the MODULE-LEVEL singleton
from services.openRouterConversationService import openrouter_conversation_service
from services.conversation_service import process_turn

# Setup logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Refactored modules (non-destructive imports)
try:
    from backend.whisper_service import (
        WHISPER_AVAILABLE,
        transcribe_with_code_switching,
        preprocess_audio,
        detect_code_switching,
        get_model_info,
    )
    logger.info("✅ Imported backend.whisper_service")
except ImportError:
    try:
        from whisper_service import (
            WHISPER_AVAILABLE,
            transcribe_with_code_switching,
            preprocess_audio,
            detect_code_switching,
            get_model_info,
        )
        logger.info("✅ Imported local whisper_service")
    except ImportError as e:
        logger.error(f"❌ Could not import whisper_service: {e}")
        WHISPER_AVAILABLE = False
        
        def transcribe_with_code_switching(audio_path):
            raise RuntimeError("Whisper service not available")
        
        def preprocess_audio(audio_path, sr=16000):
            raise RuntimeError("Whisper service not available")
        
        def detect_code_switching(text):
            return ["english"]
        
        def get_model_info():
            return {"available": False, "error": "Module not loaded"}


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Lifespan context manager for startup and shutdown events"""

    # ── STARTUP ──────────────────────────────────────────────────────────────
    logger.info("🚀 Initializing QuickServe services...")

    # 1. MongoDB — must be first, everything depends on it
    logger.info("Connecting to MongoDB...")
    try:
        await connect_db()
        await create_indexes()
        logger.info("✅ MongoDB connected and indexes created")
    except Exception as e:
        logger.error(f"❌ MongoDB connection failed: {e}")
        raise  # Fatal — can't run without DB

    # 2. Menu cache — needs MongoDB
    try:
        await menu_service.load_menu_to_cache()
        logger.info("✅ Menu cache loaded")
    except Exception as e:
        logger.error(f"❌ Menu cache load failed: {e}")
        raise  # Fatal — ordering won't work without menu

    # 3. Whisper — independent of DB
    global WHISPER_AVAILABLE
    try:
        from whisper_service import initialize_whisper, WHISPER_AVAILABLE as _wa
        if not _wa:
            logger.info("Initializing Whisper model...")
            initialize_whisper()
            from whisper_service import WHISPER_AVAILABLE as _wa2
            WHISPER_AVAILABLE = _wa2
        else:
            WHISPER_AVAILABLE = _wa
        logger.info(f"✅ Whisper available: {WHISPER_AVAILABLE}")
    except Exception as e:
        logger.warning(f"⚠️ Whisper initialization failed (non-fatal): {e}")
        WHISPER_AVAILABLE = False

    # 4. OpenRouter LLM — non-fatal, retries on first request
    try:
        await openrouter_conversation_service.initialize()
        logger.info("✅ OpenRouter conversation service ready")

        # Warm-up: prime the LLM with menu context so the first real user
        # request doesn't pay the cold-start penalty.
        try:
            menu_items = await menu_service.get_menu_items_flat()
            warmup_result = await openrouter_conversation_service.generate_order_turn(
                user_message="Hello",
                conversation_history=[],
                menu_items=menu_items,
            )
            logger.info(
                "✅ LLM warm-up complete — response: %s",
                (warmup_result.get("response") or "")[:80],
            )
        except Exception as warmup_err:
            logger.warning("⚠️ LLM warm-up call failed (non-fatal): %s", warmup_err)

    except Exception as e:
        logger.warning(f"⚠️ OpenRouter init failed (will retry on first request): {e}")

    # 5. TTS — FATAL, audio is core to the application
    try:
        tts_success = await tts_service.initialize()
        if tts_success:
            logger.info(f"✅ TTS service initialized: type={tts_service.tts_type}")
            test_success, test_file = await tts_service.test_tts()
            if test_success:
                logger.info(f"✅ TTS test successful: {test_file}")
            else:
                logger.warning("⚠️ TTS test failed but service initialized")
        else:
            logger.error("❌ TTS service initialization failed")
            raise RuntimeError("TTS service failed to initialize — cannot start without audio")
    except RuntimeError:
        raise 
    except Exception as e:
        logger.error(f"❌ TTS initialization error: {e}")
        raise 

    # 6. Deepgram key check — informational only
    deepgram_key = getattr(settings, "DEEPGRAM_API_KEY", "")
    if deepgram_key:
        logger.info("✅ Deepgram API key configured")
    else:
        logger.warning(
            "⚠️ DEEPGRAM_API_KEY not set — real-time partial transcripts will not work. "
            "Whisper-only mode active."
        )

    # 7. Background session cleanup task
    async def periodic_cleanup():
        while True:
            await asyncio.sleep(300)  # every 5 minutes
            try:
                await mongodb_session_manager.cleanup_expired_sessions()
            except Exception as e:
                logger.error(f"Session cleanup error: {e}")

    cleanup_task = asyncio.create_task(periodic_cleanup())
    logger.info("✅ Background session cleanup task started")

    logger.info("🚀 All services ready — QuickServe is running!")

    yield  # ← application runs here (one yield only)

    # ── SHUTDOWN ─────────────────────────────────────────────────────────────
    logger.info("🔄 Shutting down QuickServe services...")

    cleanup_task.cancel()
    try:
        await cleanup_task
    except asyncio.CancelledError:
        pass

    try:
        await openrouter_conversation_service.close()
    except Exception:
        pass

    await close_db()
    logger.info("✅ Shutdown complete")

# Use refactored whisper/menu modules where available and map names for backward compatibility
try:
    # Map whisper functions/flags to original names expected by the rest of the code
    WHISPER_AVAILABLE = WHISPER_AVAILABLE
    transcribe_with_code_switching = transcribe_with_code_switching
    preprocess_audio = preprocess_audio
    detect_code_switching = detect_code_switching
except NameError:
    # If ref modules not imported, ensure names exist (fallbacks may be defined later)
    WHISPER_AVAILABLE = globals().get('WHISPER_AVAILABLE', False)

# Create FastAPI app
app = FastAPI(
    title="QuickServe Voice Assistant API",
    description="Voice-powered restaurant ordering system with conversational AI",
    version="1.0.0",
    lifespan=lifespan
)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# GZip compression middleware for faster responses (5-10x smaller payloads)
app.add_middleware(GZipMiddleware, minimum_size=500)

# API Endpoints
@app.get("/")
async def root():
    """Root endpoint"""
    return {
        "message": "QuickServe Voice Assistant API (LLM-First + MongoDB)",
        "status": "running",
        "version": "1.0.0",
        "whisper_available": WHISPER_AVAILABLE,
        "tts_available": tts_service.initialized if hasattr(tts_service, 'initialized') else False,
        "openrouter_available": openrouter_conversation_service.is_initialized,
        "mongodb_sessions": True,
        "features": {
            "voice_processing": True,
            "conversational_ai": True,
            "text_to_speech": True,
            "menu_detection": True,
            "llm_first": True,
            "persistent_sessions": True,
            "llm_provider": "OpenRouter (gpt-4o-mini)"
        },
        "endpoints": {
            "health": "/api/health",
            "voice_order": "/api/process-voice-order",
            "chat": "/api/chat",
            "tts": "/api/text-to-speech",
            "menu": "/api/menu",
            "docs": "/docs"
        }
    }

@app.get("/api/health")
async def health_check():
    """Health check endpoint"""
    try:
        services_status = {
            "whisper": "available" if WHISPER_AVAILABLE else "unavailable",
            "tts": "available" if tts_service.initialized else "unavailable",
            "openrouter_ai": "available" if openrouter_conversation_service.is_initialized else "unavailable",
            "mongodb": "connected" if get_db() else "disconnected",
            "model": openrouter_conversation_service.model_name if openrouter_conversation_service.is_initialized else "N/A"
        }
        
        try:
            import torch
            services_status["gpu"] = "available" if torch.cuda.is_available() else "cpu_only"
        except ImportError:
            services_status["gpu"] = "not_detected"
        
        return {
            "status": "healthy",
            "message": "All systems operational",
            "services": services_status,
            "version": "1.0.0"
        }
    except Exception as e:
        return {
            "status": "unhealthy",
            "error": str(e)
        }
    
@app.get("/api/whisper-status")
async def whisper_status():
    """Get Whisper model status and info"""
    try:
        info=get_model_info()
        return {
            "success": True,
            "whisper": info,
        }
    except Exception as e:
        return{
            "success": False,
            "error": str(e)
        }

@app.get("/api/menu")
async def get_menu():
    """Get restaurant menu from MongoDB"""
    try:
        menu_data = await menu_service.get_full_menu()
        offers = await menu_service.get_active_promotions()
        
        return {
            "success": True,
            "menu": menu_data,
            "offers": offers,
            "version": menu_service.get_cache_version()
        }
    except Exception as e:
        logger.error(f"Menu fetch error: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/text-to-speech")
async def text_to_speech(request: dict):
    """Convert text to speech"""
    try:
        text = request.get("text", "").strip()
        
        if not text:
            raise HTTPException(status_code=400, detail="Text is required")
        
        logger.info(f"TTS Request: {text}")
        
        # Generate speech using global tts_service
        audio_file_path = await tts_service.speak_text(text)
        
        if audio_file_path and os.path.exists(audio_file_path):
            return FileResponse(
                audio_file_path,
                media_type="audio/mpeg",
                filename="speech.mp3",
                headers={
                    "Cache-Control": "no-cache",
                    "Access-Control-Allow-Origin": "*"
                }
            )
        else:
            # Return a simple response if TTS fails
            return JSONResponse(
                content={
                    "success": False,
                    "message": "TTS not available, but text processed",
                    "text": text
                },
                status_code=200
            )
            
    except Exception as e:
        logger.error(f"TTS error: {e}")
        raise HTTPException(status_code=500, detail=f"TTS failed: {str(e)}")

# VOICE ORDER PROCESSING — LLM-FIRST
@app.post("/api/process-voice-order")
async def process_voice_order(
    audio: UploadFile = File(...), 
    session_id: str = Form(default=None)
):
    """Voice order processing via shared orchestrator (ASR → LLM → order)."""
    temp_audio_path = None
    try:
        logger.info(f"Processing audio file: {audio.filename}, session_id: {session_id}")
        
        if not WHISPER_AVAILABLE:
            raise HTTPException(status_code=503, detail="Speech recognition not available")
        
        # Save and transcribe audio
        timestamp = int(time.time())
        file_extension = audio.filename.split('.')[-1] if '.' in audio.filename else 'webm'
        temp_audio_dir = tempfile.gettempdir()
        temp_audio_path = os.path.join(temp_audio_dir, f"temp_audio_{timestamp}.{file_extension}")
        
        content = await audio.read()
        with open(temp_audio_path, "wb") as temp_file:
            temp_file.write(content)
        
        # Transcribe
        result = transcribe_with_code_switching(temp_audio_path)
        transcription = result["text"].strip()
        confidence = result["confidence"]
        detected_languages = result.get("detected_languages", ["english"])
        language = detected_languages[0] if detected_languages else "english"
        
        logger.info(f"Transcription: '{transcription}' (Languages: {detected_languages})")
        
        turn = await process_turn(
            user_message=transcription,
            session_id=session_id,
            language=language,
            channel="voice",
        )
        sid = turn["session_id"]
        current_order = turn["current_order"]
        ai_response = turn["ai_response"]
        
        # Generate TTS
        ai_audio_url = None
        try:
            if not tts_service.initialized:
                await tts_service.initialize()
            
            ai_audio_file = await tts_service.speak_text(ai_response)
            
            if ai_audio_file and os.path.exists(ai_audio_file):
                filename = os.path.basename(ai_audio_file)
                ai_audio_url = f"/api/get-audio/{filename}"
                logger.info(f"✅ TTS audio generated: {filename}")
                
        except Exception as tts_error:
            logger.error(f"❌ TTS generation error: {tts_error}")
        
        # Prepare response
        response_data = {
            "success": True,
            "session_id": sid,
            "transcription": transcription,
            "confidence": confidence,
            "ai_response": ai_response,
            "ai_audio_url": ai_audio_url,
            "order_items": current_order.get("items", []),
            "order_total": current_order.get("total", 0),
            "conversation_state": turn.get("ai_action", "general"),
            "order_finalized": turn.get("order_finalized", False),
            "timestamp": int(time.time())
        }
        
        logger.info(f"✅ Response prepared - Items: {len(current_order.get('items', []))}, Total: ₹{current_order.get('total', 0):.2f}")
        return response_data
        
    except Exception as e:
        logger.error(f"❌ Voice processing error: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Voice processing failed: {str(e)}")
    finally:
        if temp_audio_path and os.path.exists(temp_audio_path):
            try:
                os.remove(temp_audio_path)
            except:
                pass

# CHAT ENDPOINT — LLM-FIRST
@app.post("/api/chat")
async def chat_with_ai(
    message: str = Form(...), 
    session_id: str = Form(default=None)
):
    """Chat endpoint using shared orchestrator (LLM-first)."""
    try:
        logger.info(f"Chat message: {message}, session_id: {session_id}")
        start_time = time.time()
        turn = await process_turn(
            user_message=message,
            session_id=session_id,
            language="english",
            channel="chat",
        )
        response_time = time.time() - start_time
        sid = turn["session_id"]
        
        return {
            "success": True,
            "session_id": sid,
            "user_message": message,
            "ai_response": turn.get("ai_response", ""),
            "conversation_state": turn.get("ai_action", "general"),
            "order_items": turn.get("current_order", {}).get("items", []),
            "order_total": turn.get("current_order", {}).get("total", 0),
            "response_time": response_time,
            "model_used": "OpenRouter",
            "order_finalized": turn.get("order_finalized", False),
        }
        
    except Exception as e:
        logger.error(f"Chat error: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/get-audio/{filename}")
async def get_audio(filename: str):
    """Serve generated audio files"""
    try:
        temp_dir = tempfile.gettempdir()
        file_path = os.path.join(temp_dir, filename)
        
        if os.path.exists(file_path):
            return FileResponse(
                file_path,
                media_type="audio/mpeg",
                filename=filename,
                headers={
                    "Cache-Control": "no-cache",
                    "Access-Control-Allow-Origin": "*"
                }
            )
        else:
            raise HTTPException(status_code=404, detail="Audio file not found")
            
    except Exception as e:
        logger.error(f"Audio serve error: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/test-audio")
async def test_audio():
    """Test audio generation"""
    try:
        test_text = "This is a test of the QuickServe audio system powered by OpenRouter."
        audio_file = await tts_service.speak_text(test_text)
        
        if audio_file and os.path.exists(audio_file):
            file_size = os.path.getsize(audio_file)
            filename = os.path.basename(audio_file)
            
            return {
                "success": True,
                "message": "Audio generated successfully",
                "audio_url": f"/api/get-audio/{filename}",
                "file_size": file_size
            }
        else:
            return {"success": False, "message": "Failed to generate audio"}
            
    except Exception as e:
        logger.error(f"Test audio error: {e}")
        return {"success": False, "error": str(e)}

@app.get("/api/test-menu-detection")
async def test_menu_detection(text: str = "chicken burger"):
    """Test deterministic menu-item lookup from canonical/entity value."""
    try:
        resolved_item = menu_service.resolve_item_from_nlu_value(text)
        detected_items = [resolved_item] if resolved_item else []
        menu_items_flat = await menu_service.get_menu_items_flat()
        
        return {
            "input_text": text,
            "detected_items": detected_items,
            "deterministic_lookup": bool(resolved_item),
            "total_menu_items": len(menu_items_flat),
            "menu_service_active": True
        }
    except Exception as e:
        logger.error(f"Menu detection test error: {e}")
        return {"success": False, "error": str(e)}

@app.get("/api/test-openrouter")
async def test_openrouter(message: str = "Hello, I want to order chicken"):
    """Test OpenRouter service"""
    try:
        if not openrouter_conversation_service.is_initialized:
            await openrouter_conversation_service.initialize()
        
        start_time = time.time()
        menu_items_flat = await menu_service.get_menu_items_flat()
        
        test_result = await openrouter_conversation_service.generate_response(
            user_message=message,
            conversation_history=[],
            current_order={"items": []},
            menu_items=menu_items_flat[:5],
            language="english"
        )
        
        response_time = time.time() - start_time
        
        return {
            "success": True,
            "test_message": message,
            "ai_response": test_result["response"],
            "action": test_result.get("action"),
            "model_used": test_result.get("model_used"),
            "response_time": round(response_time, 2),
            "service_status": "operational"
        }
        
    except Exception as e:
        logger.error(f"OpenRouter test error: {e}")
        return {"success": False, "error": str(e), "service_status": "error"}

# Include admin routes
from api.routes.admin import router as admin_router
app.include_router(admin_router, prefix="/admin", tags=["Admin"])

# Include streaming WebSocket routes
from api.routes.streaming import router as streaming_router
app.include_router(streaming_router, tags=["Streaming"])

# Include payment routes
from api.routes.payment import router as payment_router
app.include_router(payment_router, prefix="/api", tags=["Payment"])

# MONGODB SESSION ENDPOINTS
@app.get("/api/session/{session_id}")
async def get_session_info(session_id: str):
    """Get MongoDB session info"""
    session = await mongodb_session_manager.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    
    return {
        "success": True,
        "session": session
    }

@app.delete("/api/session/{session_id}")
async def delete_session(session_id: str):
    """Delete a MongoDB session"""
    success = await mongodb_session_manager.end_session(session_id)
    if success:
        return {"success": True, "message": f"Session {session_id} deleted"}
    else:
        raise HTTPException(status_code=404, detail="Session not found")

@app.post("/api/sessions/cleanup")
async def manual_cleanup():
    """Manually trigger session cleanup"""
    await mongodb_session_manager.cleanup_expired_sessions()
    return {"success": True, "message": "Cleanup completed"}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main_demo:app", host="0.0.0.0", port=8000, reload=True,reload_excludes=["models/*", "*.pyc", "__pycache__/*"])
