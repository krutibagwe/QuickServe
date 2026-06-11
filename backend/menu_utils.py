import re
import logging
from typing import Dict, List

logger = logging.getLogger(__name__)

# =============================================================================
# NOTE: Menu data has been migrated to MongoDB
# Use services.menu_service for menu-related operations:
#   - menu_service.get_full_menu() - Get all menu items
#   - menu_service.detect_items_from_text() - Detect items from user input
#   - menu_service.get_active_promotions() - Get current offers
# =============================================================================

# Keep only constants and utility functions
FINALIZE_ACTIONS = {'complete', 'completed', 'confirm', 'checkout', 'calculate', 'finalize', 'done', 'finish', 'that\'s all', 'thats all'}

def is_greeting_or_test(text: str) -> bool:
    """Check if text is a greeting or test message"""
    text_lower = text.lower().strip()
    
    greetings = [
        'hello', 'hi', 'hey', 'good morning', 'good afternoon', 'good evening',
        'test', 'testing', 'check', 'checking'
    ]
    
    # Exact match or very short text
    if text_lower in greetings or len(text_lower) < 4:
        return True
    
    # Starts with greeting
    for greeting in greetings:
        if text_lower.startswith(greeting + ' ') or text_lower.startswith(greeting):
            return True
    
    return False

def detect_order_modifications(text: str, current_order_items: List[Dict]) -> Dict:
    """
    Detect order modification intents (remove, clear, change quantity)
    Returns: {action, items_to_remove, items_to_modify}
    """
    text_lower = text.lower()
    
    # Check if order is empty
    if not current_order_items:
        logger.info("⚠️ Order is empty, no modifications possible")
        return {
            "action": "none",
            "items_to_remove": [],
            "items_to_modify": [],
            "clear_order": False,
            "debug_info": {"detected_phrases": [], "matched_items": []}
        }
    
    # Patterns for clearing entire order
    clear_patterns = [
        r'\b(clear|cancel|reset|start over|remove everything|delete all)\b',
        r'\b(new order|fresh order|begin again)\b'
    ]
    
    for pattern in clear_patterns:
        if re.search(pattern, text_lower):
            logger.info(f"🗑️ Clear order detected: '{text}'")
            return {
                "action": "clear",
                "items_to_remove": [],
                "items_to_modify": [],
                "clear_order": True,
                "debug_info": {"detected_phrases": [pattern], "matched_items": []}
            }
    
    # Patterns for removing specific items
    remove_patterns = [
        r'\b(remove|delete|take out|cancel|drop)\s+(?:the\s+)?(.+)',
        r'\b(no|don\'t want|cancel)\s+(?:the\s+)?(.+)',
        r'\bwithout\s+(?:the\s+)?(.+)'
    ]
    
    items_to_remove = []
    detected_remove_phrases = []
    
    for pattern in remove_patterns:
        matches = re.finditer(pattern, text_lower)
        for match in matches:
            item_phrase = match.group(2) if match.lastindex >= 2 else match.group(1)
            detected_remove_phrases.append(item_phrase)
            
            # Match against current order items
            for order_item in current_order_items:
                item_name_lower = order_item["name"].lower()
                
                # Check if item name is in the phrase
                if item_name_lower in item_phrase or item_phrase in item_name_lower:
                    if order_item not in items_to_remove:
                        items_to_remove.append(order_item)
                        logger.info(f"🗑️ Remove intent detected: '{order_item['name']}'")
    
    if items_to_remove:
        return {
            "action": "remove",
            "items_to_remove": items_to_remove,
            "items_to_modify": [],
            "clear_order": False,
            "debug_info": {"detected_phrases": detected_remove_phrases, "matched_items": [i["name"] for i in items_to_remove]}
        }
    
    # Patterns for modifying quantities
    modify_patterns = [
        r'\b(change|make it|update)\s+(.+?)\s+to\s+(\d+)',
        r'\b(increase|decrease|add|reduce)\s+(.+?)\s+(by\s+)?(\d+)',
        r'\b(\d+)\s+(.+?)\s+(instead|now)'
    ]
    
    items_to_modify = []
    
    for pattern in modify_patterns:
        matches = re.finditer(pattern, text_lower)
        for match in matches:
            groups = match.groups()
            
            # Extract item name and new quantity
            if 'to' in groups[0]:  # "change X to 3"
                item_phrase = groups[1]
                new_qty = int(groups[2])
            elif 'by' in text_lower:  # "increase X by 2"
                item_phrase = groups[1]
                change = int(groups[3])
                new_qty = change  # Will be calculated based on current qty
            else:
                continue
            
            # Match against current order
            for order_item in current_order_items:
                item_name_lower = order_item["name"].lower()
                
                if item_name_lower in item_phrase or item_phrase in item_name_lower:
                    items_to_modify.append({
                        "item": order_item,
                        "new_quantity": new_qty
                    })
                    logger.info(f"🔢 Modify quantity: '{order_item['name']}' -> {new_qty}")
    
    if items_to_modify:
        return {
            "action": "modify",
            "items_to_remove": [],
            "items_to_modify": items_to_modify,
            "clear_order": False,
            "debug_info": {"detected_phrases": [], "matched_items": [i["item"]["name"] for i in items_to_modify]}
        }
    
    # No modifications detected
    return {
        "action": "none",
        "items_to_remove": [],
        "items_to_modify": [],
        "clear_order": False,
        "debug_info": {"detected_phrases": [], "matched_items": []}
    }

def extract_quantities_from_text(text: str, detected_items: List[Dict]) -> List[Dict]:
    """
    IMPROVED: Extract quantities from text for detected items
    More accurate number detection with context
    """
    text_lower = text.lower()
    
    # Number word mappings
    number_words = {
        'one': 1, 'two': 2, 'three': 3, 'four': 4, 'five': 5,
        'six': 6, 'seven': 7, 'eight': 8, 'nine': 9, 'ten': 10,
        'a': 1, 'an': 1, 'couple': 2, 'few': 3, 'several': 3
    }
    
    items_with_quantities = []
    
    for item in detected_items:
        quantity = 1  # Default
        item_name_lower = item["name"].lower()
        
        # Find item position in text
        item_pos = text_lower.find(item_name_lower)
        
        if item_pos == -1:
            # Try aliases
            for alias in item.get("aliases", []):
                alias_lower = alias.lower()
                item_pos = text_lower.find(alias_lower)
                if item_pos != -1:
                    item_name_lower = alias_lower
                    break
        
        if item_pos != -1:
            # Look for numbers BEFORE the item name (within 20 characters)
            before_text = text_lower[max(0, item_pos - 20):item_pos].strip()
            
            # Check for digit numbers (e.g., "2 burgers")
            digit_match = re.search(r'(\d+)\s*$', before_text)
            if digit_match:
                quantity = int(digit_match.group(1))
                logger.info(f"📊 Quantity detected (digit): {quantity}x {item['name']}")
            else:
                # Check for word numbers (e.g., "two burgers")
                for word, num in number_words.items():
                    pattern = r'\b' + word + r'\s*$'
                    if re.search(pattern, before_text):
                        quantity = num
                        logger.info(f"📊 Quantity detected (word): {quantity}x {item['name']}")
                        break
        
        # Create item with quantity
        item_with_qty = item.copy()
        item_with_qty["quantity"] = quantity
        items_with_quantities.append(item_with_qty)
    
    return items_with_quantities
