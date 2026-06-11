"""
QuickServe Rasa Custom Actions

Per LLM Integration Architecture:
- Actions implement business logic (cart mutations)
- Cart state is stored in tracker slots (or external DB)
- LLM is called ONLY for response rendering
- Low temperature (0.3-0.5) for ordering flows
- Skip LLM if NLU confidence < 0.50
"""

import json
import logging
import os
from typing import Any, Dict, List, Optional, Text

import httpx
from rasa_sdk import Action, Tracker
from rasa_sdk.events import SlotSet
from rasa_sdk.executor import CollectingDispatcher

logger = logging.getLogger(__name__)

# =============================================================================
# Configuration
# =============================================================================
OPENROUTER_URL = os.getenv("OPENROUTER_API_URL", "https://openrouter.ai/api/v1/chat/completions")
OPENROUTER_KEY = os.getenv("OPENROUTER_API_KEY", "")
LLM_MODEL = os.getenv("LLM_MODEL", "meta-llama/llama-3.2-3b-instruct:free")
LLM_TEMPERATURE = 0.3
LLM_MAX_TOKENS = 200
MIN_CONFIDENCE = 0.50

# Menu data (in production, load from DB/API)
MENU_DATA = {
    "chicken": [
        {"id": 1, "name": "2 Pc Hot & Crispy Chicken", "price": 179},
        {"id": 2, "name": "4 Pc Hot & Crispy Chicken", "price": 349},
        {"id": 3, "name": "6 Pc Hot & Crispy Chicken", "price": 499},
        {"id": 4, "name": "8 Pc Hot & Crispy Chicken", "price": 649},
        {"id": 5, "name": "10 Pc Hot & Crispy Chicken", "price": 799},
        {"id": 6, "name": "12 Pc Hot & Crispy Chicken", "price": 899},
        {"id": 7, "name": "6 Pc Peri Peri Chicken", "price": 549},
        {"id": 8, "name": "8 Pc Peri Peri Chicken", "price": 699},
        {"id": 9, "name": "Chicken Popcorn (Regular)", "price": 129},
        {"id": 10, "name": "Chicken Popcorn (Large)", "price": 179},
        {"id": 11, "name": "Chicken Strips", "price": 169},
        {"id": 12, "name": "Hot Wings", "price": 169},
    ],
    "burgers": [
        {"id": 20, "name": "Veg Zinger Burger", "price": 139},
        {"id": 21, "name": "Chicken Zinger Burger", "price": 169},
        {"id": 22, "name": "Double Chicken Zinger", "price": 219},
        {"id": 23, "name": "Tandoori Zinger Burger", "price": 189},
        {"id": 24, "name": "Classic Chicken Burger", "price": 149},
        {"id": 25, "name": "Zinger Pro Burger", "price": 229},
        {"id": 26, "name": "Classic Zinger Burger", "price": 189},
    ],
    "combos": [
        {"id": 30, "name": "Ultimate Savings Bucket", "price": 659},
        {"id": 31, "name": "All-in-One Bucket", "price": 519},
        {"id": 32, "name": "10 Pc Strips Bucket", "price": 469},
        {"id": 33, "name": "Zinger Burger Box", "price": 299},
        {"id": 34, "name": "Veg Zinger Box", "price": 279},
        {"id": 35, "name": "Chicken Meal Box", "price": 349},
        {"id": 36, "name": "Popcorn Chicken Box", "price": 329},
    ],
    "sides": [
        {"id": 40, "name": "Veg Strips", "price": 119},
        {"id": 41, "name": "French Fries", "price": 109},
        {"id": 42, "name": "Large Fries", "price": 129},
        {"id": 43, "name": "Peri Peri Fries", "price": 139},
        {"id": 44, "name": "Cheese Fries", "price": 149},
    ],
    "rice_bowls": [
        {"id": 50, "name": "Veg Rice Bowl", "price": 149},
        {"id": 51, "name": "Chicken Rice Bowl", "price": 179},
        {"id": 52, "name": "Popcorn Chicken Rice Bowl", "price": 189},
    ],
    "desserts": [
        {"id": 60, "name": "Chocolate Lava Cake", "price": 99},
        {"id": 61, "name": "Chocolate Sundae", "price": 99},
        {"id": 62, "name": "Soft Serve Ice Cream", "price": 59},
    ],
    "beverages": [
        {"id": 70, "name": "Pepsi", "price": 60},
        {"id": 71, "name": "Mirinda", "price": 60},
        {"id": 72, "name": "7Up", "price": 60},
        {"id": 73, "name": "Mountain Dew", "price": 60},
    ]
}


