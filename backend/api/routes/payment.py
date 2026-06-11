from typing import Optional

from fastapi import APIRouter, HTTPException, Query

from services.mongodb_session_manager import mongodb_session_manager
from services.payment_service import payment_service

router = APIRouter()


@router.get("/payment/session/{session_id}")
async def get_payment_session(session_id: str):
    session = await mongodb_session_manager.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    return {
        "success": True,
        "session_id": session_id,
        "payment": (session.get("payment") or {}),
        "current_order": session.get("current_order", {}),
    }


@router.post("/payment/create/{session_id}")
async def create_payment_session(
    session_id: str,
    provider: Optional[str] = Query(default=None),
):
    session = await mongodb_session_manager.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    current_order = session.get("current_order", {})
    if not current_order.get("items"):
        raise HTTPException(status_code=400, detail="Session has no active order")

    try:
        payment = await payment_service.create_or_get_payment_session(
            session_id=session_id,
            current_order=current_order,
            provider=provider,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return {
        "success": True,
        "session_id": session_id,
        "payment": payment,
    }


@router.post("/payment/mock-confirm/{session_id}")
async def mock_confirm_payment(session_id: str):
    try:
        result = await payment_service.confirm_mock_payment(session_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return {
        "success": True,
        **result,
    }
