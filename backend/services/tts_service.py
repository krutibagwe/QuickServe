import logging
import random
import tempfile
import os
import asyncio
from concurrent.futures import ThreadPoolExecutor
from typing import Dict, List, Tuple, Optional
import re

# Try imports with fallbacks
try:
    import pyttsx3
    PYTTSX3_AVAILABLE = False
    print("✅ pyttsx3 import successful")
except ImportError:
    PYTTSX3_AVAILABLE = False
    print("❌ pyttsx3 not available")

try:
    import edge_tts
    EDGE_TTS_AVAILABLE = True
    print("✅ Edge TTS import successful")
except ImportError as e:
    EDGE_TTS_AVAILABLE = False
    print(f"❌ Edge TTS import failed: {e}")

# Add debug info at module level
print(f"=== TTS Module Loading ===")
print(f"Edge TTS Available: {EDGE_TTS_AVAILABLE}")
print(f"pyttsx3 Available: {PYTTSX3_AVAILABLE}")

logger = logging.getLogger(__name__)

# Replace the entire SimpleConversationAI class with this fixed version
class SimpleConversationAI:
    """Simple, direct conversation AI for drive-thru"""
    
    def __init__(self, menu_data: Dict):
        self.menu_data = menu_data
        self.sessions = {}
        logger.info("✅ SimpleConversationAI initialized")
    
    async def process_user_input(self, session_id: str, user_input: str, detected_items: List[Dict] = None) -> tuple:
        """Process user input with direct responses"""
        try:
            logger.info(f"🤖 SimpleConversationAI processing: session={session_id}, input='{user_input}', items={len(detected_items) if detected_items else 0}")
            
            # Get or create session
            if session_id not in self.sessions:
                self.sessions[session_id] = {
                    "order_items": [],
                    "conversation_count": 0,
                    "state": "ordering"
                }
            
            session = self.sessions[session_id]
            session["conversation_count"] += 1
            
            # If items were detected, add them to order
            if detected_items:
                session["order_items"].extend(detected_items)
                session["state"] = "ordering"
                
                item_names = [item["name"] for item in detected_items]
                logger.info(f"✅ Added items to order: {item_names}")
                
                # Simple acknowledgment based on what was ordered
                if len(session["order_items"]) == 1:
                    response = f"Got {', '.join(item_names)}. Anything else?"
                else:
                    total = sum(item["price"] for item in session["order_items"])
                    response = f"Added {', '.join(item_names)}. Your total is ${total:.2f}. Is that correct?"
                    session["state"] = "confirming"
            
            # Handle confirmations
            elif any(word in user_input.lower() for word in ["yes", "correct", "right", "that's right"]):
                if session["order_items"]:
                    total = sum(item["price"] for item in session["order_items"])
                    response = f"Perfect! Your order total is ${total:.2f}. Please drive to the next window."
                    session["state"] = "completed"
                else:
                    response = "What would you like to order?"
                    session["state"] = "ordering"
            
            # Handle negations
            elif any(word in user_input.lower() for word in ["no", "nothing", "that's all"]):
                if session["order_items"]:
                    total = sum(item["price"] for item in session["order_items"])
                    response = f"Your total is ${total:.2f}. Is that correct?"
                    session["state"] = "confirming"
                else:
                    response = "What would you like to order today?"
                    session["state"] = "ordering"
            
            # First interaction or no items detected
            else:
                if session["conversation_count"] == 1:
                    response = "What can I get for you?"
                else:
                    response = "I didn't catch any menu items. What would you like to order?"
                session["state"] = "ordering"
            
            # Calculate total
            total_price = sum(item["price"] for item in session["order_items"])
            
            context = {
                "state": session["state"],
                "order_items": session["order_items"],
                "total_price": total_price,
                "conversation_count": session["conversation_count"]
            }
            
            logger.info(f"🎯 SimpleConversationAI response: '{response}'")
            logger.info(f"📊 Session state: {context}")
            
            return response, context
            
        except Exception as e:
            logger.error(f"❌ SimpleConversationAI error: {e}")
            import traceback
            logger.error(f"Traceback: {traceback.format_exc()}")
            return "What would you like to order?", {"state": "error", "order_items": [], "total_price": 0}

# Force initialization with simple service
def initialize_conversation_ai():
    """Initialize conversation AI with guaranteed simple service"""
    global conversation_ai
    try:
        logger.info("🔧 Forcing SimpleConversationAI initialization...")
        conversation_ai = SimpleConversationAI(MENU_DATA)
        logger.info("✅ SimpleConversationAI initialized successfully")
        return True
    except Exception as e:
        logger.error(f"❌ Failed to initialize SimpleConversationAI: {e}")
        return False
