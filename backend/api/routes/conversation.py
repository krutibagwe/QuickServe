from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from api.schemas.conversation import ConversationRequest, ConversationResponse
from services.ml_service import ml_service
from services.indic_tts_service import indic_tts_service
from services.mistral_conversation_service import mistral_conversation_service
from services.session_service import session_service
import json
import time
import logging
import base64
import io

router = APIRouter()
logger = logging.getLogger(__name__)

@router.websocket("/ws/conversation/{session_id}")
async def conversation_websocket(websocket: WebSocket, session_id: str):
    await websocket.accept()
    
    # Send initial greeting
    await send_ai_response(
        websocket, 
        session_id, 
        "Hello! Welcome to our restaurant. How can I help you today?",
        language="english"
    )
    
    try:
        while True:
            # Receive data from frontend
            data = await websocket.receive_json()
            
            start_time = time.time()
            
            try:
                # Process based on data type
                if data.get("type") == "audio":
                    user_message = await process_audio_message(data.get("audio_data", ""))
                elif data.get("type") == "text":
                    user_message = data.get("message", "")
                else:
                    await websocket.send_json({
                        "type": "error",
                        "message": "Invalid message type"
                    })
                    continue
                
                if not user_message.strip():
                    await websocket.send_json({
                        "type": "error", 
                        "message": "No message received"
                    })
                    continue
                
                # Get conversation state
                conversation_state = await session_service.get_conversation(session_id)
                
                # Load menu items (you can optimize this with caching)
                menu_items = await get_menu_items()
                
                # Generate AI response using Mistral
                response_data = await mistral_conversation_service.generate_response(
                    user_message=user_message,
                    conversation_history=conversation_state.get("messages", []),
                    current_order=conversation_state.get("current_order", {}),
                    menu_items=menu_items,
                    language=data.get("language", "english")
                )
                
                # Generate audio response using IndicTTS
                ai_audio_base64 = await indic_tts_service.text_to_speech_base64(
                    response_data["response"],
                    language=data.get("language", "english")
                )
                
                # Update conversation state
                conversation_state["messages"] = conversation_state.get("messages", [])
                conversation_state["messages"].extend([
                    {
                        "role": "user", 
                        "content": user_message,
                        "timestamp": time.time()
                    },
                    {
                        "role": "assistant", 
                        "content": response_data["response"],
                        "timestamp": time.time()
                    }
                ])
                
                conversation_state["current_order"] = response_data["updated_order"]
                conversation_state["order_stage"] = response_data.get("action", "ordering")
                
                # Save updated state
                await session_service.save_conversation(session_id, conversation_state)
                
                # Send response to frontend
                processing_time = time.time() - start_time
                
                await websocket.send_json({
                    "type": "conversation_response",
                    "session_id": session_id,
                    "user_transcription": user_message,
                    "ai_response_text": response_data["response"],
                    "ai_response_audio": ai_audio_base64,
                    "current_order": response_data["updated_order"],
                    "order_stage": response_data.get("action", "ordering"),
                    "confidence": response_data.get("confidence", 0.0),
                    "processing_time": processing_time,
                    "success": True
                })
                
            except Exception as e:
                logger.error(f"Error processing message: {e}")
                await websocket.send_json({
                    "type": "error",
                    "message": "Sorry, I encountered an error. Please try again.",
                    "error": str(e)
                })
    
    except WebSocketDisconnect:
        logger.info(f"Client {session_id} disconnected")
        
    except Exception as e:
        logger.error(f"WebSocket error: {e}")

async def process_audio_message(audio_base64: str) -> str:
    """Process base64 audio data and return transcription"""
    try:
        # Decode base64 audio
        audio_bytes = base64.b64decode(audio_base64)
        
        # Save to temporary file
        import tempfile
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as temp_file:
            temp_file.write(audio_bytes)
            temp_file_path = temp_file.name
        
        # Transcribe using Whisper
        transcription, _ = await ml_service.transcribe_audio(temp_file_path)
        
        # Cleanup
        import os
        os.unlink(temp_file_path)
        
        return transcription
        
    except Exception as e:
        logger.error(f"Error processing audio: {e}")
        return ""

async def send_ai_response(websocket: WebSocket, session_id: str, message: str, language: str = "english"):
    """Send AI response with audio"""
    try:
        audio_base64 = await indic_tts_service.text_to_speech_base64(message, language)
        
        await websocket.send_json({
            "type": "ai_message",
            "session_id": session_id,
            "ai_response_text": message,
            "ai_response_audio": audio_base64,
            "success": True
        })
    except Exception as e:
        logger.error(f"Error sending AI response: {e}")

async def get_menu_items() -> List[Dict]:
    """Get menu items (implement caching here)"""
    # This is a placeholder - implement actual menu loading
    return [
        {"name": "Margherita Pizza", "price": 12.99, "description": "Classic pizza with mozzarella and tomatoes"},
        {"name": "Chicken Burger", "price": 8.99, "description": "Grilled chicken burger with lettuce"},
        {"name": "Caesar Salad", "price": 7.99, "description": "Fresh romaine lettuce with caesar dressing"},
        {"name": "Coca Cola", "price": 2.99, "description": "Refreshing soft drink"},
        {"name": "Coffee", "price": 3.49, "description": "Freshly brewed coffee"}
    ]