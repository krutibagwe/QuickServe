"""
Real-time audio streaming service using WebSockets.
Accumulates audio chunks, detects voice activity (silence),
and triggers Whisper transcription in near real-time.
"""

import asyncio
import logging
import io
import wave
import struct
import time
import numpy as np
import tempfile
import os
from pathlib import Path
from typing import Optional, Callable, Awaitable
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)


@dataclass
class StreamConfig:
    """Configuration for audio streaming"""
    sample_rate: int = 16000
    channels: int = 1
    sample_width: int = 2  # 16-bit PCM
    
    # Voice Activity Detection (VAD) settings
    silence_threshold: float = 0.01      # RMS threshold for silence
    silence_duration: float = 0.8       # Seconds of silence before triggering transcription
    min_speech_duration: float = 0.5     # Minimum speech duration to process (skip noise)
    max_buffer_duration: float = 300.0    # Max seconds before forced transcription (Whisper limit)
    
    # Chunk settings
    chunk_duration: float = 0.1          # Expected duration per chunk (100ms)


@dataclass
class StreamSession:
    """State for a single streaming session"""
    session_id: str
    config: StreamConfig = field(default_factory=StreamConfig)
    
    # Audio buffer
    audio_buffer: bytearray = field(default_factory=bytearray)
    
    # VAD state
    is_speaking: bool = False
    silence_start: Optional[float] = None
    speech_start: Optional[float] = None
    last_chunk_time: float = field(default_factory=time.time)
    
    # Processing state
    is_processing: bool = False
    chunks_received: int = 0
    total_transcriptions: int = 0
    
    @property
    def buffer_duration(self) -> float:
        """Current buffer duration in seconds"""
        bytes_per_second = self.config.sample_rate * self.config.channels * self.config.sample_width
        if bytes_per_second == 0:
            return 0.0
        return len(self.audio_buffer) / bytes_per_second
    
    def clear_buffer(self):
        """Clear the audio buffer"""
        self.audio_buffer = bytearray()
        self.is_speaking = False
        self.silence_start = None
        self.speech_start = None


