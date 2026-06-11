import torch
import logging
import os
from pathlib import Path
from transformers import WhisperProcessor, WhisperForConditionalGeneration
from peft import PeftModel, PeftConfig
import whisper
from app.config import settings

# Import all ASR services
from .openai_whisper_service import OpenAIWhisperService

logger = logging.getLogger(__name__)

class UnifiedASRService:
    """Unified ASR service with multiple fallback options"""
    
    def __init__(self):
        self.primary_service = None
        self.fallback_services = []
        self.initialized = False
        
    async def initialize(self):
        """Initialize ASR services in priority order"""
        try:
            # Priority 1: OpenAI Whisper (Free, Best for demo)
            try:
                openai_whisper = OpenAIWhisperService()
                if await openai_whisper.initialize():
                    self.primary_service = openai_whisper
                    logger.info("✅ Primary ASR: OpenAI Whisper (Local)")
                else:
                    raise Exception("OpenAI Whisper failed to initialize")
            except Exception as e:
                logger.warning(f"OpenAI Whisper unavailable: {e}")
            
            if not self.primary_service:
                raise Exception("No ASR services available!")
                
            self.initialized = True
            logger.info(f"ASR Service initialized with {len(self.fallback_services)} fallbacks")
            
        except Exception as e:
            logger.error(f"ASR Service initialization failed: {e}")
            raise
    
    async def transcribe_audio(self, audio_file_path: str) -> dict:
        """Transcribe audio with automatic fallback"""
        if not self.initialized:
            await self.initialize()
        
        # Try primary service
        try:
            result = await self.primary_service.transcribe_audio(audio_file_path)
            logger.info(f"✅ Transcription successful with primary service")
            return result
        except Exception as e:
            logger.warning(f"Primary ASR failed: {e}")
        
        # Try fallback services
        for i, service in enumerate(self.fallback_services):
            try:
                result = await service.transcribe_audio(audio_file_path)
                logger.info(f"✅ Transcription successful with fallback {i+1}")
                return result
            except Exception as e:
                logger.warning(f"Fallback {i+1} ASR failed: {e}")
        
        # All services failed
        raise Exception("All ASR services failed!")

# Global instance
asr_service = UnifiedASRService()