import logging
import torch
import numpy as np
import librosa
from pathlib import Path
import gc
import os
import subprocess
import tempfile
import warnings

# Suppress Transformers internal warnings that have no functional impact:
# 1. "attention_mask is not set" — decoder-side warning when pad_token == eos_token
# 2. "Passing a tuple of past_key_values is deprecated" — library internal, fixed in future versions
warnings.filterwarnings("ignore", message=".*attention_mask is not set.*")
warnings.filterwarnings("ignore", message=".*past_key_values.*", category=FutureWarning)

logger = logging.getLogger(__name__)

# Configuration
WHISPER_AVAILABLE = False
whisper_model = None
whisper_processor = None
DEVICE = "cpu"

# Model paths
BASE_MODEL_NAME = "openai/whisper-large-v2"
ADAPTER_MODEL_NAME = "tannmayy14/whisper-finetuned-final"
MERGED_MODEL_DIR = Path(__file__).parent / "models" / "whisper_merged"

# Memory optimization settings
USE_8BIT = False  # Set to True if you have limited VRAM (< 10GB)
USE_FLASH_ATTENTION = True  # Faster attention if available

# Audio formats that librosa/soundfile can read natively (fast path)
NATIVE_AUDIO_FORMATS = {'.wav', '.flac', '.ogg', '.mp3'}


def clear_gpu_memory():
    """Aggressively clear GPU memory"""
    gc.collect()
    if torch.cuda.is_available():
        torch.cuda.empty_cache()
        torch.cuda.synchronize()


def get_optimal_dtype():
    """Determine optimal dtype based on GPU capabilities"""
    if not torch.cuda.is_available():
        return torch.float32
    
    # Check for BF16 support (Ampere+ GPUs)
    if torch.cuda.is_bf16_supported():
        logger.info("Using BF16 precision (Ampere+ GPU detected)")
        return torch.bfloat16
    else:
        logger.info("Using FP16 precision")
        return torch.float16


def convert_to_wav(audio_path: str) -> str:
    """
    Convert non-native audio formats (webm, m4a, etc.) to WAV using ffmpeg.
    Returns path to the converted WAV file, or original path if already native.
    """
    ext = Path(audio_path).suffix.lower()
    
    if ext in NATIVE_AUDIO_FORMATS:
        return audio_path  # No conversion needed
    
    logger.info(f"🔄 Converting {ext} → .wav using ffmpeg...")
    
    # Create temp WAV file
    wav_path = audio_path.rsplit('.', 1)[0] + '_converted.wav'
    
    try:
        result = subprocess.run(
            [
                'ffmpeg', '-y',           # Overwrite output
                '-i', audio_path,          # Input file
                '-ar', '16000',            # Resample to 16kHz
                '-ac', '1',                # Mono
                '-sample_fmt', 's16',      # 16-bit PCM
                '-f', 'wav',               # Output format
                wav_path
            ],
            capture_output=True,
            text=True,
            timeout=30
        )
        
        if result.returncode != 0:
            logger.error(f"ffmpeg error: {result.stderr}")
            raise RuntimeError(f"ffmpeg conversion failed: {result.stderr[:200]}")
        
        logger.info(f"✅ Converted to WAV: {wav_path}")
        return wav_path
        
    except FileNotFoundError:
        logger.warning("⚠️ ffmpeg not found, trying pydub fallback...")
        try:
            from pydub import AudioSegment
            audio = AudioSegment.from_file(audio_path)
            audio = audio.set_frame_rate(16000).set_channels(1).set_sample_width(2)
            audio.export(wav_path, format="wav")
            logger.info(f"✅ Converted to WAV via pydub: {wav_path}")
            return wav_path
        except Exception as e:
            logger.error(f"pydub fallback also failed: {e}")
            raise RuntimeError(
                f"Cannot convert {ext} audio. Install ffmpeg: "
                "https://ffmpeg.org/download.html or run: conda install ffmpeg"
            )


def _get_hf_token() -> str | None:
    """Get HuggingFace token for downloading gated/private models."""
    try:
        from app.config import settings as _settings
        token = getattr(_settings, "HF_TOKEN", None)
        if token:
            return token
    except Exception:
        pass
    return os.environ.get("HF_TOKEN") or os.environ.get("HUGGING_FACE_HUB_TOKEN")


