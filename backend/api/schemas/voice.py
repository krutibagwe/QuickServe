from pydantic import BaseModel
from typing import Optional, List, Dict, Any

class VoiceProcessingRequest(BaseModel):
    audio_format: str = "wav"
    language: str = "en"

class EntityInfo(BaseModel):
    food_items: List[str] = []
    quantities: List[str] = []
    modifiers: List[str] = []
    special_instructions: List[str] = []

class OrderInfo(BaseModel):
    intent: str
    entities: EntityInfo
    raw_text: str
    confidence: float = 0.0

class VoiceProcessingResponse(BaseModel):
    success: bool
    transcription: Optional[str] = None
    order_info: Optional[OrderInfo] = None
    processing_time: Optional[float] = None
    error: Optional[str] = None

class TextProcessingRequest(BaseModel):
    text: str
    language: str = "en"

class TextProcessingResponse(BaseModel):
    success: bool
    order_info: Optional[OrderInfo] = None
    processing_time: Optional[float] = None
    error: Optional[str] = None
