import os
import uuid
import logging
from datetime import datetime, timedelta
from typing import Any, Dict, Optional
from urllib.parse import quote

import httpx

from services.mongodb_session_manager import mongodb_session_manager

logger = logging.getLogger(__name__)


class PaymentService:
    """Payment orchestration service with safe mock fallback.

    This service can run in:
    - mock mode (default): creates a deterministic payment session + QR payload
    - live mode: tries provider APIs and falls back to mock on any failure
    """

    def __init__(self) -> None:
        self.mode = os.getenv("PAYMENT_GATEWAY_MODE", "mock").strip().lower()
        self.default_provider = os.getenv("PAYMENT_PROVIDER", "razorpay").strip().lower()
        self.currency = os.getenv("PAYMENT_CURRENCY", "INR").strip().upper()
        self.mock_use_upi = os.getenv("PAYMENT_MOCK_USE_UPI", "false").strip().lower() in {
            "1",
            "true",
            "yes",
            "on",
        }

        self.razorpay_key_id = os.getenv("RAZORPAY_KEY_ID", "")
        self.razorpay_key_secret = os.getenv("RAZORPAY_KEY_SECRET", "")

        self.stripe_secret_key = os.getenv("STRIPE_SECRET_KEY", "")

        # Optional merchant VPA used for UPI deep-link QR fallback.
        self.upi_vpa = os.getenv("UPI_VPA", "quickserve@upi").strip()

    async def create_or_get_payment_session(
        self,
        session_id: str,
        current_order: Dict[str, Any],
        provider: Optional[str] = None,
    ) -> Dict[str, Any]:
        session = await mongodb_session_manager.get_session(session_id)
        if not session:
            raise ValueError("Session not found")

        payment_state = (session.get("payment") or {}).copy()
        order_version = int((current_order or {}).get("order_version", 0) or 0)

        existing_status = str(payment_state.get("status") or "none").lower()
        existing_order_version = int(payment_state.get("order_version", -1) or -1)
        existing_qr_payload = str(payment_state.get("qr_payload") or "")
        should_regenerate_unsafe_mock = (
            self.mode == "mock"
            and not self.mock_use_upi
            and existing_qr_payload.startswith("upi://")
        )

        if (
            existing_status in {"created", "pending"}
            and existing_order_version == order_version
            and not should_regenerate_unsafe_mock
        ):
            return payment_state

        amount = float((current_order or {}).get("total", 0.0) or 0.0)
        if amount <= 0:
            raise ValueError("Order total must be greater than zero for payment")

        chosen_provider = (provider or self.default_provider or "razorpay").strip().lower()

        payment_payload = await self._create_payment_payload(
            session_id=session_id,
            amount=amount,
            currency=self.currency,
            provider=chosen_provider,
            order_version=order_version,
        )

        payment_payload["order_snapshot"] = {
            "items": (current_order or {}).get("items", []),
            "total": amount,
            "order_version": order_version,
        }

        await mongodb_session_manager.set_payment_details(session_id, payment_payload)
        return payment_payload

    async def confirm_mock_payment(self, session_id: str) -> Dict[str, Any]:
        session = await mongodb_session_manager.get_session(session_id)
        if not session:
            raise ValueError("Session not found")

        payment_state = (session.get("payment") or {}).copy()
        if not payment_state or str(payment_state.get("status") or "none") not in {"created", "pending"}:
            raise ValueError("No pending payment found for this session")

        paid_at = datetime.utcnow().isoformat()
        payment_id = payment_state.get("payment_id") or f"pay_{uuid.uuid4().hex[:12]}"

        await mongodb_session_manager.update_payment_status(
            session_id,
            "paid",
            {
                "paid_at": paid_at,
                "gateway_payment_id": payment_id,
            },
        )

        await mongodb_session_manager.complete_order(session_id)
        updated_session = await mongodb_session_manager.get_session(session_id)

        latest_order_id = None
        order_history = (updated_session or {}).get("order_history", [])
        if order_history:
            latest_order_id = order_history[-1].get("order_id")

        if latest_order_id:
            await mongodb_session_manager.update_payment_status(
                session_id,
                "paid",
                {"order_id": latest_order_id},
            )

        refreshed = await mongodb_session_manager.get_session(session_id)
        return {
            "session_id": session_id,
            "order_id": latest_order_id,
            "payment": (refreshed or {}).get("payment", {}),
        }

    async def _create_payment_payload(
        self,
        session_id: str,
        amount: float,
        currency: str,
        provider: str,
        order_version: int,
    ) -> Dict[str, Any]:
        if self.mode == "live":
            try:
                if provider == "razorpay":
                    return await self._create_live_razorpay_payload(
                        session_id=session_id,
                        amount=amount,
                        currency=currency,
                        order_version=order_version,
                    )
                if provider == "stripe":
                    return await self._create_live_stripe_payload(
                        session_id=session_id,
                        amount=amount,
                        currency=currency,
                        order_version=order_version,
                    )
            except Exception as exc:
                logger.warning("Live payment creation failed, falling back to mock: %s", exc)

        return self._create_mock_payload(
            session_id=session_id,
            amount=amount,
            currency=currency,
            provider=provider,
            order_version=order_version,
        )

    async def _create_live_razorpay_payload(
        self,
        session_id: str,
        amount: float,
        currency: str,
        order_version: int,
    ) -> Dict[str, Any]:
        if not self.razorpay_key_id or not self.razorpay_key_secret:
            raise ValueError("Razorpay credentials are not configured")

        amount_minor = int(round(amount * 100))
        receipt = f"qs_{session_id[-8:]}_{order_version}"

        async with httpx.AsyncClient(timeout=12.0) as client:
            response = await client.post(
                "https://api.razorpay.com/v1/orders",
                auth=(self.razorpay_key_id, self.razorpay_key_secret),
                json={
                    "amount": amount_minor,
                    "currency": currency,
                    "receipt": receipt,
                    "payment_capture": 1,
                },
            )
            response.raise_for_status()
            order_data = response.json()

        gateway_order_id = order_data.get("id")
        payment_id = f"pay_{uuid.uuid4().hex[:12]}"

        upi_uri = self._build_upi_uri(amount=amount, currency=currency, note=receipt)
        qr_payload = gateway_order_id or upi_uri

        return {
            "payment_id": payment_id,
            "provider": "razorpay",
            "status": "pending",
            "currency": currency,
            "amount": round(amount, 2),
            "amount_minor": amount_minor,
            "order_version": order_version,
            "gateway_order_id": gateway_order_id,
            "checkout_url": None,
            "qr_payload": qr_payload,
            "qr_code_url": self._build_qr_image_url(qr_payload),
            "created_at": datetime.utcnow().isoformat(),
            "expires_at": (datetime.utcnow() + timedelta(minutes=10)).isoformat(),
            "mode": "live",
        }

    async def _create_live_stripe_payload(
        self,
        session_id: str,
        amount: float,
        currency: str,
        order_version: int,
    ) -> Dict[str, Any]:
        if not self.stripe_secret_key:
            raise ValueError("Stripe secret key is not configured")

        amount_minor = int(round(amount * 100))
        payment_id = f"pay_{uuid.uuid4().hex[:12]}"

        async with httpx.AsyncClient(timeout=12.0) as client:
            response = await client.post(
                "https://api.stripe.com/v1/payment_intents",
                headers={"Authorization": f"Bearer {self.stripe_secret_key}"},
                data={
                    "amount": str(amount_minor),
                    "currency": currency.lower(),
                    "automatic_payment_methods[enabled]": "true",
                    "metadata[session_id]": session_id,
                    "metadata[order_version]": str(order_version),
                },
            )
            response.raise_for_status()
            intent = response.json()

        client_secret = intent.get("client_secret")
        intent_id = intent.get("id")
        qr_payload = client_secret or intent_id or payment_id

        return {
            "payment_id": payment_id,
            "provider": "stripe",
            "status": "pending",
            "currency": currency,
            "amount": round(amount, 2),
            "amount_minor": amount_minor,
            "order_version": order_version,
            "gateway_payment_intent": intent_id,
            "checkout_url": None,
            "client_secret": client_secret,
            "qr_payload": qr_payload,
            "qr_code_url": self._build_qr_image_url(qr_payload),
            "created_at": datetime.utcnow().isoformat(),
            "expires_at": (datetime.utcnow() + timedelta(minutes=10)).isoformat(),
            "mode": "live",
        }

    def _create_mock_payload(
        self,
        session_id: str,
        amount: float,
        currency: str,
        provider: str,
        order_version: int,
    ) -> Dict[str, Any]:
        amount_minor = int(round(amount * 100))
        payment_id = f"pay_{uuid.uuid4().hex[:12]}"
        reference = f"qs_{session_id[-8:]}_{order_version}"

        checkout_url = (
            f"https://checkout.quickserve.local/{provider}/{payment_id}"
        )

        # Safety default: mock QR must not trigger real payment rails.
        if self.mock_use_upi:
            qr_payload = self._build_upi_uri(amount=amount, currency=currency, note=reference)
        else:
            qr_payload = (
                f"quickserve-mock://payment?ref={quote(reference, safe='')}&"
                f"provider={quote(provider, safe='')}&amount={amount:.2f}&currency={quote(currency, safe='')}"
            )

        return {
            "payment_id": payment_id,
            "provider": provider,
            "status": "pending",
            "currency": currency,
            "amount": round(amount, 2),
            "amount_minor": amount_minor,
            "order_version": order_version,
            "gateway_reference": reference,
            "checkout_url": checkout_url,
            "qr_payload": qr_payload,
            "qr_code_url": self._build_qr_image_url(qr_payload),
            "created_at": datetime.utcnow().isoformat(),
            "expires_at": (datetime.utcnow() + timedelta(minutes=10)).isoformat(),
            "mode": "mock",
        }

    def _build_upi_uri(self, amount: float, currency: str, note: str) -> str:
        return (
            f"upi://pay?pa={quote(self.upi_vpa, safe='')}&pn={quote('QuickServe', safe='')}&"
            f"am={amount:.2f}&cu={quote(currency, safe='')}&tn={quote(note, safe='')}"
        )

    def _build_qr_image_url(self, payload: str) -> str:
        # External QR rendering endpoint used only for display convenience.
        return f"https://api.qrserver.com/v1/create-qr-code/?size=240x240&data={quote(payload, safe='')}"


payment_service = PaymentService()
