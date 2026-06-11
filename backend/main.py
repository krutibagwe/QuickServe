from contextlib import asynccontextmanager
import os
import logging
import time
import tempfile
import asyncio
from typing import Dict, List, Optional
from fastapi import FastAPI, File, UploadFile, HTTPException, Form, BackgroundTasks
from fastapi.responses import FileResponse, JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
import re
from difflib import SequenceMatcher
from app.config import settings

# MongoDB and services
from db.mongodb import mongodb
from services.menu_service import menu_service
from services.mongodb_session_manager import mongodb_session_manager

# Import conversation services
from services.tts_service import SimpleTTSService
from services.openRouterConversationService import openrouter_conversation_service
from services.sessionManager import session_manager

# Setup logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Create TTS service instance GLOBALLY
tts_service = SimpleTTSService()

async def periodic_cleanup():
    """Background task to clean up expired sessions"""
    while True:
        try:
            await asyncio.sleep(300)  # Every 5 minutes
            await mongodb_session_manager.cleanup_expired_sessions()
        except Exception as e:
            logger.error(f"Cleanup task error: {e}")

# MODERN LIFESPAN CONTEXT MANAGER
@asynccontextmanager
async def lifespan(app: FastAPI):
    """Lifespan context manager for startup and shutdown events"""
    # STARTUP
    logger.info("🚀 Initializing QuickServe services...")
    
    # 1. Connect to MongoDB
    try:
        await mongodb.connect_db()
        logger.info("✅ MongoDB connected")
    except Exception as e:
        logger.error(f"❌ MongoDB connection failed: {e}")
        raise
    
    # 2. Load menu into cache
    try:
        await menu_service.load_menu_to_cache()
        logger.info(f"✅ Menu cached (Version: {menu_service.get_cache_version()})")
    except Exception as e:
        logger.error(f"❌ Menu cache loading failed: {e}")
        raise
    
    # 3. Initialize OpenRouter conversation service
    logger.info("Initializing OpenRouter conversation service...")
    try:
        await openrouter_conversation_service.initialize()
        logger.info("✅ OpenRouter conversation service ready")
    except Exception as e:
        logger.error(f"⚠ Failed to initialize OpenRouter service: {e}")
        logger.warning("⚠️ OpenRouter service initialization failed - will retry on first request")
    
    # 4. Start session manager
    logger.info("Starting session manager...")
    logger.info("✅ Session manager started")

    # 5. Initialize TTS service
    logger.info("Initializing TTS service...")
    tts_success = await tts_service.initialize()
    
    if tts_success:
        logger.info(f"✅ TTS Service initialized: type={tts_service.tts_type}")
        
        # Test TTS
        test_success, test_file = await tts_service.test_tts()
        if test_success and test_file:
            logger.info(f"✅ TTS test successful: {test_file}")
        else:
            logger.warning("⚠️ TTS test failed but service initialized")
    else:
        logger.error("⚠ TTS Service initialization failed")
    
    # 6. Start background cleanup task
    asyncio.create_task(periodic_cleanup())
    logger.info("✅ Background cleanup scheduled")
    
    logger.info("🚀 QuickServe services startup complete!")
    
    # Application runs here (yield control)
    yield
    
    # SHUTDOWN
    logger.info("🔄 Shutting down QuickServe services...")
    await mongodb.close_db()
    await openrouter_conversation_service.close()
    logger.info("✅ Services shutdown complete")

# At the top, update imports
import torch
import torchaudio
import librosa
import numpy as np
from transformers import WhisperProcessor, WhisperForConditionalGeneration
from peft import PeftModel, PeftConfig
import onnxruntime as ort

# Try to load Whisper with LoRA adapter
try:
    logger.info("Loading LoRA-adapted Whisper model from HuggingFace...")
    
    # Model configuration
    ADAPTER_MODEL_NAME = "tannmayy14/whisper-finetuned-final"
    BASE_MODEL_NAME = "openai/whisper-large-v2"  # Base model
    DEVICE = "cuda" if torch.cuda.is_available() else "cpu"
    
    logger.info(f"Using device: {DEVICE}")
    logger.info(f"Loading adapter from: {ADAPTER_MODEL_NAME}")
    logger.info(f"Base model: {BASE_MODEL_NAME}")
    
    # Load PEFT config to understand adapter structure
    try:
        peft_config = PeftConfig.from_pretrained(ADAPTER_MODEL_NAME)
        logger.info(f"✅ LoRA config loaded: {peft_config.peft_type}")
    except Exception as e:
        logger.warning(f"Could not load PEFT config, trying direct model load: {e}")
        peft_config = None
    
    # Load processor
    whisper_processor = WhisperProcessor.from_pretrained(BASE_MODEL_NAME)
    
    # Load base model
    logger.info("Loading base Whisper model...")
    base_model = WhisperForConditionalGeneration.from_pretrained(
        BASE_MODEL_NAME,
        torch_dtype=torch.float16 if DEVICE == "cuda" else torch.float32,
        low_cpu_mem_usage=True
    )
    
    # Load adapter weights
    logger.info("Loading LoRA adapter weights...")
    whisper_model = PeftModel.from_pretrained(
        base_model,
        ADAPTER_MODEL_NAME,
        torch_dtype=torch.float16 if DEVICE == "cuda" else torch.float32
    )
    
    # Merge adapter with base model for faster inference
    logger.info("Merging adapter with base model...")
    whisper_model = whisper_model.merge_and_unload()
    
    # Move to device
    whisper_model = whisper_model.to(DEVICE)
    whisper_model.eval()
    
    # Optional: Convert to ONNX for optimized inference
    USE_ONNX = True  # Set to True if you want to export and use ONNX
    
    if USE_ONNX and DEVICE == "cuda":
        try:
            logger.info("Attempting to use ONNX Runtime for optimized inference...")
            
            # Create ONNX session options
            sess_options = ort.SessionOptions()
            sess_options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
            
            # Set execution providers (CUDA first, then CPU fallback)
            providers = ['CUDAExecutionProvider', 'CPUExecutionProvider']
            
            # Note: You would need to export the model to ONNX first
            # This is a placeholder for ONNX runtime usage
            logger.info("ONNX Runtime available with providers: " + str(ort.get_available_providers()))
            
        except Exception as onnx_err:
            logger.warning(f"ONNX setup failed, using PyTorch: {onnx_err}")
    
    WHISPER_AVAILABLE = True
    logger.info("✅ LoRA-adapted Whisper model loaded successfully!")
    logger.info(f"✅ Model: {ADAPTER_MODEL_NAME}")
    logger.info(f"✅ Base: {BASE_MODEL_NAME}")
    logger.info(f"✅ Device: {DEVICE}")
    logger.info(f"✅ GPU Available: {torch.cuda.is_available()}")
    if torch.cuda.is_available():
        logger.info(f"✅ GPU Name: {torch.cuda.get_device_name(0)}")
        logger.info(f"✅ GPU Memory: {torch.cuda.get_device_properties(0).total_memory / 1e9:.2f} GB")
    
