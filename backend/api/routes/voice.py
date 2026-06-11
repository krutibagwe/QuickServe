import os
import tempfile

from fastapi import APIRouter, File, Form, HTTPException, UploadFile

from services.asr_service import asr_service
from services.conversation_service import process_turn

router = APIRouter()


@router.post("/process-voice-order")
async def process_voice_order(
    audio: UploadFile = File(...),
    session_id: str = Form(default=None),
):
    temp_audio_path = None
    try:
        if not audio.content_type or "audio" not in audio.content_type:
            raise HTTPException(status_code=400, detail="File must be audio format")

        with tempfile.NamedTemporaryFile(delete=False, suffix=".webm") as tmp_file:
            content = await audio.read()
            tmp_file.write(content)
            temp_audio_path = tmp_file.name

        asr_result = await asr_service.transcribe_audio(temp_audio_path)
        transcription = (asr_result.get("transcription") or "").strip()
        language = asr_result.get("language") or "english"

        turn = await process_turn(
            user_message=transcription,
            session_id=session_id,
            language=language,
            channel="voice",
        )

        return {
            "success": True,
            "session_id": turn["session_id"],
            "transcription": transcription,
            "confidence": asr_result.get("confidence", 0.0),
            "nlu": turn["nlu"],
            "detected_items": turn["detected_items"],
            "order_items": turn["current_order"].get("items", []),
            "order_total": turn["current_order"].get("total", 0),
            "ai_response": turn["ai_response"],
            "order_finalized": turn["order_finalized"],
            "payment_required": turn.get("payment_required", False),
            "payment": turn.get("payment"),
            "upsell_suggestions": turn["upsell_suggestions"],
        }

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Voice processing failed: {str(e)}")
    finally:
        if temp_audio_path and os.path.exists(temp_audio_path):
            try:
                os.unlink(temp_audio_path)
            except Exception:
                pass


@router.post("/process-text-order")
async def process_text_order(text: str = Form(...), session_id: str = Form(default=None)):
    try:
        turn = await process_turn(
            user_message=text,
            session_id=session_id,
            language="english",
            channel="text",
        )

        return {
            "success": True,
            "session_id": turn["session_id"],
            "text": text,
            "nlu": turn["nlu"],
            "detected_items": turn["detected_items"],
            "order_items": turn["current_order"].get("items", []),
            "order_total": turn["current_order"].get("total", 0),
            "ai_response": turn["ai_response"],
            "order_finalized": turn["order_finalized"],
            "payment_required": turn.get("payment_required", False),
            "payment": turn.get("payment"),
            "upsell_suggestions": turn["upsell_suggestions"],
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Text processing failed: {str(e)}")