def get_all_menu_items() -> List[Dict]:
    """Flatten menu data into a single list."""
    items = []
    for category_items in MENU_DATA.values():
        items.extend(category_items)
    return items


def find_menu_item(name: str) -> Optional[Dict]:
    """Find a menu item by name (fuzzy match)."""
    name_lower = name.lower().strip()
    for item in get_all_menu_items():
        if name_lower in item["name"].lower() or item["name"].lower() in name_lower:
            return item
    return None


def get_cart_state(tracker: Tracker) -> Dict:
    """Read cart from tracker slots."""
    cart = tracker.get_slot("cart_state")
    if cart and isinstance(cart, dict):
        return cart
    return {"items": [], "total": 0.0}


def calculate_total(items: List[Dict]) -> float:
    """Calculate cart total."""
    return sum(item.get("price", 0) * item.get("quantity", 1) for item in items)


def call_llm(system_prompt: str) -> str:
    """Call OpenRouter LLM for response generation."""
    if not OPENROUTER_KEY:
        return ""
    
    try:
        with httpx.Client(timeout=10.0) as client:
            response = client.post(
                OPENROUTER_URL,
                headers={
                    "Authorization": f"Bearer {OPENROUTER_KEY}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": LLM_MODEL,
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": "[Generate a friendly reply based on context above]"},
                    ],
                    "temperature": LLM_TEMPERATURE,
                    "max_tokens": LLM_MAX_TOKENS,
                },
            )
            response.raise_for_status()
            return response.json()["choices"][0]["message"]["content"].strip()
    except Exception as e:
        logger.error(f"LLM call failed: {e}")
        return ""


def build_system_prompt(
    intent: str,
    confidence: float,
    entities: Dict,
    cart: Dict,
    user_msg: str,
) -> str:
    """Build system prompt per LLM integration architecture."""
    cart_str = "Empty"
    if cart.get("items"):
        cart_lines = [f"  - {i['quantity']}x {i['name']} (₹{i['price']})" for i in cart["items"]]
        cart_str = "\n".join(cart_lines) + f"\n  Total: ₹{cart.get('total', 0):.2f}"
    
    return f"""You are QuickServe's voice assistant. Generate a friendly reply based on CONTEXT below.

HARD RULES:
1. Do NOT re-classify intent. Intent is already determined.
2. Do NOT invent cart contents. Use ONLY what is in CURRENT CART.
3. Reply in 1-3 sentences. Be warm and concise.

CONTEXT:
INTENT: {intent}
CONFIDENCE: {confidence:.2f}
ENTITIES: {json.dumps(entities, ensure_ascii=False)}
CURRENT CART:
{cart_str}
USER MESSAGE (tone reference only): "{user_msg}"

Generate the reply:"""


# =============================================================================
# Cart Actions
# =============================================================================

class ActionAddToCart(Action):
    def name(self) -> Text:
        return "action_add_to_cart"

    def run(
        self,
        dispatcher: CollectingDispatcher,
        tracker: Tracker,
        domain: Dict[Text, Any],
    ) -> List[Dict[Text, Any]]:
        
        intent = tracker.latest_message.get("intent", {})
        intent_name = intent.get("name", "unknown")
        confidence = intent.get("confidence", 0.0)
        entities = {e["entity"]: e["value"] for e in tracker.latest_message.get("entities", [])}
        user_msg = tracker.latest_message.get("text", "")
        
        # Low confidence → skip LLM, return deterministic response
        if confidence < MIN_CONFIDENCE:
            dispatcher.utter_message(
                text="Sorry, I didn't catch that. You can say 'add a Zinger Burger' or 'show menu'."
            )
            return []
        
        cart = get_cart_state(tracker)
        items = list(cart.get("items", []))
        
        # Extract item from entities
        item_name = entities.get("item", "")
        quantity = int(entities.get("quantity", 1))
        
        added_items = []
        if item_name:
            menu_item = find_menu_item(item_name)
            if menu_item:
                # Check if item already in cart
                existing = next((i for i in items if i["name"] == menu_item["name"]), None)
                if existing:
                    existing["quantity"] += quantity
                else:
                    items.append({
                        "id": menu_item["id"],
                        "name": menu_item["name"],
                        "price": menu_item["price"],
                        "quantity": quantity,
                    })
                added_items.append(f"{quantity}x {menu_item['name']}")
        
        # Update cart
        cart["items"] = items
        cart["total"] = calculate_total(items)
        
        # Generate response
        if added_items:
            response = f"Got it! Added {', '.join(added_items)} to your order. Anything else?"
        else:
            response = "I couldn't find that item. Try saying 'add Zinger Burger' or check our menu."
        
        # Optionally call LLM for natural response
        llm_response = call_llm(build_system_prompt(intent_name, confidence, entities, cart, user_msg))
        if llm_response:
            response = llm_response
        
        dispatcher.utter_message(text=response)
        return [SlotSet("cart_state", cart)]