except Exception as e:
    WHISPER_AVAILABLE = False
    whisper_model = None
    whisper_processor = None
    logger.error(f"⚠ Failed to load LoRA-adapted Whisper model: {e}")
    logger.error(f"⚠ Full error traceback:", exc_info=True)
    
    # Fallback to base Whisper
    logger.info("Attempting fallback to base OpenAI Whisper...")
    try:
        import whisper
        whisper_model = whisper.load_model("base", device=DEVICE)
        WHISPER_AVAILABLE = True
        logger.info("✅ Fallback Whisper model loaded (OpenAI base)")
    except Exception as fallback_error:
        logger.error(f"⚠ Fallback Whisper also failed: {fallback_error}")
        logger.warning(f"⚠ Whisper not available")

# Keep preprocess_audio function
def preprocess_audio(audio_path: str, target_sample_rate: int = 16000) -> np.ndarray:
    """
    Preprocess audio file for Whisper inference
    """
    try:
        # Load audio with librosa
        audio, sr = librosa.load(audio_path, sr=target_sample_rate, mono=True)
        
        # Normalize audio
        if np.max(np.abs(audio)) > 0:
            audio = audio / np.max(np.abs(audio))
        
        return audio
    except Exception as e:
        logger.error(f"Audio preprocessing error: {e}")
        raise

# Update transcription function for LoRA model
def transcribe_with_code_switching(audio_path: str) -> dict:
    """
    Transcribe audio with code-switching support for Hindi, English, and Marathi
    Using LoRA-adapted Whisper model
    """
    try:
        logger.info(f"Transcribing audio: {audio_path}")
        
        # Check if using custom model or fallback
        if whisper_processor is not None and hasattr(whisper_model, 'generate'):
            # Custom HuggingFace model path (LoRA-adapted)
            logger.info("Using LoRA-adapted Whisper model")
            
            # Preprocess audio
            audio = preprocess_audio(audio_path)
            
            # Prepare inputs
            inputs = whisper_processor(
                audio, 
                sampling_rate=16000, 
                return_tensors="pt"
            )
            
            # Move inputs to device
            input_features = inputs.input_features.to(device=DEVICE, dtype=torch.float16)
            attention_mask = inputs.attention_mask.to(DEVICE) if "attention_mask" in inputs else None
            
            # Generate transcription with proper settings
            with torch.inference_mode():
                # Force English transcription (not translation)
                forced_decoder_ids = whisper_processor.get_decoder_prompt_ids(
                    language="english",
                    task="transcribe"
                )
                
                generated_ids = whisper_model.generate(
                    input_features,
                    attention_mask=attention_mask,
                    forced_decoder_ids=forced_decoder_ids,
                    max_new_tokens=128,
                    num_beams=1,
                    temperature=0.0,
                    do_sample=False,
                    use_cache=True
                )
            
            # Decode transcription
            transcription = whisper_processor.batch_decode(
                generated_ids,
                skip_special_tokens=True
            )[0].strip()
            
            logger.info(f"✅ LoRA model transcription: '{transcription}'")
            
        else:
            # Fallback to OpenAI Whisper
            logger.info("Using OpenAI Whisper fallback model")
            result = whisper_model.transcribe(
                audio_path,
                language="en",
                task="transcribe"
            )
            transcription = result["text"].strip()
        
        # Calculate confidence
        confidence = 0.95
        
        # Detect languages
        detected_languages = detect_code_switching(transcription)
        
        logger.info(f"✅ Transcription: '{transcription}'")
        logger.info(f"✅ Detected languages: {detected_languages}")
        
        return {
            "text": transcription,
            "language": "mixed" if len(detected_languages) > 1 else detected_languages[0] if detected_languages else "en",
            "detected_languages": detected_languages,
            "confidence": confidence
        }
        
    except Exception as e:
        logger.error(f"Transcription error: {e}")
        logger.error(f"Full traceback:", exc_info=True)
        raise

