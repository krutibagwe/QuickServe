import torch
import numpy as np
import soundfile as sf # pyright: ignore[reportMissingImports]
from transformers import AutoTokenizer, AutoModel # pyright: ignore[reportMissingImports]
import tempfile
import logging
from typing import Union
import asyncio
from concurrent.futures import ThreadPoolExecutor
import io
import base64
import os

logger = logging.getLogger(__name__)

class IndicTTSService:
    def __init__(self):
        self.model = None
        self.tokenizer = None
        self.is_initialized = False
        self.executor = ThreadPoolExecutor(max_workers=2)
        
        # IndicTTS configuration
        self.sample_rate = 22050
        self.supported_languages = [
            'hindi', 'bengali', 'gujarati', 'marathi', 'tamil', 
            'telugu', 'kannada', 'malayalam', 'english'
        ]
        
    async def initialize(self, language: str = 'english'):
        """Initialize IndicTTS model"""
        try:
            logger.info(f"Initializing IndicTTS for language: {language}")
            
            if language not in self.supported_languages:
                raise ValueError(f"Language {language} not supported. Available: {self.supported_languages}")
            
            # Load IndicTTS model (replace with actual model path from your setup)
            model_name = f"ai4bharat/indic-tts-{language}"
            
            # For CPU inference (change to cuda if you have GPU)
            device = "cuda" if torch.cuda.is_available() else "cpu"
            
            self.tokenizer = AutoTokenizer.from_pretrained(
                model_name,
                cache_dir=os.getenv("HUGGINGFACE_CACHE_DIR", None)
            )
            
            self.model = AutoModel.from_pretrained(
                model_name,
                cache_dir=os.getenv("HUGGINGFACE_CACHE_DIR", None),
                torch_dtype=torch.float16 if device == "cuda" else torch.float32
            ).to(device)
            
            self.is_initialized = True
            logger.info(f"IndicTTS initialized successfully for {language}")
            
        except Exception as e:
            logger.error(f"Error initializing IndicTTS: {e}")
            raise
    
    async def text_to_speech(self, text: str, language: str = 'english') -> bytes:
        """Convert text to speech and return audio bytes"""
        if not self.is_initialized:
            await self.initialize(language)
        
        try:
            # Run TTS in thread pool to avoid blocking
            audio_data = await asyncio.get_event_loop().run_in_executor(
                self.executor, 
                self._generate_speech, 
                text, 
                language
            )
            
            # Convert to bytes
            with io.BytesIO() as buffer:
                sf.write(buffer, audio_data, self.sample_rate, format='WAV')
                buffer.seek(0)
                audio_bytes = buffer.read()
            
            logger.info(f"Generated {len(audio_bytes)} bytes of audio for text: {text[:50]}...")
            return audio_bytes
            
        except Exception as e:
            logger.error(f"Error in text_to_speech: {e}")
            raise
    
    def _generate_speech(self, text: str, language: str) -> np.ndarray:
        """Internal method to generate speech (runs in thread)"""
        try:
            # Tokenize input text
            inputs = self.tokenizer(
                text, 
                return_tensors="pt", 
                padding=True, 
                truncation=True,
                max_length=512
            )
            
            # Move to device
            device = next(self.model.parameters()).device
            inputs = {k: v.to(device) for k, v in inputs.items()}
            
            # Generate audio
            with torch.no_grad():
                audio_output = self.model(**inputs)
                
                # Extract audio tensor (adjust based on actual IndicTTS output format)
                if hasattr(audio_output, 'audio'):
                    audio_tensor = audio_output.audio
                elif hasattr(audio_output, 'waveform'):
                    audio_tensor = audio_output.waveform
                else:
                    # Fallback - adjust based on actual model output
                    audio_tensor = audio_output.last_hidden_state
            
            # Convert to numpy and ensure correct format
            audio_np = audio_tensor.cpu().numpy().squeeze()
            
            # Normalize audio
            if audio_np.max() > 1.0 or audio_np.min() < -1.0:
                audio_np = audio_np / np.max(np.abs(audio_np))
            
            return audio_np
            
        except Exception as e:
            logger.error(f"Error in _generate_speech: {e}")
            # Return silence as fallback
            return np.zeros(int(self.sample_rate * 2))  # 2 seconds of silence
    
    async def text_to_speech_base64(self, text: str, language: str = 'english') -> str:
        """Convert text to speech and return as base64 string"""
        audio_bytes = await self.text_to_speech(text, language)
        return base64.b64encode(audio_bytes).decode('utf-8')

# Global TTS service instance
indic_tts_service = IndicTTSService()