class ActionRemoveFromCart(Action):
    """Remove items from cart with quantity awareness.
    
    - If quantity specified: reduce item qty by that amount
    - If quantity >= current qty: remove item entirely
    - If no quantity specified: remove 1 (not all)
    """
    
    def name(self) -> Text:
        return "action_remove_from_cart"

    def run(
        self,
        dispatcher: CollectingDispatcher,
        tracker: Tracker,
        domain: Dict[Text, Any],
    ) -> List[Dict[Text, Any]]:
        
        intent = tracker.latest_message.get("intent", {})
        confidence = intent.get("confidence", 0.0)
        entities = {e["entity"]: e["value"] for e in tracker.latest_message.get("entities", [])}
        
        if confidence < MIN_CONFIDENCE:
            dispatcher.utter_message(
                text="Sorry, I didn't catch that. You can say 'remove Pepsi' or 'show cart'."
            )
            return []
        
        cart = get_cart_state(tracker)
        items = list(cart.get("items", []))
        
        item_name = entities.get("item", "")
        # Extract quantity - default to 1 if not specified (not remove all!)
        qty_to_remove = 1
        if "quantity" in entities:
            try:
                qty_to_remove = int(entities["quantity"])
            except (ValueError, TypeError):
                qty_to_remove = 1
        
        removed = []
        modified = []
        new_items = []
        
        if item_name:
            item_lower = item_name.lower()
            for item in items:
                if item_lower in item["name"].lower():
                    current_qty = item.get("quantity", 1)
                    if qty_to_remove >= current_qty:
                        # Remove entire item
                        removed.append(f"{current_qty}x {item['name']}")
                    else:
                        # Reduce quantity
                        item["quantity"] = current_qty - qty_to_remove
                        modified.append(f"{qty_to_remove}x {item['name']}")
                        new_items.append(item)
                else:
                    new_items.append(item)
            items = new_items
        
        cart["items"] = items
        cart["total"] = calculate_total(items)
        
        # Build response message
        if removed and modified:
            response = f"Removed {', '.join(removed)} and reduced {', '.join(modified)}. Anything else?"
        elif removed:
            response = f"Removed {', '.join(removed)} from your order. Anything else?"
        elif modified:
            response = f"Reduced {', '.join(modified)} from your order. Anything else?"
        else:
            response = "I couldn't find that item in your cart. Say 'show cart' to see your order."
        
        dispatcher.utter_message(text=response)
        return [SlotSet("cart_state", cart)]


class ActionUpdateItem(Action):
    """Unified action that handles both MODIFY and REPLACE operations.
    
    - REPLACE: When entity roles 'from' and 'to' are present (swap item A with item B)
    - MODIFY: Otherwise, updates quantity/size/modifiers of an existing item
    """
    
    def name(self) -> Text:
        return "action_update_item"

    def run(
        self,
        dispatcher: CollectingDispatcher,
        tracker: Tracker,
        domain: Dict[Text, Any],
    ) -> List[Dict[Text, Any]]:
        
        entities = tracker.latest_message.get("entities", [])
        cart = get_cart_state(tracker)
        items = list(cart.get("items", []))
        
        # Check for replace operation (entity roles from/to)
        from_item = None
        to_item = None
        for e in entities:
            if e.get("role") == "from":
                from_item = e.get("value")
            elif e.get("role") == "to":
                to_item = e.get("value")
        
        # ===== REPLACE OPERATION =====
        if from_item and to_item:
            from_lower = from_item.lower()
            removed_qty = 1
            new_items = []
            found_from = False
            
            for item in items:
                if from_lower in item["name"].lower():
                    removed_qty = item["quantity"]
                    found_from = True
                else:
                    new_items.append(item)
            items = new_items
            
            if found_from:
                # Add new item
                new_menu_item = find_menu_item(to_item)
                if new_menu_item:
                    items.append({
                        "id": new_menu_item["id"],
                        "name": new_menu_item["name"],
                        "price": new_menu_item["price"],
                        "quantity": removed_qty,
                    })
                    response = f"Replaced {from_item} with {to_item}. Anything else?"
                else:
                    response = f"I removed {from_item} but couldn't find {to_item} on our menu."
            else:
                response = f"I couldn't find {from_item} in your cart to replace."
            
            cart["items"] = items
            cart["total"] = calculate_total(items)
            dispatcher.utter_message(text=response)
            return [SlotSet("cart_state", cart)]
        
        # ===== MODIFY OPERATION =====
        # Extract simple entities (no roles) for modification
        entities_dict = {}
        for e in entities:
            if not e.get("role"):  # Only entities without roles
                entities_dict[e["entity"]] = e["value"]
        
        item_name = entities_dict.get("item", "")
        new_quantity = entities_dict.get("quantity")
        new_size = entities_dict.get("size")
        
        modified = False
        modification_msg = ""
        
        if item_name:
            item_lower = item_name.lower()
            for item in items:
                if item_lower in item["name"].lower():
                    if new_quantity:
                        item["quantity"] = max(1, int(new_quantity))
                        modification_msg = f"quantity to {new_quantity}"
                        modified = True
                    if new_size:
                        # Handle size change by finding variant
                        size_item = find_menu_item(f"{new_size} {item_name}")
                        if size_item:
                            item["name"] = size_item["name"]
                            item["price"] = size_item["price"]
                            item["id"] = size_item["id"]
                            if modification_msg:
                                modification_msg += f" and size to {new_size}"
                            else:
                                modification_msg = f"size to {new_size}"
                            modified = True
                    break
        
        cart["items"] = items
        cart["total"] = calculate_total(items)
        
        if modified:
            response = f"Updated {modification_msg}. Anything else?"
        else:
            response = "I couldn't find that item to update. Say 'show cart' to see your order."
        
        dispatcher.utter_message(text=response)
        return [SlotSet("cart_state", cart)]


