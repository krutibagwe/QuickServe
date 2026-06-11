# services/conversation_service.py  — LLM-first orchestrator
#
# This is the SHARED orchestrator called by:
#   - /api/process-voice-order  (REST)
#   - /api/chat                 (REST)
#   - streaming.py              (WebSocket)
#
# Flow:
#   1. Get / create MongoDB session
#   2. Build conversation history
#   3. Fetch menu from cache
#   4. Call LLM via generate_order_turn()
#   5. Persist user + assistant messages (batched — single DB write)
#   6. Build current_order directly from LLM result (no re-fetch)
#   7. Sync cart to MongoDB in background (non-blocking)
#   8. Handle order confirmation → payment
#   9. Return unified turn dict

import asyncio
import json
import logging
from datetime import datetime
from typing import Any, Callable, Dict, Optional

from services.menu_service import menu_service
from services.mongodb_session_manager import mongodb_session_manager
from services.openRouterConversationService import openrouter_conversation_service
from services.payment_service import payment_service

logger = logging.getLogger(__name__)


async def process_turn(
    user_message: str,
    session_id: Optional[str] = None,
    language: str = "english",
    channel: str = "api",
    on_response_ready: Optional[Callable] = None,
) -> Dict[str, Any]:
    """
    LLM-first turn processor. No NLU involved.

    Returns a unified turn dict compatible with both /api/process-voice-order
    and /api/chat callers, as well as the WebSocket streaming path.

    If *on_response_ready* is provided, it is forwarded to the LLM service
    so TTS can begin streaming before the full JSON response is parsed.
    """

    # ── 1. Get / create session ──────────────────────────────────────────
    menu_version = menu_service.get_cache_version()
    session = await mongodb_session_manager.get_or_create_session(session_id, menu_version)
    sid = session["session_id"]

    # ── 2. Build conversation history for LLM ────────────────────────────
    history = await mongodb_session_manager.get_conversation_context(sid, max_messages=12)

    # ── 3. Fetch menu (from cache — no DB hit) ───────────────────────────
    menu_items = await menu_service.get_menu_items_flat()

    # ── 4. Call LLM ──────────────────────────────────────────────────────
    text = (user_message or "").strip()

    try:
        llm_result = await openrouter_conversation_service.generate_order_turn(
            user_message=text,
            conversation_history=history,
            menu_items=menu_items,
            on_response_ready=on_response_ready,
        )
    except Exception as e:
        logger.error("LLM call failed: %s", e)
        llm_result = {
            "response": "Sorry, I'm having a moment. Could you repeat that?",
            "cart": session.get("current_order", {}).get("items", []),
            "order_total": session.get("current_order", {}).get("total", 0.0),
            "confirm_order": False,
            "language_detected": "en",
        }

    # ── 5. Persist conversation history (batched — single DB write) ──────
    await mongodb_session_manager.add_messages_batch(sid, [
        {"role": "user", "content": text},
        {"role": "assistant", "content": llm_result["response"]},
    ])

    # ── 6. Build current_order directly from LLM result ──────────────────
    #    This avoids a re-fetch from MongoDB.  The DB is synced in the
    #    background (step 7) so future reads via cache are consistent.
    if not llm_result.get("_parse_failed"):
        cart = llm_result.get("cart", [])
        now = datetime.now()
        order_items = []
        for item in cart:
            order_items.append({
                "name": str(item.get("item_name", "")).strip(),
                "price": float(item.get("unit_price", 0)),
                "quantity": max(1, int(item.get("quantity", 1))),
                "modifiers": item.get("modifiers") or [],
                "subtotal": float(item.get("subtotal", 0)),
                "added_at": now,
            })
        current_order = {
            "items": order_items,
            "total": round(llm_result.get("order_total", 0.0), 2),
            "order_version": session.get("current_order", {}).get("order_version", 0) + 1,
            "last_modified": now,
        }

        # ── 7. Sync cart to MongoDB in background (non-blocking) ─────────
        asyncio.create_task(
            mongodb_session_manager.set_order_from_llm(
                session_id=sid,
                cart=cart,
                order_total=llm_result.get("order_total", 0.0),
            )
        )
    else:
        current_order = session.get("current_order", {"items": [], "total": 0.0})

    # ── 8. Handle order confirmation ─────────────────────────────────────
    order_finalized = bool(llm_result.get("confirm_order"))
    ai_response = llm_result["response"]
    ai_action = "general"
    payment_required = False
    payment: Optional[Dict[str, Any]] = None

    if order_finalized and current_order.get("items"):
        try:
            payment = await payment_service.create_or_get_payment_session(
                session_id=sid,
                current_order=current_order,
            )
            payment_required = str(payment.get("status") or "").lower() in {"created", "pending"}

            if payment_required:
                ai_action = "payment_required"
                ai_response = (
                    f"Your total is Rs {float(payment.get('amount', 0.0)):.2f}. "
                    "A payment window is now open. Please complete payment to place your order. "
                    "Thank you for choosing QuickServe. Visit again!"
                )
                await mongodb_session_manager.complete_order(sid)
                logger.info("Order finalized: payment session created for session %s", sid)
        except Exception as pay_err:
            logger.error("Payment session creation failed: %s", pay_err)

    # ── 9. Return unified turn dict ──────────────────────────────────────
    return {
        "session_id": sid,
        "ai_response": ai_response,
        "current_order": current_order,
        "order_finalized": order_finalized,
        "language_detected": llm_result.get("language_detected", "en"),
        "ai_action": ai_action,
        "payment_required": payment_required,
        "payment": payment,
        # Legacy fields — kept for API backward compatibility
        "detected_items": [],
        "order_action": "llm_managed",
        "nlu": {},
        "upsell_suggestions": [],
    }
