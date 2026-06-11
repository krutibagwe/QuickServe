from datetime import datetime
from typing import Dict, List
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request

from api.schemas.order import Order, OrderCreate, OrderItem, OrderStatus, OrderUpdate
from api.schemas.response import APIResponse
from services.menu_service import menu_service
from services.mongodb_session_manager import mongodb_session_manager

router = APIRouter()
orders_db: Dict[str, Order] = {}


def _compute_totals(items: List[OrderItem]) -> tuple[float, float, float]:
    subtotal = round(sum(item.item_total for item in items), 2)
    tax = round(subtotal * 0.08, 2)
    total = round(subtotal + tax, 2)
    return subtotal, tax, total


async def _build_order_items(order_data: OrderCreate) -> List[OrderItem]:
    menu_items = await menu_service.get_menu_items_flat()
    price_by_id = {int(item.get("id")): float(item.get("price", 0.0)) for item in menu_items if item.get("id") is not None}

    order_items: List[OrderItem] = []
    for raw in order_data.items:
        price = price_by_id.get(int(raw.menu_item_id))
        if price is None:
            raise HTTPException(status_code=400, detail=f"Unknown menu_item_id: {raw.menu_item_id}")

        item_total = round(price * raw.quantity, 2)
        order_items.append(
            OrderItem(
                id=str(uuid4()),
                menu_item_id=raw.menu_item_id,
                quantity=raw.quantity,
                modifiers=raw.modifiers,
                special_instructions=raw.special_instructions,
                price=price,
                item_total=item_total,
            )
        )
    return order_items


@router.post("/orders", response_model=Order)
async def create_order(order_data: OrderCreate):
    order_items = await _build_order_items(order_data)
    subtotal, tax, total = _compute_totals(order_items)

    order = Order(
        id=str(uuid4()),
        items=order_items,
        subtotal=subtotal,
        tax=tax,
        total=total,
        status=OrderStatus.PENDING,
        customer_name=order_data.customer_name,
        customer_phone=order_data.customer_phone,
        notes=order_data.notes,
        created_at=datetime.now(),
        updated_at=datetime.now(),
    )

    orders_db[order.id] = order
    return order


@router.post("/orders/from-session/{session_id}", response_model=Order)
async def create_order_from_session(session_id: str):
    session = await mongodb_session_manager.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    current_order = session.get("current_order", {})
    session_items = current_order.get("items", [])
    if not session_items:
        raise HTTPException(status_code=400, detail="Session has no order items")

    order_items: List[OrderItem] = []
    for src in session_items:
        price = float(src.get("price", 0.0))
        qty = int(src.get("quantity", 1))
        order_items.append(
            OrderItem(
                id=str(uuid4()),
                menu_item_id=int(src.get("id", 0) or 0),
                quantity=qty,
                modifiers=[],
                special_instructions=None,
                price=price,
                item_total=round(price * qty, 2),
            )
        )

    subtotal, tax, total = _compute_totals(order_items)

    order = Order(
        id=str(uuid4()),
        items=order_items,
        subtotal=subtotal,
        tax=tax,
        total=total,
        status=OrderStatus.PENDING,
        customer_name=None,
        customer_phone=None,
        notes=f"Created from session {session_id}",
        created_at=datetime.now(),
        updated_at=datetime.now(),
    )

    orders_db[order.id] = order
    return order


@router.get("/orders", response_model=List[Order])
async def get_orders():
    return list(orders_db.values())


@router.get("/orders/{order_id}", response_model=Order)
async def get_order(order_id: str):
    if order_id not in orders_db:
        raise HTTPException(status_code=404, detail="Order not found")
    return orders_db[order_id]


@router.patch("/orders/{order_id}", response_model=Order)
async def update_order(order_id: str, update_data: OrderUpdate):
    if order_id not in orders_db:
        raise HTTPException(status_code=404, detail="Order not found")

    order = orders_db[order_id]
    if update_data.status:
        order.status = update_data.status
    if update_data.notes:
        order.notes = update_data.notes
    order.updated_at = datetime.now()
    orders_db[order_id] = order
    return order


@router.delete("/orders/{order_id}", response_model=APIResponse)
async def cancel_order(order_id: str):
    if order_id not in orders_db:
        raise HTTPException(status_code=404, detail="Order not found")

    order = orders_db[order_id]
    order.status = OrderStatus.CANCELLED
    order.updated_at = datetime.now()
    orders_db[order_id] = order

    return APIResponse(success=True, message=f"Order {order_id} has been cancelled")


@router.post("/payment/webhook")
async def payment_webhook(request: Request):
    payload = await request.body()
    signature = request.headers.get("X-Razorpay-Signature")

    return {
        "success": True,
        "message": "Webhook received",
        "signature_present": bool(signature),
        "payload_size": len(payload),
    }