class SimpleTTSService:
    """Simple TTS service that works with Python 3.13"""
    
    def __init__(self):
        self.tts_engine = None
        self.tts_type = None
        self.initialized = False
        self.available_voices = []

        
    async def initialize(self):
        """Initialize TTS engine"""
        try:
            logger.info(f"🔧 Initializing TTS service...")
            logger.info(f"Edge TTS available: {EDGE_TTS_AVAILABLE}")
            logger.info(f"pyttsx3 available: {PYTTSX3_AVAILABLE}")
        
        except Exception as e:
            logger.error(f"TTS initialization failed: {e}")
            import traceback
            logger.error(f"TTS initialization traceback: {traceback.format_exc()}")
            return False
        
        # Try Edge TTS first
        if EDGE_TTS_AVAILABLE:
            try:
                logger.info("Testing Edge TTS functionality...")
                voices = await edge_tts.list_voices()
                logger.info(f"Edge TTS found {len(voices)} voices")
                
                # Select a valid voice
                voice = "en-US-AriaNeural" if "en-US-AriaNeural" in [v["Name"] for v in voices] else voices[0]["Name"]
                logger.info(f"Using voice: {voice}")
                
                # Test generating a small audio file
                test_file = tempfile.NamedTemporaryFile(delete=False, suffix=".mp3")
                test_file.close()
                
                communicate = edge_tts.Communicate("Test", voice)
                await communicate.save(test_file.name)
                
                if os.path.exists(test_file.name) and os.path.getsize(test_file.name) > 0:
                    logger.info("✅ Edge TTS test successful")
                    os.unlink(test_file.name)  # Clean up test file
                    
                    self.tts_type = "edge"
                    self.initialized = True
                    logger.info("✅ Using Edge TTS (Microsoft)")
                    return True
                else:
                    logger.error("Edge TTS test failed - no audio generated")
                    if os.path.exists(test_file.name):
                        os.unlink(test_file.name)
                    
            except edge_tts.exceptions.NoAudioReceived:
                logger.error("Edge TTS failed: No audio received. Check voice and text parameters.")
            except Exception as e:
                logger.error(f"Edge TTS test failed: {e}")
                import traceback
                logger.error(f"Edge TTS traceback: {traceback.format_exc()}")
        
        # Fallback to pyttsx3
        if PYTTSX3_AVAILABLE:
            try:
                logger.info("Trying pyttsx3...")
                self.tts_engine = pyttsx3.init()
                self.tts_type = "pyttsx3"
                self._configure_pyttsx3()
                self.initialized = True
                logger.info("✅ Using pyttsx3 TTS")
                return True
            except Exception as e:
                logger.warning(f"pyttsx3 failed: {e}")
        
        # Demo mode fallback
        self.tts_type = "demo"
        self.initialized = True
        logger.warning("⚠️ Using demo TTS mode (no actual speech)")
        return True
        
    def _configure_pyttsx3(self):
        """Configure pyttsx3 engine"""
        if self.tts_engine and self.tts_type == "pyttsx3":
            try:
                # Set voice properties
                voices = self.tts_engine.getProperty('voices')
                if voices and len(voices) > 1:
                    # Try to use female voice if available
                    female_voice = None
                    for voice in voices:
                        if 'female' in voice.name.lower() or 'zira' in voice.name.lower() or 'aria' in voice.name.lower():
                            female_voice = voice
                            break
                    
                    if female_voice:
                        self.tts_engine.setProperty('voice', female_voice.id)
                    elif len(voices) > 1:
                        self.tts_engine.setProperty('voice', voices[1].id)
                
                # Set speech rate and volume
                self.tts_engine.setProperty('rate', 180)  # Words per minute
                self.tts_engine.setProperty('volume', 0.9)  # Volume level (0.0 to 1.0)
                
                logger.info("pyttsx3 configured successfully")
                
            except Exception as e:
                logger.warning(f"pyttsx3 configuration failed: {e}")

    def _normalize_language(self, language: Optional[str]) -> str:
        value = (language or "english").strip().lower()
        if value in {"hi", "hindi", "hi-in", "hi_in"}:
            return "hindi"
        if value in {"mr", "marathi", "mr-in", "mr_in"}:
            return "marathi"
        return "english"

    def _edge_voice_candidates(self, language: Optional[str], preferred_voice: Optional[str] = None) -> List[str]:
        normalized = self._normalize_language(language)
        voices: List[str] = []

        if preferred_voice:
            voices.append(preferred_voice)

        if normalized == "hindi":
            voices.extend([
                "hi-IN-SwaraNeural",
                "hi-IN-MadhurNeural",
                "en-IN-NeerjaNeural",
            ])
        elif normalized == "marathi":
            voices.extend([
                "mr-IN-AarohiNeural",
                "mr-IN-ManoharNeural",
                "hi-IN-SwaraNeural",
                "en-IN-NeerjaNeural",
            ])
        else:
            voices.extend([
                "en-US-AriaNeural",
                "en-US-JennyNeural",
                "en-GB-SoniaNeural",
                "en-IN-NeerjaNeural",
            ])

        deduped: List[str] = []
        seen = set()
        for voice in voices:
            if voice and voice not in seen:
                deduped.append(voice)
                seen.add(voice)
        return deduped
    
    def _prepare_tts_text(self, text: str) -> str:
        if not text:
            return text

        # Convert quantity forms like "1x Item", "2 x Item", "3× Item" to
        # natural speech-friendly format: "1 Item", "2 Item", "3 Item".
        normalized = re.sub(
            r"(?<!\w)(\d+)\s*[xX×](?=\s+[\w\u0900-\u097F])",
            r"\1",
            text,
        )

        # Normalize spacing after replacements.
        normalized = re.sub(r"[ \t]{2,}", " ", normalized)
        normalized = re.sub(r"\n\s+", "\n", normalized)
        return normalized.strip()

    async def speak_text(
        self,
        text: str,
        language: Optional[str] = "english",
        voice: Optional[str] = None,
    ) -> Optional[str]:
        """Convert text to speech and return audio file path"""
        try:
            if not self.initialized:
                logger.info("TTS not initialized, initializing now...")
                await self.initialize()
            
            if not text.strip():
                logger.warning("Empty text provided to TTS")
                return None

            tts_text = self._prepare_tts_text(text)
            
            logger.info(f"🗣️ Speaking: {tts_text}")
            logger.info(f"TTS Type: {self.tts_type}")
            
            if self.tts_type == "edge":
                result = await self._edge_tts_speak(tts_text, language=language, voice=voice)
                logger.info(f"Edge TTS result: {result}")
                return result
            elif self.tts_type == "pyttsx3":
                result = await self._pyttsx3_speak(tts_text)
                logger.info(f"pyttsx3 TTS result: {result}")
                return result
            else:
                # Demo mode - return None but log the text
                logger.info(f"Demo TTS mode: {tts_text}")
                return None
            
        except Exception as e:
            logger.error(f"TTS error: {e}")
            import traceback
            logger.error(f"TTS traceback: {traceback.format_exc()}")
            return None
    
    async def stream_speak_text(
        self,
        text: str,
        language: Optional[str] = "english",
        voice: Optional[str] = None,
    ):
        """Stream TTS audio chunks using Edge TTS streaming API.

        Yields raw MP3 byte chunks as they arrive from the Edge TTS service.
        Falls back to generating the full file and yielding it as one chunk
        if Edge TTS streaming is not available.
        """
        if not self.initialized:
            await self.initialize()

        if not text or not text.strip():
            return

        tts_text = self._prepare_tts_text(text)
        logger.info(f"🔊 Streaming TTS: '{tts_text[:60]}...'")

        if self.tts_type != "edge" or not EDGE_TTS_AVAILABLE:
            # Fallback: generate full audio file and yield as single chunk
            audio_path = await self.speak_text(text, language, voice)
            if audio_path and os.path.exists(audio_path):
                with open(audio_path, "rb") as f:
                    yield f.read()
                try:
                    os.remove(audio_path)
                except OSError:
                    pass
            return

        voices_to_try = self._edge_voice_candidates(language, preferred_voice=voice)

        for candidate_voice in voices_to_try:
            try:
                communicate = edge_tts.Communicate(
                    tts_text,
                    candidate_voice,
                    rate="+10%",
                    volume="+0%",
                )
                chunk_count = 0
                async for chunk in communicate.stream():
                    if chunk["type"] == "audio" and chunk["data"]:
                        yield chunk["data"]
                        chunk_count += 1

                if chunk_count > 0:
                    logger.info(
                        "✅ Edge TTS streaming complete: %d chunks, voice=%s",
                        chunk_count,
                        candidate_voice,
                    )
                    return  # Success

            except Exception as e:
                logger.warning(
                    f"Edge TTS streaming failed for voice {candidate_voice}: {e}"
                )
                continue

        # All voices failed — fall back to full-file generation
        logger.warning("All Edge TTS voices failed for streaming, using fallback")
        audio_path = await self.speak_text(text, language, voice)
        if audio_path and os.path.exists(audio_path):
            with open(audio_path, "rb") as f:
                yield f.read()
            try:
                os.remove(audio_path)
            except OSError:
                pass

    async def _edge_tts_speak(
        self,
        text: str,
        language: Optional[str] = "english",
        voice: Optional[str] = None,
    ) -> Optional[str]:
        """Use Edge TTS (Microsoft)"""
        try:
            logger.info(f"Starting Edge TTS generation for: '{text[:50]}...'")
            
            # Create temporary file with timestamp
            import time
            timestamp = int(time.time())
            temp_file = tempfile.NamedTemporaryFile(
                delete=False, 
                suffix=".mp3",
                prefix=f"quickserve_tts_{timestamp}_"
            )
            temp_file_path = temp_file.name
            temp_file.close()  # Close file handle before Edge TTS writes to it
            
            logger.info(f"Temp file path: {temp_file_path}")
            
            voices_to_try = self._edge_voice_candidates(language, preferred_voice=voice)
            logger.info(f"Voice candidates: {voices_to_try}")

            generation_error = None
            for candidate_voice in voices_to_try:
                logger.info(f"Trying Edge voice: {candidate_voice}")
                try:
                    communicate = edge_tts.Communicate(
                        text,
                        candidate_voice,
                        rate="+10%",
                        volume="+0%",
                    )
                    await asyncio.wait_for(communicate.save(temp_file_path), timeout=30.0)
                    logger.info("Edge TTS generation completed")
                    generation_error = None
                    break
                except asyncio.TimeoutError as comm_error:
                    generation_error = comm_error
                    logger.error(f"Edge TTS generation timed out for voice {candidate_voice}")
                except Exception as comm_error:
                    generation_error = comm_error
                    logger.error(f"Edge TTS communication error for voice {candidate_voice}: {comm_error}")

            if generation_error:
                if os.path.exists(temp_file_path):
                    os.unlink(temp_file_path)
                return None
            
            # Verify file was created and has content
            if os.path.exists(temp_file_path):
                file_size = os.path.getsize(temp_file_path)
                logger.info(f"Audio file created: {temp_file_path} ({file_size} bytes)")
                
                if file_size > 1000:  # Minimum reasonable size for MP3 audio
                    logger.info(f"✅ Edge TTS audio generated successfully")
                    return temp_file_path
                else:
                    logger.error(f"Audio file too small ({file_size} bytes), likely corrupted")
                    os.unlink(temp_file_path)
                    return None
        except Exception as e:
            logger.error(f"Edge TTS error: {e}")
            import traceback
            logger.error(f"Edge TTS traceback: {traceback.format_exc()}")
            
            # Cleanup on error
            if 'temp_file_path' in locals() and os.path.exists(temp_file_path):
                try:
                    os.unlink(temp_file_path)
                    logger.info("Cleaned up failed temp file")
                except Exception as cleanup_error:
                    logger.error(f"Cleanup error: {cleanup_error}")
            
            return None
    
    async def _pyttsx3_speak(self, text: str) -> Optional[str]:
        """Use pyttsx3 TTS"""
        try:
            temp_file = tempfile.NamedTemporaryFile(delete=False, suffix=".wav")
            temp_file.close()
            
            # Run in thread pool to avoid blocking
            loop = asyncio.get_event_loop()
            with ThreadPoolExecutor() as executor:
                await loop.run_in_executor(
                    executor,
                    self._pyttsx3_save_to_file,
                    text,
                    temp_file.name
                )
            
            # Verify file was created and has content
            if os.path.exists(temp_file.name):
                file_size = os.path.getsize(temp_file.name)
                if file_size > 0:
                    logger.info(f"✅ pyttsx3 audio saved to: {temp_file.name} ({file_size} bytes)")
                    return temp_file.name
                else:
                    logger.error("pyttsx3 created empty file")
                    os.unlink(temp_file.name)
                    return None
            else:
                logger.error("pyttsx3 did not create audio file")
                return None
            
        except Exception as e:
            logger.error(f"pyttsx3 error: {e}")
            import traceback
            logger.error(f"pyttsx3 traceback: {traceback.format_exc()}")
            return None
    
    def _pyttsx3_save_to_file(self, text: str, filename: str):
        """Save pyttsx3 speech to file (runs in thread)"""
        try:
            self.tts_engine.save_to_file(text, filename)
            self.tts_engine.runAndWait()
            logger.info(f"pyttsx3 saved speech to: {filename}")
        except Exception as e:
            logger.error(f"pyttsx3 save error: {e}")
    
    def get_available_voices(self):
        """Get list of available voices (for debugging)"""
        try:
            if self.tts_type == "pyttsx3" and self.tts_engine:
                voices = self.tts_engine.getProperty('voices')
                return [{"id": voice.id, "name": voice.name} for voice in voices] if voices else []
            elif self.tts_type == "edge":
                return [
                    {"id": "en-US-AriaNeural", "name": "Aria (US English)"},
                    {"id": "en-US-JennyNeural", "name": "Jenny (US English)"},
                    {"id": "en-IN-NeerjaNeural", "name": "Neerja (Indian English)"}
                ]
            else:
                return []
        except Exception as e:
            logger.error(f"Error getting voices: {e}")
            return []
    
    async def test_tts(self):
        """Test TTS functionality"""
        try:
            test_text = "Hello! This is a test of the QuickServe voice assistant."
            
            logger.info(f"🧪 Testing TTS service (type: {self.tts_type}, initialized: {self.initialized})")
            
            if not self.initialized:
                logger.info("TTS not initialized, initializing now...")
                await self.initialize()
            
            if self.tts_type == "demo":
                logger.info("✅ TTS test passed (demo mode)")
                return True, None
            
            audio_file = await self.speak_text(test_text)
            
            if audio_file and os.path.exists(audio_file):
                file_size = os.path.getsize(audio_file)
                if file_size > 0:
                    logger.info(f"✅ TTS test successful! Audio file: {audio_file} ({file_size} bytes)")
                    return True, audio_file
                else:
                    logger.error("❌ TTS test failed - empty audio file")
                    return False, None
            else:
                logger.error("❌ TTS test failed - no audio file generated")
                return False, None
            
        except Exception as e:
            logger.error(f"❌ TTS test failed with exception: {e}")
            import traceback
            logger.error(f"TTS test traceback: {traceback.format_exc()}")
            return False, None

