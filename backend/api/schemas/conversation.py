from pydantic import BaseModel
from typing import List, Dict, Optional
from datetime import datetime

class ConversationMessage(BaseModel):
    role: str  # "user" or "assistant"
    content: str
    timestamp: datetime
    language: str = "english"

class ConversationRequest(BaseModel):
    session_id: str
    user_message: Optional[str] = None
    audio_data: Optional[str] = None  # Base64 encoded
    language: str = "english"

class ConversationResponse(BaseModel):
    success: bool
    session_id: str
    user_transcription: Optional[str] = None
    ai_response_text: str
    ai_response_audio: str  # Base64 encoded audio
    current_order: Dict
    order_stage: str
    suggested_actions: List[str] = []
    confidence: float = 0.0
    processing_time: Optional[float] = None
    error: Optional[str] = None

class OrderState(BaseModel):
    items: List[Dict] = []
    subtotal: float = 0.0
    tax: float = 0.0
    total: float = 0.0
    stage: str = "greeting"  # greeting, ordering, upselling, confirming, complete
    customer_info: Dict = {}