class ActionClearCart(Action):
    def name(self) -> Text:
        return "action_clear_cart"

    def run(
        self,
        dispatcher: CollectingDispatcher,
        tracker: Tracker,
        domain: Dict[Text, Any],
    ) -> List[Dict[Text, Any]]:
        
        cart = {"items": [], "total": 0.0}
        dispatcher.utter_message(text="Order cleared! Ready to start fresh. What would you like?")
        return [SlotSet("cart_state", cart)]


class ActionShowCart(Action):
    def name(self) -> Text:
        return "action_show_cart"

    def run(
        self,
        dispatcher: CollectingDispatcher,
        tracker: Tracker,
        domain: Dict[Text, Any],
    ) -> List[Dict[Text, Any]]:
        
        cart = get_cart_state(tracker)
        items = cart.get("items", [])
        
        if not items:
            dispatcher.utter_message(text="Your cart is empty! Say 'show menu' to see our options.")
            return []
        
        lines = ["📋 Your order:"]
        for item in items:
            qty = item.get("quantity", 1)
            name = item.get("name", "Unknown")
            price = item.get("price", 0) * qty
            lines.append(f"  • {qty}x {name} — ₹{price:.0f}")
        
        lines.append(f"\n💰 Total: ₹{cart.get('total', 0):.2f}")
        lines.append("\nSay 'confirm order' when ready, or keep adding!")
        
        dispatcher.utter_message(text="\n".join(lines))
        return []


class ActionConfirmOrder(Action):
    def name(self) -> Text:
        return "action_confirm_order"

    def run(
        self,
        dispatcher: CollectingDispatcher,
        tracker: Tracker,
        domain: Dict[Text, Any],
    ) -> List[Dict[Text, Any]]:
        
        cart = get_cart_state(tracker)
        items = cart.get("items", [])
        
        if not items:
            dispatcher.utter_message(text="Your cart is empty! Add some items first.")
            return []
        
        lines = ["🎉 Order confirmed! Here's your receipt:"]
        for item in items:
            qty = item.get("quantity", 1)
            name = item.get("name", "Unknown")
            price = item.get("price", 0) * qty
            lines.append(f"  • {qty}x {name} — ₹{price:.0f}")
        
        lines.append(f"\n💰 Total: ₹{cart.get('total', 0):.2f}")
        lines.append("\nThank you for ordering with QuickServe! 🍗")
        
        dispatcher.utter_message(text="\n".join(lines))
        
        # Clear cart after confirmation
        return [SlotSet("cart_state", {"items": [], "total": 0.0})]


# =============================================================================
# Menu & Info Actions
# =============================================================================

