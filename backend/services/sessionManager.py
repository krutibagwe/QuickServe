import time
import uuid
import logging
from typing import Dict, List, Optional, Any
from dataclasses import dataclass, field
import asyncio

logger = logging.getLogger(__name__)

@dataclass
class ConversationSession:
    """Represents a single conversation session"""
    session_id: str
    conversation_history: List[Dict[str, str]] = field(default_factory=list)
    current_order: Dict[str, Any] = field(default_factory=lambda: {"items": [], "total": 0.0})
    order_summary: Dict[str, Any] = field(default_factory=lambda: {"items": [], "total": 0.0})
    created_at: float = field(default_factory=time.time)
    last_activity: float = field(default_factory=time.time)
    order_version: int = field(default=0)  # NEW: Version tracking for changes
    
    def add_user_message(self, message: str):
        """Add user message to conversation history"""
        self.conversation_history.append({
            "role": "user", 
            "content": message
        })
        self.last_activity = time.time()
    
    def add_assistant_message(self, message: str):
        """Add assistant message to conversation history"""
        self.conversation_history.append({
            "role": "assistant", 
            "content": message
        })
        self.last_activity = time.time()
    
    def add_ai_message(self, message: str):
        """Add AI message to conversation history (alias for add_assistant_message)"""
        self.add_assistant_message(message)
    
    def add_order_items(self, items: List[Dict]):
        """Add items to current order with proper validation"""
        if not items:
            return
        
        for item in items:
            self._add_single_item(item)
        
        self._recalculate_order()
        self._sync_order_summary()
        self.order_version += 1
        logger.info(f"Order updated - Version: {self.order_version}, Items: {len(self.current_order['items'])}")
    
    def _add_single_item(self, item: Dict):
        """Add a single item with duplicate checking"""
        if "items" not in self.current_order:
            self.current_order["items"] = []
        
        # Check for existing item by name (case-insensitive)
        existing_item = None
        for existing in self.current_order["items"]:
            if existing.get("name", "").lower() == item.get("name", "").lower():
                existing_item = existing
                break
        
        if existing_item:
            # Increase quantity
            existing_item["quantity"] = existing_item.get("quantity", 1) + 1
            logger.info(f"Increased quantity: {item['name']} -> {existing_item['quantity']}")
        else:
            # Add new item with validation
            new_item = {
                "id": item.get("id"),
                "name": item.get("name", "Unknown Item"),
                "price": float(item.get("price", 0)),
                "quantity": 1,
                "category": item.get("category", "unknown")
            }
            self.current_order["items"].append(new_item)
            logger.info(f"Added new item: {new_item['name']} - ${new_item['price']}")
    
    def _increment_version(self):
        """Increment order version"""
        self.order_version += 1
        self.last_activity = time.time()
        logger.info(f"🔄 Order version incremented: {self.order_version}")

    def _recalculate_order(self):
        """Recalculate current_order total based on items' price * quantity"""
        total = 0.0
        items = self.current_order.get("items", [])
        for item in items:
            price = float(item.get("price", 0.0))
            qty = int(item.get("quantity", 1))
            total += price * qty
        old_total = self.current_order.get("total", 0.0)
        self.current_order["total"] = round(total, 2)
        logger.info(f"🧮 Total recalculated: ${old_total:.2f} → ${self.current_order['total']:.2f}")

    def _sync_order_summary(self):
        """Synchronize a simple order_summary copy for convenience"""
        self.order_summary["items"] = [
            {"name": i.get("name"), "quantity": i.get("quantity"), "price": i.get("price")}
            for i in self.current_order.get("items", [])
        ]
        self.order_summary["total"] = self.current_order.get("total", 0.0)

    def clear_order(self):
        """Clear the order"""
        self.current_order = {"items": [], "total": 0.0}
        self.order_summary = {"items": [], "total": 0.0}
        self._increment_version()
        logger.info("🧹 Order cleared")

    def remove_items_by_name(self, names: List[str]) -> List[str]:
        """
        Remove items by name (case-insensitive, fuzzy matching).
        Returns list of removed item names.
        """
        if "items" not in self.current_order or not self.current_order["items"]:
            logger.warning("⚠️ No items in order to remove")
            return []
        
        removed = []
        normalized = [n.lower().strip() for n in names]
        before_count = len(self.current_order["items"])
        
        logger.info(f"🔍 Attempting to remove: {names}")
        logger.info(f"Current order items: {[item['name'] for item in self.current_order['items']]}")
        
        # Create new list without matching items
        new_items = []
        for item in self.current_order["items"]:
            item_name = item.get("name", "").lower().strip()
            should_remove = False
            
            # Check exact match
            if item_name in normalized:
                should_remove = True
                removed.append(item["name"])
                logger.info(f"➖ Removing (exact match): {item['name']}")
            
            # Check partial match
            elif any(norm in item_name for norm in normalized if len(norm) > 3):
                should_remove = True
                removed.append(item["name"])
                logger.info(f"➖ Removing (partial match): {item['name']}")
            
            # Check keyword match
            else:
                for norm in normalized:
                    norm_words = norm.split()
                    if len(norm_words) >= 2:
                        if all(word in item_name for word in norm_words if len(word) > 2):
                            should_remove = True
                            removed.append(item["name"])
                            logger.info(f"➖ Removing (keyword match): {item['name']}")
                            break
            
            if not should_remove:
                new_items.append(item)
        
        self.current_order["items"] = new_items
        after_count = len(self.current_order["items"])
        
        if after_count < before_count:
            logger.info(f"✅ Removed {before_count - after_count} items: {removed}")
            self._recalculate_order()
            self._sync_order_summary()
            self._increment_version()
        else:
            logger.warning(f"⚠️ No matching items found to remove. Searched for: {names}")
        
        return removed

    def update_item_quantity(self, item_name: str, new_quantity: int):
        """Update quantity for a specific item"""
        for item in self.current_order.get("items", []):
            if item.get("name", "").lower() == item_name.lower():
                old_qty = item.get("quantity", 1)
                item["quantity"] = max(1, new_quantity)  # Minimum quantity is 1
                logger.info(f"Updated {item_name}: {old_qty} -> {item['quantity']}")
                
                self._recalculate_order()
                self._sync_order_summary()
                self.order_version += 1
                break
    
    def get_order_summary(self) -> str:
        """Get formatted order summary"""
        if not self.current_order.get("items"):
            return "No items in order."
        
        lines = []
        for item in self.current_order["items"]:
            name = item.get("name", "Unknown")
            qty = item.get("quantity", 1)
            price = item.get("price", 0)
            lines.append(f"- {name} x{qty} (${price:.2f} each)")
        
        lines.append(f"\nTotal: ${self.current_order.get('total', 0):.2f}")
        return "\n".join(lines)
    
    def add_item_with_quantity(self, item: Dict, quantity: int):
        """Add an item with a specific quantity (overwrite if exists)."""
        name = item.get("name", "Unknown Item")
        qty = int(max(1, quantity))
        existing = next((x for x in self.current_order.get("items",[]) if x.get("name","").lower() == name.lower()), None)
        if existing:
            old = existing.get("quantity",1)
            existing["quantity"] = qty
            logger.info(f"🔢 Set quantity: {name} ({old} → {qty})")
        else:
            new_item = {
                "id": item.get("id"),
                "name": name,
                "price": float(item.get("price", 0.0)),
                "quantity": qty,
                "category": item.get("category")
            }
            self.current_order.setdefault("items", []).append(new_item)
            logger.info(f"➕ Added new item with qty: {qty}x {name} - ${new_item['price']:.2f}")
        self._recalculate_order()
        self._sync_order_summary()
        self.order_version += 1

    def get_conversation_context(self, max_messages: int = 8) -> List[Dict]:
        """Get recent conversation context"""
        return self.conversation_history[-max_messages:] if self.conversation_history else []