def merge_and_save_model():
    """
    Load base model, apply LoRA adapter, merge weights, and save locally.
    This only runs once - subsequent loads use the merged model.
    """
    logger.info("🔄 Merging LoRA adapter with base model (one-time operation)...")
    
    try:
        from transformers import WhisperForConditionalGeneration, WhisperProcessor
    except ImportError as e:
        logger.error("❌ transformers library not installed: %s", e)
        logger.error("   Run: pip install transformers")
        return False

    try:
        from peft import PeftModel
    except ImportError as e:
        logger.error("❌ peft library not installed: %s", e)
        logger.error("   Run: pip install peft")
        return False

    try:
        clear_gpu_memory()
        hf_token = _get_hf_token()
        if hf_token:
            logger.info("Using HuggingFace token for model download")
        
        # Create output directory
        MERGED_MODEL_DIR.mkdir(parents=True, exist_ok=True)
        
        # Load processor from adapter (has tokenizer files)
        logger.info(f"Loading processor from {ADAPTER_MODEL_NAME}...")
        processor = WhisperProcessor.from_pretrained(
            ADAPTER_MODEL_NAME,
            token=hf_token,
        )
        
        # Load base model in FP32 for merging (more stable)
        logger.info(f"Loading base model {BASE_MODEL_NAME}...")
        base_model = WhisperForConditionalGeneration.from_pretrained(
            BASE_MODEL_NAME,
            torch_dtype=torch.float32,
            low_cpu_mem_usage=True,
            device_map="cpu",  # Load on CPU for merging
            token=hf_token,
        )
        
        # Load and apply LoRA adapter
        logger.info(f"Loading LoRA adapter from {ADAPTER_MODEL_NAME}...")
        model_with_adapter = PeftModel.from_pretrained(
            base_model,
            ADAPTER_MODEL_NAME,
            torch_dtype=torch.float32,
            device_map="cpu",
            token=hf_token,
        )
        
        # Merge LoRA weights into base model
        logger.info("Merging adapter weights...")
        merged_model = model_with_adapter.merge_and_unload()
        
        # Save merged model
        logger.info(f"Saving merged model to {MERGED_MODEL_DIR}...")
        merged_model.save_pretrained(
            MERGED_MODEL_DIR,
            safe_serialization=True,
            max_shard_size="2GB"
        )
        processor.save_pretrained(MERGED_MODEL_DIR)
        
        # Cleanup
        del base_model, model_with_adapter, merged_model
        clear_gpu_memory()
        
        logger.info("✅ Model merged and saved successfully!")
        return True
        
    except Exception as e:
        logger.error(f"❌ Model merging failed: {e}")
        logger.debug("Full traceback:", exc_info=True)
        return False


def load_merged_model():
    """Load the pre-merged model with optimal settings"""
    global whisper_model, whisper_processor, DEVICE, WHISPER_AVAILABLE
    
    try:
        from transformers import WhisperForConditionalGeneration, WhisperProcessor
        
        clear_gpu_memory()
        
        # Determine device and dtype
        DEVICE = "cuda" if torch.cuda.is_available() else "cpu"
        optimal_dtype = get_optimal_dtype()
        
        logger.info(f"Loading merged model from {MERGED_MODEL_DIR}...")
        logger.info(f"Device: {DEVICE}, Dtype: {optimal_dtype}")
        
        # Load processor
        whisper_processor = WhisperProcessor.from_pretrained(str(MERGED_MODEL_DIR))
        
        # Load model with memory optimizations
        if USE_8BIT and DEVICE == "cuda":
            try:
                from transformers import BitsAndBytesConfig
                
                quantization_config = BitsAndBytesConfig(
                    load_in_8bit=True,
                    llm_int8_threshold=6.0,
                    llm_int8_has_fp16_weight=True
                )
                
                whisper_model = WhisperForConditionalGeneration.from_pretrained(
                    str(MERGED_MODEL_DIR),
                    quantization_config=quantization_config,
                    device_map="auto",
                    low_cpu_mem_usage=True
                )
                logger.info("✅ Model loaded in 8-bit quantization")
                
            except ImportError:
                logger.warning("bitsandbytes not available, falling back to FP16")
                whisper_model = WhisperForConditionalGeneration.from_pretrained(
                    str(MERGED_MODEL_DIR),
                    torch_dtype=optimal_dtype,
                    device_map="auto",
                    low_cpu_mem_usage=True
                )
        else:
            # Standard FP16/BF16 loading
            whisper_model = WhisperForConditionalGeneration.from_pretrained(
                str(MERGED_MODEL_DIR),
                torch_dtype=optimal_dtype,
                device_map="auto" if DEVICE == "cuda" else None,
                low_cpu_mem_usage=True
            )
            
            if DEVICE == "cpu":
                whisper_model = whisper_model.to(DEVICE)
        
        whisper_model.eval()
        
        # Enable memory-efficient attention if available
        if hasattr(whisper_model.config, 'use_cache'):
            whisper_model.config.use_cache = True
        
        WHISPER_AVAILABLE = True
        
        # Log memory usage
        if DEVICE == "cuda":
            allocated = torch.cuda.memory_allocated() / 1024**3
            reserved = torch.cuda.memory_reserved() / 1024**3
            logger.info(f"GPU Memory: {allocated:.2f}GB allocated, {reserved:.2f}GB reserved")
        
        logger.info("✅ Merged Whisper model loaded successfully!")
        return True
        
    except Exception as e:
        logger.error(f"❌ Failed to load merged model: {e}")
        logger.debug("Full traceback:", exc_info=True)
        WHISPER_AVAILABLE = False
        return False


