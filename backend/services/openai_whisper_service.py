import whisper
import torch
import logging
import tempfile
import os
from pathlib import Path

logger = logging.getLogger(__name__)

class OpenAIWhisperService:
    """Free OpenAI Whisper - No API key needed!"""
    
    def __init__(self):
        self.model = None
        self.model_size = "base"  # Options: tiny, base, small, medium, large
        self.device = "cuda" if torch.cuda.is_available() else "cpu"
        
    async def initialize(self):
        """Initialize Whisper model"""
        try:
            logger.info(f"Loading OpenAI Whisper {self.model_size} model...")
            self.model = whisper.load_model(self.model_size, device=self.device)
            logger.info(f"Whisper model loaded successfully on {self.device}")
            return True
        except Exception as e:
            logger.error(f"Failed to load Whisper model: {e}")
            return False
    
    async def transcribe_audio(self, audio_file_path: str) -> dict:
        """Transcribe audio file"""
        try:
            if not self.model:
                await self.initialize()
            
            # Transcribe with Whisper
            result = self.model.transcribe(
                audio_file_path,
                language="en",  # Force English for Indian English
                task="transcribe",
                temperature=0.0,  # Deterministic output
                best_of=1,
                beam_size=1,
                word_timestamps=True  # Get word-level timestamps
            )
            
            return {
                "transcription": result["text"].strip(),
                "confidence": self._calculate_confidence(result),
                "language": result.get("language", "en"),
                "segments": result.get("segments", []),
                "model_used": f"whisper-{self.model_size}"
            }
            
        except Exception as e:
            logger.error(f"Transcription failed: {e}")
            raise Exception(f"Whisper transcription error: {str(e)}")
    
    def _calculate_confidence(self, result) -> float:
        """Calculate average confidence from segments"""
        try:
            segments = result.get("segments", [])
            if not segments:
                return 0.8  # Default confidence
            
            # Average confidence across all segments
            confidences = [seg.get("avg_logprob", -1.0) for seg in segments]
            avg_logprob = sum(confidences) / len(confidences)
            
            # Convert log probability to confidence (0-1)
            confidence = max(0.0, min(1.0, (avg_logprob + 1.0)))
            return confidence
            
        except:
            return 0.8  # Fallback confidence