# Keep detect_code_switching function as-is
def detect_code_switching(text: str) -> list:
    """
    Detect languages in transcribed text (Hindi, English, Marathi)
    """
    languages = set()
    
    # Check for English (Latin script)
    if any(ord('a') <= ord(c.lower()) <= ord('z') for c in text):
        languages.add("english")
    
    # Check for Hindi/Marathi (Devanagari script)
    if any('\u0900' <= c <= '\u097F' for c in text):
        languages.add("hindi")
    
    return list(languages) if languages else ["english"]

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

# Include API routers
from api.routes import menu, admin, payment

app.include_router(menu.router, prefix="/api", tags=["menu"])
app.include_router(admin.router, prefix="/api", tags=["admin"])
app.include_router(payment.router, prefix="/api", tags=["payment"])

# DEPRECATED: Menu data moved to MongoDB
# Enhanced fast food menu for Yum Brands style restaurants
MENU_DATA_DEPRECATED = {
    "chicken": [
        {"id": 1, "name": "Original Recipe Chicken", "price": 746, "description": "Colonel's secret blend of 11 herbs and spices", "category": "chicken", "popular": True},
        {"id": 2, "name": "Hot & Spicy Chicken", "price": 788, "description": "Fiery hot chicken breast", "category": "chicken", "spicy": True},
        {"id": 3, "name": "Popcorn Chicken", "price": 580, "description": "Bite-sized crispy chicken pieces", "category": "chicken", "popular": True},
        {"id": 4, "name": "Chicken Tenders", "price": 663, "description": "Hand-breaded chicken strips", "category": "chicken"},
        {"id": 5, "name": "Chicken Wings", "price": 829, "description": "Crispy wings with your choice of sauce", "category": "chicken"}
    ],
    "burgers": [
        {"id": 10, "name": "Zinger Burger", "price": 622, "description": "Spicy chicken fillet burger", "category": "burgers", "spicy": True, "popular": True},
        {"id": 11, "name": "Classic Chicken Burger", "price": 580, "description": "Original recipe chicken fillet", "category": "burgers"},
        {"id": 12, "name": "Double Down", "price": 746, "description": "Two chicken fillets with cheese and bacon", "category": "burgers", "premium": True},
        {"id": 13, "name": "Crispy Chicken Burger", "price": 539, "description": "Crispy fried chicken breast", "category": "burgers"}
    ],
    "tacos": [
        {"id": 20, "name": "Crunchy Taco", "price": 207, "description": "Seasoned beef in crunchy shell", "category": "tacos", "popular": True},
        {"id": 21, "name": "Soft Taco Supreme", "price": 290, "description": "Soft flour tortilla with premium toppings", "category": "tacos"},
        {"id": 22, "name": "Chalupa Supreme", "price": 414, "description": "Crispy chalupa shell with premium fillings", "category": "tacos", "premium": True},
        {"id": 23, "name": "Quesadilla", "price": 456, "description": "Melted cheese in grilled tortilla", "category": "tacos"}
    ],
    "sides": [
        {"id": 30, "name": "Regular Fries", "price": 290, "description": "Crispy golden fries", "category": "sides", "popular": True},
        {"id": 31, "name": "Large Fries", "price": 373, "description": "Large portion of crispy fries", "category": "sides"},
        {"id": 32, "name": "Coleslaw", "price": 248, "description": "Fresh cabbage salad", "category": "sides"},
        {"id": 33, "name": "Mashed Potatoes", "price": 290, "description": "Creamy mashed potatoes with gravy", "category": "sides"},
        {"id": 34, "name": "Biscuits", "price": 207, "description": "Warm buttermilk biscuits", "category": "sides"},
        {"id": 35, "name": "Mac & Cheese", "price": 331, "description": "Creamy macaroni and cheese", "category": "sides"}
    ],
    "beverages": [
        {"id": 40, "name": "Coca Cola", "price": 207, "description": "Classic Coke", "category": "beverages", "sizes": ["Regular", "Large"]},
        {"id": 41, "name": "Pepsi", "price": 207, "description": "Classic Pepsi", "category": "beverages", "sizes": ["Regular", "Large"]},
        {"id": 42, "name": "Mountain Dew", "price": 207, "description": "Citrus soda", "category": "beverages", "popular": True},
        {"id": 43, "name": "Iced Tea", "price": 190, "description": "Freshly brewed sweet tea", "category": "beverages"},
        {"id": 44, "name": "Coffee", "price": 165, "description": "Hot brewed coffee", "category": "beverages"}
    ],
    "combos": [
        {"id": 50, "name": "Chicken Combo", "price": 1078, "description": "2pc chicken + side + drink", "category": "combos", "popular": True, "includes": ["Original Recipe Chicken", "Regular Fries", "Coca Cola"]},
        {"id": 51, "name": "Zinger Combo", "price": 954, "description": "Zinger Burger + fries + drink", "category": "combos", "includes": ["Zinger Burger", "Regular Fries", "Coca Cola"]},
        {"id": 52, "name": "Taco Supreme Combo", "price": 829, "description": "2 tacos + nachos + drink", "category": "combos", "includes": ["Crunchy Taco", "Regular Fries", "Mountain Dew"]},
        {"id": 53, "name": "Family Feast", "price": 2489, "description": "8pc chicken + 4 sides + 4 drinks", "category": "combos", "family": True}
    ],
    "desserts": [
        {"id": 60, "name": "Chocolate Chip Cookie", "price": 165, "description": "Warm chocolate chip cookie", "category": "desserts"},
        {"id": 61, "name": "Apple Pie", "price": 207, "description": "Hot apple pie slice", "category": "desserts"},
        {"id": 62, "name": "Ice Cream Sundae", "price": 290, "description": "Vanilla ice cream with toppings", "category": "desserts"}
    ]
}