class AudioStreamService:
    """
    Manages real-time audio streaming sessions.
    Handles chunk accumulation, VAD, and triggers transcription.
    """
    
    def __init__(self):
        self.active_sessions: dict[str, StreamSession] = {}
        self._lock = asyncio.Lock()
    
    def create_session(self, session_id: str, config: Optional[StreamConfig] = None) -> StreamSession:
        """Create a new streaming session"""
        session = StreamSession(
            session_id=session_id,
            config=config or StreamConfig()
        )
        self.active_sessions[session_id] = session
        logger.info(f"🎙️ Stream session created: {session_id}")
        return session
    
    def get_session(self, session_id: str) -> Optional[StreamSession]:
        """Get an existing session"""
        return self.active_sessions.get(session_id)
    
    def remove_session(self, session_id: str):
        """Remove a streaming session"""
        if session_id in self.active_sessions:
            self.active_sessions[session_id].clear_buffer()
            del self.active_sessions[session_id]
            logger.info(f"🎙️ Stream session removed: {session_id}")
    
    def compute_rms(self, audio_bytes: bytes, sample_width: int = 2) -> float:
        """Compute RMS energy of audio chunk for VAD"""
        if not audio_bytes or len(audio_bytes) < sample_width:
            return 0.0
        
        try:
            # Parse 16-bit PCM samples
            n_samples = len(audio_bytes) // sample_width
            if n_samples == 0:
                return 0.0
            
            samples = struct.unpack(f'<{n_samples}h', audio_bytes[:n_samples * sample_width])
            
            # Normalize to [-1, 1]
            arr = np.array(samples, dtype=np.float32) / 32768.0
            
            # RMS
            rms = float(np.sqrt(np.mean(arr ** 2)))
            return rms
        except Exception:
            return 0.0
    
    def process_chunk(self, session: StreamSession, chunk: bytes) -> dict:
        """
        Process an incoming audio chunk. Returns status dict:
        {
            "action": "continue" | "transcribe" | "silence",
            "buffer_duration": float,
            "is_speaking": bool,
            "rms": float
        }
        """
        now = time.time()
        session.chunks_received += 1
        session.last_chunk_time = now
        
        # Compute energy
        rms = self.compute_rms(chunk, session.config.sample_width)
        is_voice = rms > session.config.silence_threshold
        
        result = {
            "action": "continue",
            "buffer_duration": session.buffer_duration,
            "is_speaking": session.is_speaking,
            "rms": round(rms, 6),
        }
        
        if is_voice:
            # Speech detected
            if not session.is_speaking:
                session.is_speaking = True
                session.speech_start = now
                session.silence_start = None
                logger.debug(f"🗣️ [{session.session_id}] Speech started")
            
            # Append to buffer
            session.audio_buffer.extend(chunk)
            session.silence_start = None
            result["is_speaking"] = True
            
        else:
            # Silence detected
            if session.is_speaking:
                # We were speaking, now silence
                if session.silence_start is None:
                    session.silence_start = now
                
                # Still append audio during silence gap (captures trailing words)
                session.audio_buffer.extend(chunk)
                
                silence_elapsed = now - session.silence_start
                
                if silence_elapsed >= session.config.silence_duration:
                    # Enough silence — check if we have enough speech
                    if session.buffer_duration >= session.config.min_speech_duration:
                        result["action"] = "transcribe"
                        logger.info(
                            f"🔇 [{session.session_id}] Silence detected after "
                            f"{session.buffer_duration:.1f}s speech → transcribing"
                        )
                    else:
                        # Too short, likely noise
                        result["action"] = "silence"
                        session.clear_buffer()
                        logger.debug(f"🔇 [{session.session_id}] Short noise ignored")
            else:
                # Continued silence, not speaking
                result["action"] = "silence"
        
        # Force transcription if buffer exceeds max duration
        if session.buffer_duration >= session.config.max_buffer_duration:
            if len(session.audio_buffer) > 0:
                result["action"] = "transcribe"
                logger.info(
                    f"⏰ [{session.session_id}] Max buffer duration reached "
                    f"({session.buffer_duration:.1f}s) → force transcribing"
                )
        
        result["buffer_duration"] = round(session.buffer_duration, 2)
        return result
    
    def extract_audio_for_transcription(self, session: StreamSession) -> Optional[str]:
        """
        Extract buffered audio to a temporary WAV file for Whisper transcription.
        Clears the buffer after extraction.
        Returns the path to the temp WAV file, or None if buffer is empty.
        """
        if not session.audio_buffer:
            return None
        
        try:
            audio_data = bytes(session.audio_buffer)
            session.clear_buffer()
            session.total_transcriptions += 1
            
            # Write to temp WAV file
            temp_fd, temp_path = tempfile.mkstemp(suffix='.wav', prefix='stream_audio_')
            os.close(temp_fd)
            
            with wave.open(temp_path, 'wb') as wf:
                wf.setnchannels(session.config.channels)
                wf.setsampwidth(session.config.sample_width)
                wf.setframerate(session.config.sample_rate)
                wf.writeframes(audio_data)
            
            duration = len(audio_data) / (
                session.config.sample_rate * session.config.channels * session.config.sample_width
            )
            logger.info(f"📁 [{session.session_id}] Extracted {duration:.1f}s audio → {temp_path}")
            
            return temp_path
            
        except Exception as e:
            logger.error(f"❌ Failed to extract audio: {e}")
            return None
    
    def get_stats(self) -> dict:
        """Get stats for all active sessions"""
        return {
            "active_sessions": len(self.active_sessions),
            "sessions": {
                sid: {
                    "chunks_received": s.chunks_received,
                    "buffer_duration": round(s.buffer_duration, 2),
                    "is_speaking": s.is_speaking,
                    "total_transcriptions": s.total_transcriptions,
                }
                for sid, s in self.active_sessions.items()
            }
        }


# Global singleton
audio_stream_service = AudioStreamService()