def initialize_whisper():
    """
    Main initialization function:
    1. Check if merged model exists
    2. If not, merge and save
    3. Load the merged model
    """
    global WHISPER_AVAILABLE
    
    logger.info("🚀 Initializing Whisper service...")
    
    # Check if merged model already exists
    merged_model_file = MERGED_MODEL_DIR / "model.safetensors"
    merged_model_file_alt = MERGED_MODEL_DIR / "pytorch_model.bin"
    merged_model_sharded = MERGED_MODEL_DIR / "model-00001-of-00002.safetensors"
    
    model_exists = (
        merged_model_file.exists() or 
        merged_model_file_alt.exists() or 
        merged_model_sharded.exists()
    )
    
    if model_exists:
        logger.info("📁 Found existing merged model, loading...")
    else:
        logger.info("📁 Merged model not found, creating...")
        if not merge_and_save_model():
            logger.error("❌ Could not create merged model")
            WHISPER_AVAILABLE = False
            return False
    
    # Load the merged model
    return load_merged_model()


# Initialize on module import — LAZY: defer to explicit call
logger.info("⏳ Whisper service will be initialized on first use or during app startup")


def preprocess_audio(audio_path: str, target_sample_rate: int = 16000) -> np.ndarray:
    """Load and normalize audio using librosa with format conversion for non-native formats"""
    converted_path = None
    try:
        # Convert webm/m4a/etc. to WAV first (fast path skips if already .wav)
        converted_path = convert_to_wav(audio_path)
        
        # Now librosa can use soundfile (fast) instead of audioread (slow)
        audio, sr = librosa.load(converted_path, sr=target_sample_rate, mono=True)
        
        # Normalize audio
        if np.max(np.abs(audio)) > 0:
            audio = audio / np.max(np.abs(audio))
        
        # Trim silence
        audio, _ = librosa.effects.trim(audio, top_db=20)
        
        return audio
        
    except Exception as e:
        logger.error(f"Audio preprocessing error: {e}")
        raise
    finally:
        # Clean up converted temp file (don't delete the original)
        if converted_path and converted_path != audio_path and os.path.exists(converted_path):
            try:
                os.remove(converted_path)
            except OSError:
                pass


def detect_code_switching(text: str) -> list:
    """Detect Latin vs Devanagari scripts"""
    languages = set()
    
    if any('a' <= c.lower() <= 'z' for c in text if c.isalpha()):
        languages.add("english")
    if any('\u0900' <= c <= '\u097F' for c in text):
        languages.add("hindi")
    
    return list(languages) if languages else ["english"]


def normalize_whisper_language(language: str) -> str:
    """Normalize client language selection to Whisper language tokens."""
    value = (language or "").strip().lower()
    if value in {"hi", "hindi", "hi-in", "hi_in"}:
        return "hindi"
    if value in {"mr", "marathi", "mr-in", "mr_in"}:
        return "marathi"
    return "english"