# Add current promotions and offers
CURRENT_OFFERS = {
    "daily_special": {
        "name": "Tuesday Special",
        "description": "Buy 2 pieces of chicken, get 1 free!",
        "valid_until": "End of day",
        "discount": "33% off chicken"
    },
    "combo_deals": [
        {
            "name": "Student Combo",
            "description": "Zinger Burger + Fries + Drink for ₹829",
            "original_price": 994,
            "offer_price": 829,
            "savings": 165
        },
        {
            "name": "Family Pack",
            "description": "8pc Chicken + 4 sides for ₹2074",
            "original_price": 2489,
            "offer_price": 2074,
            "savings": 415
        }
    ],
    "upsells": [
        {
            "trigger": "chicken",
            "suggestion": "Make it a combo with fries and drink for just ₹249 more!",
            "items": ["Regular Fries", "Coca Cola"],
            "additional_cost": 249
        },
        {
            "trigger": "burger",
            "suggestion": "Upgrade to large fries for just ₹42 more!",
            "upgrade": "Large Fries",
            "additional_cost": 42
        }
    ]
}

# DEPRECATED: Menu functions moved to menu_service
MENU_ITEMS_FLAT_DEPRECATED = [item for cat in MENU_DATA_DEPRECATED.values() for item in cat]
FINALIZE_ACTIONS={'complete','completed', 'confirm', 'checkout', 'calculate', 'finalize'}

# Helper functions for menu item detection - NOW USING MONGODB
def detect_menu_items(text: str) -> List[Dict]:
    """
    DEPRECATED: Use menu_service.detect_items_from_text() instead
    Kept for backward compatibility only
    """
    if not text:
        return []
    
    text_lower = text.lower()
    detected = []
    
    # Direct substring matching first (fastest)
    for item in MENU_ITEMS_FLAT_DEPRECATED:
        item_name_lower = item["name"].lower()
        if item_name_lower in text_lower:
            detected.append(item)
            continue
        
        # Fuzzy matching for common transcription errors
        # Split item name into words
        item_words = item_name_lower.split()
        
        # Check if ALL words from item name appear in text (in any order)
        all_words_found = all(word in text_lower for word in item_words if len(word) > 2)
        if all_words_found:
            detected.append(item)
            continue
        
        # Check for partial matches (at least 2 words match for multi-word items)
        if len(item_words) >= 2:
            matching_words = sum(1 for word in item_words if word in text_lower and len(word) > 2)
            if matching_words >= 2:
                detected.append(item)
                continue
        
        # Check for common aliases and transcription errors
        aliases = {
            "zinger burger": ["zingar burger", "singer burger", "zinger"],
            "chicken tenders": ["chicken denders", "chicken tender", "tenders", "denders"],
            "crispy chicken burger": ["chicken crispy burger", "crispy burger"],
            "popcorn chicken": ["pop corn chicken", "popcorn"],
            "original recipe chicken": ["original chicken", "regular chicken"],
            "mountain dew": ["mountain do", "mtn dew"],
            "coca cola": ["coke", "coca-cola", "cola"],
            "pepsi": ["pepsy", "pepsie"]
        }
        
        for canonical, variants in aliases.items():
            if canonical == item_name_lower:
                for variant in variants:
                    if variant in text_lower:
                        detected.append(item)
                        break
    
    # Deduplicate by ID
    unique = {}
    for item in detected:
        if item["id"] not in unique:
            unique[item["id"]] = dict(item)
    
    result = list(unique.values())
    
    if result:
        logger.info(f"🔍 Detected {len(result)} items from text: {[item['name'] for item in result]}")
    
    return result
def is_greeting_or_test(text: str) -> bool:
    """Check if the text is a greeting or test phrase"""
    greeting_phrases = [
        "can you hear me", "testing", "test", "are you there", 
        "can you understand", "are you alright", "hello there"
    ]
    
    text_lower = text.lower()
    
    # Allow simple greetings like "hi" and "hello" to pass through as orders
    # Only block technical test phrases
    technical_tests = any(phrase in text_lower for phrase in greeting_phrases)
    
    # Don't block simple greetings - let them be processed as potential orders
    return technical_tests

# Startup event - UPDATED FOR OPENROUTER
@app.on_event("startup")
async def startup_event():
    """Initialize services on startup"""
    logger.info("🚀 Initializing QuickServe services...")
    
    # Initialize OpenRouter conversation service - MUCH FASTER STARTUP!
    logger.info("Initializing OpenRouter conversation service...")
    try:
        await openrouter_conversation_service.initialize()
        logger.info("✅ OpenRouter conversation service ready")
    except Exception as e:
        logger.error(f"⚠ Failed to initialize OpenRouter service: {e}")
        logger.warning("⚠️ OpenRouter service initialization failed - will retry on first request")
    
    # Start session manager cleanup task
    logger.info("Starting session manager...")
    logger.info("✅ Session manager started")

    # Initialize TTS service
    logger.info("Initializing TTS service...")
    tts_success = await tts_service.initialize()
    
    if tts_success:
        logger.info(f"✅ TTS Service initialized: type={tts_service.tts_type}")
        
        # Test TTS
        test_success, test_file = await tts_service.test_tts()
        if test_success and test_file:
            logger.info(f"✅ TTS test successful: {test_file}")
        else:
            logger.warning("⚠️ TTS test failed but service initialized")
    else:
        logger.error("⚠ TTS Service initialization failed")
    
    logger.info("🚀 QuickServe services startup complete!")