# Module-level Edge TTS verification function (OUTSIDE the class)
async def verify_edge_tts():
    """Verify Edge TTS functionality at module level"""
    if not EDGE_TTS_AVAILABLE:
        return False

    try:
        # Test basic Edge TTS functionality
        voices = await edge_tts.list_voices()
        if len(voices) > 0:
            logger.info(f"Edge TTS verification successful - {len(voices)} voices available")
            return True
        else:
            logger.error("Edge TTS verification failed - no voices available")
            return False
    except Exception as e:
        logger.error(f"Edge TTS verification failed: {e}")
        return False

# Test Edge TTS at module load time
if EDGE_TTS_AVAILABLE:
    try:
        # Only run this test if we're not already in an event loop
        try:
            asyncio.get_running_loop()
            logger.info("Event loop already running, will test Edge TTS later")
        except RuntimeError:
            # No event loop running, safe to test
            test_result = asyncio.run(verify_edge_tts())
            if not test_result:
                EDGE_TTS_AVAILABLE = False
                logger.warning("Edge TTS failed verification, marking as unavailable")
    except Exception as e:
        logger.error(f"Edge TTS module test error: {e}")
        EDGE_TTS_AVAILABLE = False

# Global conversation AI
conversation_ai = None

def initialize_conversation_ai(menu_data: Dict):
    """Initialize conversation AI"""
    global conversation_ai
    conversation_ai = SimpleConversationAI(menu_data)
    return conversation_ai

# Global TTS service instance
tts_service = SimpleTTSService()

# Convenience function for quick access
async def speak(text: str) -> Optional[str]:
    """Quick function to speak text"""
    global tts_service
    return await tts_service.speak_text(text)

# Test function
async def test_tts_service():
    """Test the TTS service"""
    global tts_service
    success, audio_file = await tts_service.test_tts()
    if success:
        print("✅ TTS Service is working!")
        if audio_file:
            print(f"Audio file generated: {audio_file}")
    else:
        print("❌ TTS Service failed!")
    return success

if __name__ == "__main__":
    # Test the TTS service when run directly
    import asyncio
    
    async def main():
        print("Testing TTS Service...")
        await test_tts_service()
        
        # Test different voices
        print("\nAvailable voices:")
        voices = tts_service.get_available_voices()
        for voice in voices:
            print(f"  - {voice['name']} ({voice['id']})")
    
    asyncio.run(main())