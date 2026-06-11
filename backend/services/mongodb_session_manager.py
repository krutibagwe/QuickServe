import time
import uuid
import logging
from typing import Dict, List, Optional, Any
from datetime import datetime, timedelta
from db.mongodb import mongodb

logger = logging.getLogger(__name__)

class MongoDBSessionManager:
    """MongoDB-backed session manager with persistent storage"""
    
    def __init__(self, session_timeout: int = 1800):
        self.session_timeout = session_timeout  # 30 minutes
        self._active_sessions_cache: Dict[str, Dict] = {}  # In-memory hot cache
        logger.info(f"MongoDBSessionManager initialized - timeout: {session_timeout}s")
    
    def generate_session_id(self) -> str:
        """Generate unique session ID"""
        timestamp = int(time.time())
        unique_id = str(uuid.uuid4())[:8]
        return f"session_{timestamp}_{unique_id}"
    
    async def create_session(self, menu_version: int) -> Dict:
        """Create new session in MongoDB and cache"""
        session_id = self.generate_session_id()
        now = datetime.now()
        
        session_data = {
            "session_id": session_id,
            "conversation_history": [],
            "current_order": {
                "items": [],
                "total": 0.0,
                "order_version": 0,
                "last_modified": now
            },
            "order_history": [],
            "created_at": now,
            "last_activity": now,
            "expires_at": now + timedelta(seconds=self.session_timeout),
            "is_active": True,
            "completed": False,
            "menu_version_at_creation": menu_version,
            "user_preferences": {
                "favorite_items": [],
                "order_count": 0
            },
            "payment": {
                "status": "none",
                "provider": None,
                "amount": 0.0,
                "currency": "INR",
                "updated_at": now,
            },
        }
        
        try:
            await mongodb.db.sessions.insert_one(session_data.copy())
            self._active_sessions_cache[session_id] = session_data
            logger.info(f"✅ Created session: {session_id} (Menu v{menu_version})")
            return session_data
        except Exception as e:
            logger.error(f"❌ Failed to create session: {e}")
            raise
    
    async def get_session(self, session_id: str) -> Optional[Dict]:
        """Get session from cache or MongoDB"""
        if not session_id:
            return None
        
        # Check memory cache first
        if session_id in self._active_sessions_cache:
            await self._update_last_activity(session_id)
            return self._active_sessions_cache[session_id]
        
        # Fetch from MongoDB
        try:
            session = await mongodb.db.sessions.find_one({
                "session_id": session_id,
                "is_active": True
            })
            
            if session:
                if session["expires_at"] < datetime.now():
                    await self.end_session(session_id)
                    return None
                
                session["_id"] = str(session["_id"])
                self._active_sessions_cache[session_id] = session
                await self._update_last_activity(session_id)
                return session
            
            return None
        except Exception as e:
            logger.error(f"❌ Error fetching session {session_id}: {e}")
            return None
    
    async def get_or_create_session(
        self, 
        session_id: Optional[str] = None, 
        menu_version: int = 0
    ) -> Dict:
        """Get existing session or create new one"""
        if session_id:
            session = await self.get_session(session_id)
            if session:
                return session
        
        return await self.create_session(menu_version)
    
    async def add_message(self, session_id: str, role: str, content: str) -> bool:
        """Add message to conversation history"""
        try:
            message = {
                "role": role,
                "content": content,
                "timestamp": datetime.now()
            }
            
            result = await mongodb.db.sessions.update_one(
                {"session_id": session_id},
                {
                    "$push": {"conversation_history": message},
                    "$set": {"last_activity": datetime.now()}
                }
            )
            
            if session_id in self._active_sessions_cache:
                self._active_sessions_cache[session_id]["conversation_history"].append(message)
                self._active_sessions_cache[session_id]["last_activity"] = datetime.now()
            
            return result.modified_count > 0
        except Exception as e:
            logger.error(f"❌ Error adding message: {e}")
            return False

    async def add_messages_batch(self, session_id: str, messages: List[Dict]) -> bool:
        """Add multiple messages to conversation history in a single DB write."""
        try:
            now = datetime.now()
            timestamped = [
                {
                    "role": msg["role"],
                    "content": msg["content"],
                    "timestamp": now,
                }
                for msg in messages
            ]

            result = await mongodb.db.sessions.update_one(
                {"session_id": session_id},
                {
                    "$push": {"conversation_history": {"$each": timestamped}},
                    "$set": {"last_activity": now},
                },
            )

            if session_id in self._active_sessions_cache:
                cached = self._active_sessions_cache[session_id]
                cached["conversation_history"].extend(timestamped)
                cached["last_activity"] = now

            return result.modified_count > 0
        except Exception as e:
            logger.error(f"❌ Error batch-adding messages: {e}")
            return False

    async def update_order(
        self, 
        session_id: str, 
        action: str, 
        items: Optional[List[Dict]] = None
    ) -> bool:
        """Update session order"""
        try:
            session = await self.get_session(session_id)
            if not session:
                return False
            
            current_order = session["current_order"]
            order_items = current_order.get("items", [])
            
            if action == "clear":
                order_items = []
                total = 0.0
                
            elif action == "add" and items:
                for item in items:
                    quantity = item.get("quantity", 1)
                    existing = next(
                        (x for x in order_items if x["name"].lower() == item["name"].lower()), 
                        None
                    )
                    
                    if existing:
                        existing["quantity"] += quantity
                    else:
                        order_items.append({
                            "id": item["id"],
                            "name": item["name"],
                            "price": float(item["price"]),
                            "quantity": quantity,
                            "category": item.get("category", "unknown"),
                            "added_at": datetime.now()
                        })
                
                total = sum(i["price"] * i["quantity"] for i in order_items)
                
            elif action == "remove" and items:
                # Quantity-aware removal: reduce qty or remove entirely
                for item_to_remove in items:
                    item_name_lower = item_to_remove["name"].lower()
                    qty_to_remove = item_to_remove.get("quantity", 1)
                    
                    for order_item in order_items:
                        if order_item["name"].lower() == item_name_lower:
                            current_qty = order_item.get("quantity", 1)
                            if qty_to_remove >= current_qty:
                                # Remove entire item
                                order_items = [i for i in order_items if i["name"].lower() != item_name_lower]
                            else:
                                # Reduce quantity
                                order_item["quantity"] = current_qty - qty_to_remove
                            break
                
                total = sum(i["price"] * i["quantity"] for i in order_items)
                
            elif action == "modify" and items:
                for modification in items:
                    item_name = modification["item"]["name"].lower()
                    new_qty = modification["new_quantity"]
                    
                    for order_item in order_items:
                        if order_item["name"].lower() == item_name:
                            order_item["quantity"] = max(1, new_qty)
                            break
                
                total = sum(i["price"] * i["quantity"] for i in order_items)
            else:
                return False
            
            new_version = current_order.get("order_version", 0) + 1
            
            result = await mongodb.db.sessions.update_one(
                {"session_id": session_id},
                {
                    "$set": {
                        "current_order.items": order_items,
                        "current_order.total": round(total, 2),
                        "current_order.order_version": new_version,
                        "current_order.last_modified": datetime.now(),
                        "last_activity": datetime.now()
                    }
                }
            )
            
            if session_id in self._active_sessions_cache:
                cached = self._active_sessions_cache[session_id]
                cached["current_order"]["items"] = order_items
                cached["current_order"]["total"] = round(total, 2)
                cached["current_order"]["order_version"] = new_version
            
            # Detailed cart state logging for debugging
            cart_summary = ", ".join(
                f"{item['quantity']}x {item['name']}" for item in order_items
            ) if order_items else "empty"
            logger.info(
                f"✅ Order updated [{action}] - Items: {len(order_items)}, "
                f"Total: ₹{round(total, 2)} | Cart: [{cart_summary}]"
            )
            return result.modified_count > 0
            
        except Exception as e:
            logger.error(f"❌ Error updating order: {e}")
            return False
    
    async def complete_order(self, session_id: str) -> bool:
        """Move current order to history"""
        try:
            session = await self.get_session(session_id)
            if not session or not session["current_order"]["items"]:
                return False
            
            order_id = f"order_{int(time.time())}_{uuid.uuid4().hex[:6]}"
            
            completed_order = {
                "order_id": order_id,
                "items": session["current_order"]["items"],
                "total": session["current_order"]["total"],
                "completed_at": datetime.now(),
                "status": "completed"
            }
            
            result = await mongodb.db.sessions.update_one(
                {"session_id": session_id},
                {
                    "$push": {"order_history": completed_order},
                    "$set": {
                        "current_order": {
                            "items": [],
                            "total": 0.0,
                            "order_version": 0,
                            "last_modified": datetime.now()
                        }
                    },
                    "$inc": {"user_preferences.order_count": 1}
                }
            )
            
            if session_id in self._active_sessions_cache:
                cached = self._active_sessions_cache[session_id]
                cached["order_history"].append(completed_order)
                cached["current_order"] = {
                    "items": [], "total": 0.0, "order_version": 0, 
                    "last_modified": datetime.now()
                }
            
            logger.info(f"✅ Order completed - ID: {order_id}")
            return result.modified_count > 0
            
        except Exception as e:
            logger.error(f"❌ Error completing order: {e}")
            return False

    async def set_order_from_llm(
        self,
        session_id: str,
        cart: list,
        order_total: float,
    ) -> bool:
        """Directly replace order state with the LLM's authoritative cart.

        In the LLM-first architecture the LLM returns the COMPLETE cart each
        turn.  This method writes that cart verbatim into the session —
        no delta parsing, no item resolution needed.
        """
        try:
            now = datetime.now()

            # Build clean order items from the LLM cart
            order_items = []
            for item in (cart or []):
                order_items.append({
                    "name": str(item.get("item_name", "")).strip(),
                    "price": float(item.get("unit_price", 0)),
                    "quantity": max(1, int(item.get("quantity", 1))),
                    "modifiers": item.get("modifiers") or [],
                    "subtotal": float(item.get("subtotal", 0)),
                    "added_at": now,
                })

            total = round(float(order_total), 2)

            # Get current version for incrementing
            session = await self.get_session(session_id)
            current_version = 0
            if session:
                current_version = session.get("current_order", {}).get("order_version", 0)
            new_version = current_version + 1

            result = await mongodb.db.sessions.update_one(
                {"session_id": session_id},
                {
                    "$set": {
                        "current_order.items": order_items,
                        "current_order.total": total,
                        "current_order.order_version": new_version,
                        "current_order.last_modified": now,
                        "last_activity": now,
                    }
                },
            )

            # Update in-memory cache
            if session_id in self._active_sessions_cache:
                cached = self._active_sessions_cache[session_id]
                cached["current_order"]["items"] = order_items
                cached["current_order"]["total"] = total
                cached["current_order"]["order_version"] = new_version

            cart_summary = (
                ", ".join(f"{i['quantity']}x {i['name']}" for i in order_items)
                if order_items
                else "empty"
            )
            logger.info(
                "✅ Order synced from LLM — Items: %d, Total: ₹%.2f | Cart: [%s]",
                len(order_items),
                total,
                cart_summary,
            )

            return result.modified_count > 0

        except Exception as e:
            logger.error("❌ Error syncing order from LLM: %s", e)
            return False

    async def set_payment_details(self, session_id: str, payment: Dict[str, Any]) -> bool:
        """Persist payment state for a session."""
        try:
            payment_data = {
                **(payment or {}),
                "updated_at": datetime.now(),
            }

            result = await mongodb.db.sessions.update_one(
                {"session_id": session_id},
                {
                    "$set": {
                        "payment": payment_data,
                        "last_activity": datetime.now(),
                    }
                },
            )

            if session_id in self._active_sessions_cache:
                self._active_sessions_cache[session_id]["payment"] = payment_data
                self._active_sessions_cache[session_id]["last_activity"] = datetime.now()

            return result.modified_count > 0
        except Exception as e:
            logger.error(f"❌ Error setting payment details: {e}")
            return False

    async def update_payment_status(
        self,
        session_id: str,
        status: str,
        extra: Optional[Dict[str, Any]] = None,
    ) -> bool:
        """Update only payment status and optional metadata fields."""
        try:
            session = await self.get_session(session_id)
            if not session:
                return False

            current_payment = (session.get("payment") or {}).copy()
            current_payment["status"] = status
            current_payment["updated_at"] = datetime.now()
            if extra:
                current_payment.update(extra)

            return await self.set_payment_details(session_id, current_payment)
        except Exception as e:
            logger.error(f"❌ Error updating payment status: {e}")
            return False
    
    async def end_session(self, session_id: str) -> bool:
        """End session"""
        try:
            result = await mongodb.db.sessions.update_one(
                {"session_id": session_id},
                {"$set": {"is_active": False, "completed": True}}
            )
            
            if session_id in self._active_sessions_cache:
                del self._active_sessions_cache[session_id]
            
            return result.modified_count > 0
        except Exception as e:
            logger.error(f"❌ Error ending session: {e}")
            return False
    
    async def _update_last_activity(self, session_id: str):
        """Update last activity timestamp"""
        try:
            new_expires = datetime.now() + timedelta(seconds=self.session_timeout)
            
            await mongodb.db.sessions.update_one(
                {"session_id": session_id},
                {
                    "$set": {
                        "last_activity": datetime.now(),
                        "expires_at": new_expires
                    }
                }
            )
            
            if session_id in self._active_sessions_cache:
                self._active_sessions_cache[session_id]["last_activity"] = datetime.now()
                self._active_sessions_cache[session_id]["expires_at"] = new_expires
                
        except Exception as e:
            logger.error(f"❌ Error updating activity: {e}")
    
    async def get_conversation_context(self, session_id: str, max_messages: int = 8) -> List[Dict]:
        """Get recent conversation history"""
        session = await self.get_session(session_id)
        if not session:
            return []
        
        history = session.get("conversation_history", [])
        return history[-max_messages:] if history else []
    
    async def cleanup_expired_sessions(self):
        """Remove expired sessions"""
        try:
            result = await mongodb.db.sessions.update_many(
                {
                    "expires_at": {"$lt": datetime.now()},
                    "is_active": True
                },
                {"$set": {"is_active": False, "completed": True}}
            )
            
            if result.modified_count > 0:
                logger.info(f"🧹 Cleaned up {result.modified_count} expired sessions")
            
            expired_ids = [
                sid for sid, sess in self._active_sessions_cache.items()
                if sess["expires_at"] < datetime.now()
            ]
            
            for sid in expired_ids:
                del self._active_sessions_cache[sid]
                
        except Exception as e:
            logger.error(f"❌ Cleanup failed: {e}")

# Global instance
mongodb_session_manager = MongoDBSessionManager(session_timeout=1800)
