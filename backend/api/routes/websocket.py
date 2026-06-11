import json
import logging
from typing import Dict

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from services.conversation_service import process_turn

logger = logging.getLogger(__name__)
router = APIRouter()


class ConnectionManager:
    def __init__(self):
        self.active_connections: Dict[str, WebSocket] = {}
        self.runtime_state: Dict[str, Dict] = {}

    async def connect(self, websocket: WebSocket, session_id: str):
        await websocket.accept()
        self.active_connections[session_id] = websocket
        self.runtime_state[session_id] = {
            "audio_buffer": bytearray(),
            "is_recording": False,
            "last_activity": 0,
        }

    def disconnect(self, session_id: str):
        self.active_connections.pop(session_id, None)
        self.runtime_state.pop(session_id, None)

    async def send_personal_message(self, payload: dict, session_id: str):
        ws = self.active_connections.get(session_id)
        if not ws:
            return
        await ws.send_text(json.dumps(payload))


manager = ConnectionManager()


@router.websocket("/voice-stream/{session_id}")
async def websocket_voice_stream(websocket: WebSocket, session_id: str):
    await manager.connect(websocket, session_id)

    try:
        await manager.send_personal_message(
            {
                "type": "connection_established",
                "session_id": session_id,
                "message": "Voice stream connected",
            },
            session_id,
        )

        while True:
            message = await websocket.receive_text()
            payload = json.loads(message)
            msg_type = payload.get("type")

            if msg_type == "text_turn":
                text = (payload.get("text") or "").strip()
                language = payload.get("language", "english")

                turn = await process_turn(
                    user_message=text,
                    session_id=session_id,
                    language=language,
                    channel="ws",
                )

                await manager.send_personal_message(
                    {
                        "type": "turn_result",
                        "session_id": turn["session_id"],
                        "nlu": turn["nlu"],
                        "order": turn["current_order"],
                        "detected_items": turn["detected_items"],
                        "ai_response": turn["ai_response"],
                        "order_finalized": turn["order_finalized"],
                        "upsell_suggestions": turn["upsell_suggestions"],
                    },
                    session_id,
                )

            elif msg_type == "ping":
                await manager.send_personal_message({"type": "pong"}, session_id)

            else:
                await manager.send_personal_message(
                    {
                        "type": "error",
                        "message": f"Unsupported message type: {msg_type}",
                    },
                    session_id,
                )

    except WebSocketDisconnect:
        logger.info("WebSocket disconnected: %s", session_id)
    except Exception as exc:
        logger.exception("WebSocket error for %s: %s", session_id, exc)
    finally:
        manager.disconnect(session_id)