class SessionManager:
    """Enhanced session manager with better order tracking"""
    
    def __init__(self, cleanup_interval: int = 300, session_timeout: int = 1800):
        self.sessions: Dict[str, ConversationSession] = {}
        self.cleanup_interval = cleanup_interval
        self.session_timeout = session_timeout
        self._cleanup_task = None
        logger.info(f"SessionManager initialized - cleanup every {cleanup_interval}s, timeout after {session_timeout}s")
    
    def generate_session_id(self) -> str:
        """Generate unique session ID"""
        timestamp = int(time.time())
        unique_id = str(uuid.uuid4())[:8]
        return f"session_{timestamp}_{unique_id}"
    
    def create_session(self) -> ConversationSession:
        """Create new conversation session"""
        session_id = self.generate_session_id()
        session = ConversationSession(session_id=session_id)
        self.sessions[session_id] = session
        logger.info(f"Created new session: {session_id}")
        return session
    
    def get_session(self, session_id: str) -> Optional[ConversationSession]:
        """Retrieve existing session"""
        if session_id and session_id in self.sessions:
            session = self.sessions[session_id]
            session.last_activity = time.time()
            return session
        return None
    
    def get_or_create_session(self, session_id: Optional[str] = None) -> ConversationSession:
        """Get existing session or create new one"""
        if session_id:
            session = self.get_session(session_id)
            if session:
                return session
        return self.create_session()
    
    def update_session_order(self, session_id: str, action: str, items: List[Dict] = None) -> bool:
        """Enhanced order update with better error handling"""
        session = self.get_session(session_id)
        if not session:
            logger.error(f"Session {session_id} not found for order update")
            return False
        
        logger.info(f"Session {session_id} - Order update: {action}")
        
        try:
            if action == "clear":
                session.clear_order()
                
            elif action == "add" and items:
                session.add_order_items(items)
                
            elif action == "remove" and items:
                item_names = [item.get("name") for item in items if item.get("name")]
                session.remove_items_by_name(item_names)
                
            elif action == "modify" and items:
                for modification in items:
                    if "item" in modification and "new_quantity" in modification:
                        item_name = modification["item"].get("name")
                        new_qty = modification["new_quantity"]
                        if item_name:
                            session.update_item_quantity(item_name, new_qty)
            
            logger.info(f"✅ Session {session_id} updated - Items: {len(session.current_order['items'])}, Total: ${session.current_order['total']:.2f}, Version: {session.order_version}")
            return True
            
        except Exception as e:
            logger.error(f"❌ Error updating session {session_id}: {e}")
            return False

# Global session manager instance
session_manager = SessionManager(
    cleanup_interval=300,  # Clean up every 5 minutes
    session_timeout=1800   # 30 minute timeout
)