# Shutdown event - CLEANUP OPENROUTER SESSION
@app.on_event("shutdown")
async def shutdown_event():
    """Cleanup on shutdown"""
    logger.info("🔄 Shutting down QuickServe services...")
    await openrouter_conversation_service.close()
    logger.info("✅ Services shutdown complete")

# API Endpoints
@app.get("/")
async def root():
    """Root endpoint"""
    return {
        "message": "QuickServe Voice Assistant API (OpenRouter Powered)",
        "status": "running",
        "version": "1.0.0",
        "whisper_available": WHISPER_AVAILABLE,
        "tts_available": tts_service.initialized if hasattr(tts_service, 'initialized') else False,
        "openrouter_available": openrouter_conversation_service.is_initialized,
        "features": {
            "voice_processing": True,
            "conversational_ai": True,
            "text_to_speech": True,
            "menu_detection": True,
            "llm_provider": "OpenRouter (Llama 3.3 8B)"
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
        logger.error(f"Error fetching menu: {e}")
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

# UPDATED VOICE ORDER PROCESSING - OPENROUTER INTEGRATION
@app.post("/api/process-voice-order")
async def process_voice_order(
    audio: UploadFile = File(...), 
    session_id: str = Form(default=None)
):
    """Enhanced voice order processing with better state management"""
    temp_audio_path = None
    try:
        logger.info(f"Processing audio file: {audio.filename}, session_id: {session_id}")
        
        if not WHISPER_AVAILABLE:
            raise HTTPException(status_code=503, detail="Speech recognition not available")
        
        # Save and transcribe audio
        timestamp = int(time.time())
        file_extension = audio.filename.split('.')[-1] if '.' in audio.filename else 'webm'
        temp_audio_path = f"temp_audio_{timestamp}.{file_extension}"
        
        content = await audio.read()
        with open(temp_audio_path, "wb") as temp_file:
            temp_file.write(content)
        
        # Replace line: result = whisper_model.transcribe(temp_audio_path, language="en")
        # With:
        result = transcribe_with_code_switching(temp_audio_path)
        transcription = result["text"].strip()
        confidence = result["confidence"]
        detected_languages = result.get("detected_languages", ["english"])
        
        logger.info(f"Transcription: '{transcription}' (Languages: {detected_languages})")
        
        # Get or create session
        session = session_manager.get_or_create_session(session_id)
        logger.info(f"Session {session.session_id}: Current order has {len(session.current_order.get('items', []))} items")
        
        # Initialize order structure if missing - FIXED
        if not hasattr(session, 'current_order') or not session.current_order:
            session.current_order = {"items": [], "total": 0.0}
        if not hasattr(session, 'order_summary') or not session.order_summary:
            session.order_summary = {"items": [], "total": 0.0}
        
        # Detect order modifications FIRST
        order_modifications = detect_order_modifications(transcription, session.current_order.get("items", []))
        logger.info(f"Order modifications: {order_modifications}")
        
        # Handle modifications using session manager
        if order_modifications["action"] == "clear":
            session_manager.update_session_order(session.session_id, "clear")
            logger.info("✅ Order cleared successfully")
        
        elif order_modifications["action"] == "remove":
            session_manager.update_session_order(session.session_id, "remove", order_modifications["items_to_remove"])
            logger.info(f"✅ Items removed: {[item['name'] for item in order_modifications['items_to_remove']]}")
        
        elif order_modifications["action"] == "modify":
            for modification in order_modifications["items_to_modify"]:
                item_name = modification["item"]["name"].lower()
                new_quantity = modification["new_quantity"]
                
                # Find and update item quantity in session
                for item in session.current_order["items"]:
                    if item.get("name", "").lower() == item_name:
                        item["quantity"] = new_quantity
                        break
                
                # Recalculate total
                session.current_order["total"] = sum(
                    item.get("price", 0) * item.get("quantity", 1)
                    for item in session.current_order["items"]
                )
                session.order_summary = session.current_order.copy()
            logger.info(f"✅ Items modified, new total: {session.current_order['total']}")
        
        # Detect new items (only if not just modifying order)
        detected_items = []
        if order_modifications["action"] == "none" and not is_greeting_or_test(transcription):
            detected_items = detect_menu_items(transcription)
            
            # Extract quantities from transcription
            if detected_items:
                detected_items = extract_quantities_from_text(transcription, detected_items)
                
                # Add items with detected quantities
                for item in detected_items:
                    qty = item.pop('detected_quantity', 1)
                    if qty > 1:
                        # Add multiple of the same item
                        session.add_item_with_quantity(item, qty)
                    else:
                        session.add_order_items([item])
                
                items_summary = [f"{item.get('detected_quantity', 1)}x {item['name']}" for item in detected_items]
                logger.info(f"✅ Items added: {items_summary}")
        
        # Add user message to conversation - FIXED METHOD CALL
        session.add_user_message(transcription)
        
        # FIXED: Use correct method name for OpenRouter service
        if openrouter_conversation_service.is_initialized:
            try:
                # Get menu items from MongoDB
                menu_items = await menu_service.get_menu_items_flat()
                
                # Use generate_response method
                conversation_context = await openrouter_conversation_service.generate_response(
                    user_message=transcription,
                    conversation_history=session.conversation_history[-8:],  # Last 8 messages for context
                    current_order=session.current_order,
                    menu_items=menu_items,
                    language="english"
                )
                
                ai_response = conversation_context.get("response", "I understand your order.")
                session.add_ai_message(ai_response)  # This now works with the alias
                
                # Extract additional context
                response_context = {
                    "state": conversation_context.get("action", "general"),
                    "conversation_length": len(session.conversation_history),
                    "response_time": conversation_context.get("response_time", 0),
                    "model_used": conversation_context.get("model_used", "OpenRouter")
                }
                
            except Exception as ai_error:
                logger.error(f"OpenRouter AI error: {ai_error}")
                ai_response = "I understand your order request."
                session.add_ai_message(ai_response)
                response_context = {"state": "error", "model_used": "fallback"}
        else:
            ai_response = "I understand your order request."
            session.add_ai_message(ai_response)
            response_context = {"state": "no_ai", "model_used": "none"}
        
        logger.info(f"AI Response: {ai_response}")
        
        # Generate TTS
        if not tts_service.initialized:
            await tts_service.initialize()
        
        ai_audio_file = await tts_service.speak_text(ai_response)
        ai_audio_url = None
        if ai_audio_file and os.path.exists(ai_audio_file):
            ai_audio_url = f"/api/get-audio/{os.path.basename(ai_audio_file)}"
        
        # Update session timestamp - FIXED
        session.last_activity = time.time()  # Use time.time() instead of datetime.utcnow()
        
        # Prepare comprehensive response
        response_data = {
            "success": True,
            "session_id": session.session_id,
            "transcription": transcription,
            "confidence": confidence,
            "detected_items": detected_items,
            "order_modifications": order_modifications,
            "ai_response": ai_response,
            "ai_audio_url": ai_audio_url,
            "order_items": session.current_order.get("items", []),
            "order_total": session.current_order.get("total", 0),
            "conversation_history": session.conversation_history[-10:],  # Last 10 messages
            "conversation_state": response_context.get("state", "general"),
            "timestamp": int(time.time()),
            "debug_info": {
                "session_items_count": len(session.current_order.get("items", [])),
                "session_total": session.current_order.get("total", 0),
                "modification_action": order_modifications["action"],
                "items_after_processing": [item["name"] for item in session.current_order.get("items", [])]
            }
        }
        
        logger.info(f"✅ Response prepared: {response_data['debug_info']}")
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

# UPDATED CHAT ENDPOINT - OPENROUTER + SESSION MANAGEMENT
@app.post("/api/chat")
async def chat_with_ai(
    message: str = Form(...), 
    session_id: str = Form(default=None)
):
    """Chat with AI without voice (for testing) - Now using OpenRouter with session management"""
    try:
        logger.info(f"Chat message: {message}, session_id: {session_id}")
        
        # GET OR CREATE SESSION
        session = session_manager.get_or_create_session(session_id)
        logger.info(f"Using session: {session.session_id}")
        
        detected_items = detect_menu_items(message)
        
        # ADD NEW ITEMS TO SESSION ORDER
        if detected_items:
            session.add_order_items(detected_items)
            logger.info(f"Updated order from user message: {session.get_order_summary()}")
        
        # ADD USER MESSAGE TO SESSION HISTORY
        session.add_user_message(message)
        
        if openrouter_conversation_service.is_initialized:
            # Use session conversation history
            conversation_history = session.get_conversation_context(max_messages=8)
            
            # Get menu items from MongoDB
            menu_items = await menu_service.get_menu_items_flat()
            
            # Measure response time
            start_time = time.time()
            
            ai_result = await openrouter_conversation_service.generate_response(
                user_message=message,
                conversation_history=conversation_history,  # FULL CONTEXT
                current_order=session.current_order,  # PERSISTENT ORDER
                menu_items=menu_items,  # From MongoDB
                language="english"
            )
            
            response_time = time.time() - start_time
            
            ai_response = ai_result["response"]
            
            # ADD ASSISTANT RESPONSE TO SESSION HISTORY
            session.add_assistant_message(ai_response)

            
            # --- NEW: Heuristic to detect user confirmation so suggested items get added ---
            confirm_keywords = [
                "confirm", "that's it", "that sounds good", "ready to pay",
                "proceed", "confirm my order", "go ahead", "that's fine", "yes", "i'm ready to pay", "i am ready to pay"
            ]
            user_confirmed = any(k in message.lower() for k in confirm_keywords)
            if ai_result.get("action") and str(ai_result.get("action")).lower() in ["confirm", "complete", "order_item", "calculate"]:
                user_confirmed = True

            if user_confirmed:
                # Combine user-detected + assistant-detected and ensure they are added (dedup handled)
                combined = []
                if detected_items:
                    combined.extend(detected_items)
                if combined:
                    logger.info(f"Confirmation detected (chat) -> adding items to order: {[i['name'] for i in combined]}")
                    session.add_order_items(combined)
                context_state = "confirmed"
            else:
                context_state = ai_result.get("action", "general")
            
            context = {
                "state": ai_result.get("action", "general"),
                "order_items": session.current_order["items"],
                "total_price": session.current_order["total"],
                "conversation_count": len(session.conversation_history),
                "response_time": response_time,
                "model_used": ai_result.get("model_used", "OpenRouter")
            }
        else:
            ai_response = "OpenRouter conversation service is currently unavailable."
            context = {"state": "error", "order_items": [], "total_price": 0, "response_time": 0}
        
        return {
            "success": True,
            "session_id": session.session_id,  # RETURN SESSION ID
            "user_message": message,
            "ai_response": ai_response,
            "detected_items": detect_menu_items(message),
            "conversation_state": context.get("state"),
            "order_items": context.get("order_items", []),
            "order_total": context.get("total_price", 0),
            "conversation_length": context.get("conversation_count", 0),
            "response_time": context.get("response_time", 0),
            "model_used": context.get("model_used", "OpenRouter")
        }
        
    except Exception as e:
        logger.error(f"Chat error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/get-audio/{filename}")
async def get_audio(filename: str):
    """Serve generated audio files"""
    try:
        # Look for file in temp directory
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
    """Test audio generation and serving"""
    try:
        test_text = "This is a test of the QuickServe audio system powered by OpenRouter."
        logger.info(f"Testing audio with text: {test_text}")
        
        # Generate audio
        audio_file = await tts_service.speak_text(test_text)
        
        if audio_file and os.path.exists(audio_file):
            file_size = os.path.getsize(audio_file)
            filename = os.path.basename(audio_file)
            
            return {
                "success": True,
                "message": "Audio generated successfully",
                "audio_url": f"/api/get-audio/{filename}",
                "file_path": audio_file,
                "file_size": file_size,
                "direct_link": f"http://localhost:8000/api/get-audio/{filename}"
            }
        else:
            return {
                "success": False,
                "message": "Failed to generate audio",
                "audio_file": audio_file
            }
            
    except Exception as e:
        logger.error(f"Test audio error: {e}")
        return {
            "success": False,
            "error": str(e)
        }

@app.get("/api/test-menu-detection")
async def test_menu_detection(text: str = "chicken burger"):
    """Test menu item detection"""
    try:
        logger.info(f"Testing menu detection for: '{text}'")
        
        # Test detection using MongoDB menu service
        items = await menu_service.detect_items_from_text(text)
        menu_data = await menu_service.get_full_menu()
        
        return {
            "input_text": text,
            "detected_items": items,
            "menu_categories": list(menu_data.keys()),
            "total_menu_items": len(await menu_service.get_menu_items_flat())
        }
    except Exception as e:
        logger.error(f"Menu detection test error: {e}")
        return {
            "success": False,
            "error": str(e)
        }

# NEW ENDPOINT - Test OpenRouter directly
@app.get("/api/test-openrouter")
async def test_openrouter(message: str = "Hello, I want to order chicken"):
    """Test OpenRouter service directly"""
    try:
        if not openrouter_conversation_service.is_initialized:
            await openrouter_conversation_service.initialize()
        
        start_time = time.time()
        
        # Test conversation with MongoDB menu
        menu_items = await menu_service.get_menu_items_flat()
        
        test_result = await openrouter_conversation_service.generate_response(
            user_message=message,
            conversation_history=[],
            current_order={"items": []},
            menu_items=menu_items[:5],  # Limit for testing
            language="english"
        )
        
        response_time = time.time() - start_time
        
        return {
            "success": True,
            "test_message": message,
            "ai_response": test_result["response"],
            "action": test_result.get("action"),
            "confidence": test_result.get("confidence"),
            "model_used": test_result.get("model_used"),
            "response_time": round(response_time, 2),
            "service_status": "operational"
        }
        
    except Exception as e:
        logger.error(f"OpenRouter test error: {e}")
        return {
            "success": False,
            "error": str(e),
            "service_status": "error"
        }
# NEW SESSION MANAGEMENT ENDPOINTS
#####################################################################
@app.get("/api/session/{session_id}")
async def get_session_info(session_id: str):
    """Enhanced session info with better debugging"""
    session = session_manager.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    
    # Ensure order structures exist and are consistent
    if not hasattr(session, 'current_order') or not session.current_order:
        session.current_order = {"items": [], "total": 0.0}
    if not hasattr(session, 'order_summary') or not session.order_summary:
        session.order_summary = {"items": [], "total": 0.0}
    
    # Recalculate total to ensure accuracy
    if session.current_order.get("items"):
        calculated_total = sum(
            item.get("price", 0) * item.get("quantity", 1)
            for item in session.current_order["items"]
        )
        session.current_order["total"] = round(calculated_total, 2)
        session.order_summary = session.current_order.copy()
    
    response_data = {
        "success": True,
        "session_id": session.session_id,
        "conversation_history": session.conversation_history,
        "current_order": session.current_order,
        "order_summary": session.order_summary,
        "order_version": getattr(session, 'order_version', 0),
        "created_at": session.created_at,
        "last_activity": session.last_activity,
        "conversation_length": len(session.conversation_history),
        "timestamp": int(time.time()),
        "debug_info": {
            "current_order_items": len(session.current_order.get("items", [])),
            "order_summary_items": len(session.order_summary.get("items", [])),
            "current_order_total": session.current_order.get("total", 0),
            "order_summary_total": session.order_summary.get("total", 0),
            "items_detail": [
                {
                    "name": item.get("name"),
                    "quantity": item.get("quantity", 1),
                    "price": item.get("price", 0),
                    "total": item.get("price", 0) * item.get("quantity", 1)
                }
                for item in session.current_order.get("items", [])
            ]
        }
    }
    
    logger.info(f"Session {session_id} info - Items: {len(session.current_order.get('items', []))}, Total: ${session.current_order.get('total', 0):.2f}, Version: {getattr(session, 'order_version', 0)}")
    return response_data

@app.get("/api/sessions/stats")
async def get_session_stats():
    """Get session statistics"""
    stats = session_manager.get_session_stats()
    return {
        "success": True,
        "stats": stats,
        "cleanup_interval": session_manager.cleanup_interval,
        "session_timeout": session_manager.session_timeout
    }

@app.delete("/api/session/{session_id}")
async def delete_session(session_id: str):
    """Manually delete a session"""
    if session_id in session_manager.sessions:
        del session_manager.sessions[session_id]
        return {"success": True, "message": f"Session {session_id} deleted"}
    else:
        raise HTTPException(status_code=404, detail="Session not found")

@app.post("/api/sessions/cleanup")
async def manual_cleanup():
    """Manually trigger session cleanup"""
    session_manager.cleanup_inactive_sessions()
    stats = session_manager.get_session_stats()
    return {
        "success": True,
        "message": "Cleanup completed",
        "remaining_sessions": stats["total_sessions"]
    }

# Add enhanced order modification detection
def detect_order_modifications(text: str, current_order_items: List[Dict]) -> Dict:
    """
    Detect if user wants to modify their order (remove, change quantity, etc.)
    """
    text_lower = text.lower()
    modifications = {
        "action": "none",
        "items_to_remove": [],
        "items_to_modify": [],
        "clear_order": False
    }
    
    # Clear/reset order phrases
    clear_phrases = [
        "clear my order", "start over", "cancel everything", "remove everything",
        "clear cart", "empty cart", "restart order"
    ]
    
    if any(phrase in text_lower for phrase in clear_phrases):
        modifications["action"] = "clear"
        modifications["clear_order"] = True
        return modifications
    
    # Remove item phrases
    remove_phrases = [
        "remove", "delete", "take off", "don't want", "cancel",
        "take out", "exclude", "without"
    ]
    
    # Check for removal requests
    if any(phrase in text_lower for phrase in remove_phrases):
        modifications["action"] = "remove"
        # Try to find which items to remove
        for item in MENU_ITEMS_FLAT_DEPRECATED:
            if item["name"].lower() in text_lower:
                modifications["items_to_remove"].append(item)
    
    # Quantity modification phrases
    quantity_phrases = [
        "make it", "change to", "instead of", "modify to"
    ]
    
    if any(phrase in text_lower for phrase in quantity_phrases):
        modifications["action"] = "modify"
        # Extract quantity and item modifications
        import re
        quantity_match = re.search(r'(\d+)', text_lower)
        if quantity_match:
            new_quantity = int(quantity_match.group(1))
            for item in MENU_ITEMS_FLAT_DEPRECATED:
                if item["name"].lower() in text_lower:
                    modifications["items_to_modify"].append({
                        "item": item,
                        "new_quantity": new_quantity
                    })
    
    return modifications

def extract_quantities_from_text(text: str, detected_items: List[Dict]) -> List[Dict]:
    """
    Extract quantities mentioned in text for detected items
    Returns items with updated quantity field
    """
    import re
    
    # Quantity word mapping
    quantity_words = {
        'one': 1, 'two': 2, 'three': 3, 'four': 4, 'five': 5,
        'six': 6, 'seven': 7, 'eight': 8, 'nine': 9, 'ten': 10
    }
    
    text_lower = text.lower()
    items_with_qty = []
    
    for item in detected_items:
        item_copy = dict(item)
        item_name = item['name'].lower()
        
        # Look for pattern: "NUMBER item_name" or "NUMBER_WORD item_name"
        # Example: "2 burgers", "two mountain dews"
        
        # Find position of item name in text
        item_pos = text_lower.find(item_name)
        if item_pos == -1:
            # Try finding by keywords
            keywords = item_name.split()
            for keyword in keywords:
                if len(keyword) > 3:
                    item_pos = text_lower.find(keyword)
                    if item_pos != -1:
                        break
        
        if item_pos != -1:
            # Look backwards for quantity (up to 20 chars before item name)
            search_start = max(0, item_pos - 20)
            prefix_text = text_lower[search_start:item_pos]
            
            # Check for digit
            digit_match = re.search(r'(\d+)', prefix_text)
            if digit_match:
                qty = int(digit_match.group(1))
                item_copy['detected_quantity'] = qty
                logger.info(f"📊 Quantity detected: {qty}x {item['name']}")
                items_with_qty.append(item_copy)
                continue
            
            # Check for word
            for word, num in quantity_words.items():
                if word in prefix_text:
                    item_copy['detected_quantity'] = num
                    logger.info(f"📊 Quantity detected: {num}x {item['name']}")
                    items_with_qty.append(item_copy)
                    break
            else:
                items_with_qty.append(item_copy)
        else:
            items_with_qty.append(item_copy)
    
    return items_with_qty

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main_demo:app", host="0.0.0.0", port=8000, reload=True)

# =====================================================================================

# import uvicorn
# from contextlib import asynccontextmanager
# from app import create_app
# import logging

# logging.basicConfig(
#     level=logging.INFO,
#     format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
# )

# logger = logging.getLogger(__name__)

# @asynccontextmanager
# async def lifespan(app):
#     """Handle startup and shutdown events"""
#     # Startup
#     logger.info("Starting QuickServe API...")
#     logger.info("QuickServe API started successfully")
#     yield
#     # Shutdown
#     logger.info("Shutting down QuickServe API...")

# app = create_app()
# app.router.lifespan_context = lifespan

# if __name__ == "__main__":
#     uvicorn.run(
#         "main:app",
#         host="0.0.0.0",
#         port=8000,
#         reload=True,
#         log_level="info"
#     )