class ActionShowCategoryMenu(Action):
    def name(self) -> Text:
        return "action_show_category_menu"

    def run(
        self,
        dispatcher: CollectingDispatcher,
        tracker: Tracker,
        domain: Dict[Text, Any],
    ) -> List[Dict[Text, Any]]:
        
        category = tracker.get_slot("category") or ""
        category_lower = category.lower().strip()
        
        # Find matching category
        found_category = None
        for cat_name in MENU_DATA.keys():
            if category_lower in cat_name.lower() or cat_name.lower() in category_lower:
                found_category = cat_name
                break
        
        if found_category:
            items = MENU_DATA[found_category]
            lines = [f"📋 {found_category.replace('_', ' ').title()}:"]
            for item in items:
                lines.append(f"  • {item['name']} — ₹{item['price']}")
            lines.append("\nSay 'add [item]' to order!")
            dispatcher.utter_message(text="\n".join(lines))
        else:
            dispatcher.utter_message(
                text=f"I couldn't find '{category}'. Try: chicken, burgers, combos, sides, rice bowls, desserts, beverages."
            )
        
        return []


class ActionShowItemDetails(Action):
    def name(self) -> Text:
        return "action_show_item_details"

    def run(
        self,
        dispatcher: CollectingDispatcher,
        tracker: Tracker,
        domain: Dict[Text, Any],
    ) -> List[Dict[Text, Any]]:
        
        item_names = tracker.get_slot("item") or []
        if isinstance(item_names, str):
            item_names = [item_names]
        
        if not item_names:
            dispatcher.utter_message(text="Which item would you like to know about?")
            return []
        
        item = find_menu_item(item_names[0])
        if item:
            dispatcher.utter_message(
                text=f"🍗 {item['name']} — ₹{item['price']}\nWould you like to add it to your order?"
            )
        else:
            dispatcher.utter_message(text=f"I couldn't find '{item_names[0]}'. Try checking our menu!")
        
        return []


class ActionShowPrice(Action):
    def name(self) -> Text:
        return "action_show_price"

    def run(
        self,
        dispatcher: CollectingDispatcher,
        tracker: Tracker,
        domain: Dict[Text, Any],
    ) -> List[Dict[Text, Any]]:
        
        item_names = tracker.get_slot("item") or []
        if isinstance(item_names, str):
            item_names = [item_names]
        
        if not item_names:
            dispatcher.utter_message(text="Which item's price would you like to know?")
            return []
        
        item = find_menu_item(item_names[0])
        if item:
            dispatcher.utter_message(text=f"The {item['name']} costs ₹{item['price']}. Want to add it?")
        else:
            dispatcher.utter_message(text=f"I couldn't find '{item_names[0]}'. Check our menu!")
        
        return []


class ActionShowRecommendation(Action):
    def name(self) -> Text:
        return "action_show_recommendation"

    def run(
        self,
        dispatcher: CollectingDispatcher,
        tracker: Tracker,
        domain: Dict[Text, Any],
    ) -> List[Dict[Text, Any]]:
        
        recommendations = [
            "🔥 Our bestseller: Double Chicken Zinger (₹219) — double the crunch!",
            "🎉 Value pick: Ultimate Savings Bucket (₹659) — perfect for sharing!",
            "🌶️ Spice lover? Try 6 Pc Peri Peri Chicken (₹549)!",
        ]
        
        import random
        rec = random.choice(recommendations)
        dispatcher.utter_message(text=f"{rec}\n\nWant me to add it to your order?")
        return []


# =============================================================================
# Comparison & Inquiry Actions
# =============================================================================

class ActionCompareItems(Action):
    def name(self) -> Text:
        return "action_compare_items"

    def run(
        self,
        dispatcher: CollectingDispatcher,
        tracker: Tracker,
        domain: Dict[Text, Any],
    ) -> List[Dict[Text, Any]]:
        
        entities = tracker.latest_message.get("entities", [])
        items_to_compare = []
        
        for e in entities:
            if e.get("entity") == "item":
                item = find_menu_item(e.get("value", ""))
                if item:
                    items_to_compare.append(item)
        
        if len(items_to_compare) >= 2:
            item1, item2 = items_to_compare[0], items_to_compare[1]
            diff = item1["price"] - item2["price"]
            
            if diff > 0:
                cheaper = item2["name"]
                dearer = item1["name"]
            else:
                cheaper = item1["name"]
                dearer = item2["name"]
                diff = abs(diff)
            
            response = (
                f"📊 Comparison:\n"
                f"  • {item1['name']} — ₹{item1['price']}\n"
                f"  • {item2['name']} — ₹{item2['price']}\n\n"
                f"The {cheaper} is ₹{diff} cheaper. Both are great choices! Which one would you like?"
            )
        else:
            response = "I need two items to compare. Try 'compare Zinger Burger and Double Zinger'."
        
        dispatcher.utter_message(text=response)
        return []