@torch.inference_mode()
def transcribe_with_code_switching(audio_path: str, language: str = "english") -> dict:
    """
    Transcribe audio using the merged finetuned Whisper model.
    Optimized for GPU inference with memory management.
    """
    global whisper_model, whisper_processor, DEVICE
    
    if not WHISPER_AVAILABLE or whisper_model is None:
        raise RuntimeError("Whisper model not available. Check initialization logs.")
    
    try:
        logger.info(f"📝 Transcribing: {audio_path}")
        
        # Preprocess audio (handles webm→wav conversion automatically)
        audio = preprocess_audio(audio_path)
        
        # Check audio duration (Whisper has 30s limit per chunk)
        duration = len(audio) / 16000
        logger.info(f"Audio duration: {duration:.2f}s")
        
        # Prepare input features
        inputs = whisper_processor(
            audio,
            sampling_rate=16000,
            return_tensors="pt",
        )

        # Move to device with appropriate dtype
        model_dtype = whisper_model.dtype if hasattr(whisper_model, 'dtype') else torch.float16

        input_features = inputs.input_features.to(
            device=DEVICE,
            dtype=model_dtype
        )

        # Explicitly construct attention mask to avoid the
        # "attention_mask is not set" warning from Transformers.
        # Shape: (batch_size, feature_length) — all ones (no padding).
        attention_mask = torch.ones(
            input_features.shape[:2], dtype=torch.long, device=DEVICE
        )
        
        # Handle potential OOM gracefully
        try:
            whisper_language = normalize_whisper_language(language)

            # Get decoder prompt IDs for selected transcription language
            forced_decoder_ids = whisper_processor.get_decoder_prompt_ids(
                language=whisper_language,
                task="transcribe"
            )
            
            # Build generate kwargs
            generate_kwargs = {
                "input_features": input_features,
                "forced_decoder_ids": forced_decoder_ids,
                "max_new_tokens": 256,
                "num_beams": 2,
                "temperature": 0.0,
                "do_sample": False,
                "return_timestamps": False,
                "compression_ratio_threshold": 1.35,
                "logprob_threshold": -1.0,
                "no_speech_threshold": 0.6,
            }
            
            # Add attention mask if available
            if attention_mask is not None:
                generate_kwargs["attention_mask"] = attention_mask
            
            # Generate transcription
            generated_ids = whisper_model.generate(**generate_kwargs)
            
        except torch.cuda.OutOfMemoryError:
            logger.warning("⚠️ GPU OOM, attempting with reduced settings...")
            clear_gpu_memory()
            
            # Retry with reduced settings
            retry_kwargs = {
                "input_features": input_features,
                "max_new_tokens": 128,
                "num_beams": 1,
                "do_sample": False,
            }
            if attention_mask is not None:
                retry_kwargs["attention_mask"] = attention_mask
            
            generated_ids = whisper_model.generate(**retry_kwargs)
        
        # Decode transcription
        transcription = whisper_processor.batch_decode(
            generated_ids, 
            skip_special_tokens=True
        )[0].strip()
        
        # Detect languages in output
        detected_languages = detect_code_switching(transcription)
        
        # Calculate confidence (simplified)
        confidence = 0.95 if transcription else 0.0
        
        # Determine language label
        if len(detected_languages) > 1:
            language = "mixed"
        elif detected_languages:
            language = detected_languages[0]
        else:
            language = "en"
        
        logger.info(f"✅ Transcription complete: '{transcription[:100]}...'")
        
        # Cleanup
        del input_features, generated_ids
        if attention_mask is not None:
            del attention_mask
        if DEVICE == "cuda":
            torch.cuda.empty_cache()
        
        return {
            "text": transcription,
            "language": language,
            "detected_languages": detected_languages,
            "confidence": confidence
        }
        
    except Exception as e:
        logger.error(f"❌ Transcription error: {e}")
        logger.debug("Full traceback:", exc_info=True)
        raise


def get_model_info() -> dict:
    """Get information about the loaded model"""
    info = {
        "available": WHISPER_AVAILABLE,
        "device": DEVICE,
        "model_path": str(MERGED_MODEL_DIR),
        "base_model": BASE_MODEL_NAME,
        "adapter": ADAPTER_MODEL_NAME
    }
    
    if WHISPER_AVAILABLE and whisper_model is not None:
        info["dtype"] = str(whisper_model.dtype) if hasattr(whisper_model, 'dtype') else "unknown"
        info["parameters"] = sum(p.numel() for p in whisper_model.parameters())
        
        if DEVICE == "cuda":
            info["gpu_memory_allocated_gb"] = round(torch.cuda.memory_allocated() / 1024**3, 2)
            info["gpu_memory_reserved_gb"] = round(torch.cuda.memory_reserved() / 1024**3, 2)
    
    return info


# Export for use in main_demo.py
__all__ = [
    'WHISPER_AVAILABLE',
    'transcribe_with_code_switching',
    'preprocess_audio',
    'detect_code_switching',
    'get_model_info',
    'initialize_whisper'
]
