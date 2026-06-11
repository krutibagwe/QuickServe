"""
Migration script to populate MongoDB with menu data
Run this once to migrate hardcoded data to MongoDB
"""
import asyncio
import sys
import os
from pathlib import Path

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))

import logging
from datetime import datetime, timedelta
import re
from db.mongodb import mongodb

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def to_canonical_item_id(name: str) -> str:
    normalized = (name or "").strip().lower().replace("&", " ")
    normalized = re.sub(r"[^a-z0-9]+", "_", normalized)
    return re.sub(r"_+", "_", normalized).strip("_")


def infer_default_image_url(canonical_id: str) -> str:
    """
    Build a deterministic image path so frontend can display item photos.
    Override base with MENU_IMAGE_BASE_URL, e.g. https://cdn.example.com/menu.
    """
    image_base = os.getenv("MENU_IMAGE_BASE_URL", "/menu-images").rstrip("/")
    return f"{image_base}/{canonical_id}.jpg"

# EMBEDDED MENU DATA (to avoid circular imports)
MENU_DATA = {
    "chicken": [
        {"id": 1, "name": "2 Pc Hot & Crispy Chicken", "price": 179, "description": "Two pieces of signature Hot & Crispy chicken.", "category": "chicken", "popular": True},
        {"id": 2, "name": "4 Pc Hot & Crispy Chicken", "price": 349, "description": "Four pieces of signature Hot & Crispy chicken.", "category": "chicken", "family": True},
        {"id": 3, "name": "6 Pc Hot & Crispy Chicken", "price": 499, "description": "Six pieces of signature Hot & Crispy chicken.", "category": "chicken", "family": True, "popular": True},
        {"id": 4, "name": "8 Pc Hot & Crispy Chicken", "price": 649, "description": "Eight pieces of signature Hot & Crispy chicken.", "category": "chicken", "family": True},
        {"id": 5, "name": "10 Pc Hot & Crispy Chicken", "price": 799, "description": "Ten pieces of signature Hot & Crispy chicken.", "category": "chicken", "family": True},
        {"id": 6, "name": "12 Pc Hot & Crispy Chicken", "price": 899, "description": "Twelve pieces of signature Hot & Crispy chicken.", "category": "chicken", "family": True},
        {"id": 7, "name": "6 Pc Peri Peri Chicken", "price": 549, "description": "Six pieces of fiery Peri Peri chicken.", "category": "chicken", "spicy": True, "family": True},
        {"id": 8, "name": "8 Pc Peri Peri Chicken", "price": 699, "description": "Eight pieces of fiery Peri Peri chicken.", "category": "chicken", "spicy": True, "family": True},
        {"id": 9, "name": "Regular Chicken Popcorn", "price": 129, "description": "Bite-sized pieces of tender chicken.", "category": "chicken", "popular": True},
        {"id": 10, "name": "Large Chicken Popcorn", "price": 179, "description": "A larger portion of bite-sized tender chicken.", "category": "chicken"},
        {"id": 11, "name": "Chicken Strips", "price": 169, "description": "Tender, juicy, and crispy chicken strips.", "category": "chicken"},
        {"id": 12, "name": "Hot Wings", "price": 169, "description": "Spicy and crispy chicken wings.", "category": "chicken", "spicy": True, "popular": True},
    ],
    "burgers": [
        {"id": 20, "name": "Veg Zinger Burger", "price": 139, "description": "A crispy veg patty with a zesty sauce.", "category": "burgers", "vegetarian": True},
        {"id": 21, "name": "Chicken Zinger Burger", "price": 169, "description": "Signature spicy chicken fillet with lettuce and mayo.", "category": "burgers", "popular": True, "spicy": True},
        {"id": 22, "name": "Double Chicken Zinger", "price": 219, "description": "Two spicy chicken fillets for double the fun.", "category": "burgers", "premium": True, "spicy": True},
        {"id": 23, "name": "Tandoori Zinger Burger", "price": 189, "description": "A zinger with a tandoori twist.", "category": "burgers", "spicy": True},
        {"id": 24, "name": "Classic Chicken Burger", "price": 149, "description": "A simple and classic crispy chicken burger.", "category": "burgers"},
        {"id": 25, "name": "Zinger Pro Burger", "price": 229, "description": "The ultimate zinger experience.", "category": "burgers", "premium": True, "spicy": True},
        {"id": 26, "name": "Classic Zinger Burger", "price": 189, "description": "The classic zinger experience.", "category": "burgers", "spicy": True},
    ],
    "combos": [
        {"id": 30, "name": "Ultimate Savings Bucket", "price": 659, "description": "A bucket full of savings and chicken.", "category": "combos", "family": True, "popular": True},
        {"id": 31, "name": "All-in-One Bucket", "price": 519, "description": "A complete meal in a bucket.", "category": "combos", "family": True},
        {"id": 32, "name": "10 Pc Strips Bucket", "price": 469, "description": "Ten crispy chicken strips in a bucket.", "category": "combos", "family": True},
        {"id": 33, "name": "Zinger Burger Box", "price": 299, "description": "A meal box with a Zinger Burger and sides.", "category": "combos", "popular": True},
        {"id": 34, "name": "Veg Zinger Box", "price": 279, "description": "A meal box with a Veg Zinger and sides.", "category": "combos", "vegetarian": True},
        {"id": 35, "name": "Chicken Meal Box", "price": 349, "description": "A complete chicken meal in a box.", "category": "combos"},
        {"id": 36, "name": "Popcorn Chicken Box", "price": 329, "description": "A meal box with Popcorn Chicken and sides.", "category": "combos"},
    ],
    "sides": [
        {"id": 40, "name": "Veg Strips", "price": 119, "description": "Crispy vegetarian strips.", "category": "sides", "vegetarian": True},
        {"id": 41, "name": "French Fries", "price": 109, "description": "Classic golden french fries.", "category": "sides", "popular": True},
        {"id": 42, "name": "Large Fries", "price": 129, "description": "A larger portion of french fries.", "category": "sides"},
        {"id": 43, "name": "Peri Peri Fries", "price": 139, "description": "Fries with a spicy peri peri seasoning.", "category": "sides", "spicy": True},
        {"id": 44, "name": "Cheese Fries", "price": 149, "description": "Fries topped with cheese.", "category": "sides"},
    ],
    "rice_bowls": [
        {"id": 50, "name": "Veg Rice Bowl", "price": 149, "description": "A wholesome vegetarian rice bowl.", "category": "rice_bowls", "vegetarian": True},
        {"id": 51, "name": "Chicken Rice Bowl", "price": 179, "description": "A delicious rice bowl with chicken.", "category": "rice_bowls"},
        {"id": 52, "name": "Popcorn Chicken Rice Bowl", "price": 189, "description": "Rice bowl topped with popcorn chicken.", "category": "rice_bowls", "popular": True},
    ],
    "desserts": [
        {"id": 60, "name": "Chocolate Lava Cake", "price": 99, "description": "Warm chocolate cake with a molten center.", "category": "desserts", "popular": True},
        {"id": 61, "name": "Chocolate Sundae", "price": 99, "description": "A classic chocolate sundae.", "category": "desserts"},
        {"id": 62, "name": "Soft Serve Ice Cream", "price": 59, "description": "A refreshing soft serve ice cream.", "category": "desserts"},
    ],
    "beverages": [
        {"id": 70, "name": "Pepsi", "price": 60, "description": "Regular size", "category": "beverages"},
        {"id": 71, "name": "Mirinda", "price": 60, "description": "Regular size", "category": "beverages"},
        {"id": 72, "name": "7Up", "price": 60, "description": "Regular size", "category": "beverages"},
        {"id": 73, "name": "Mountain Dew", "price": 60, "description": "Regular size", "category": "beverages"},
    ]
}

CURRENT_OFFERS = {
    "daily_special": {
        "name": "Zinger Burger Wednesday",
        "description": "Get a Chicken Zinger Burger for just ₹149!"
    },
    "combo_deals": [
        {
            "name": "Zinger Box Deal",
            "description": "Zinger Burger + Fries + Pepsi",
            "original_price": 338,
            "offer_price": 299,
            "savings": 39
        },
        {
            "name": "Family Feast",
            "description": "4 Pc Hot & Crispy + 4 Pc Hot Wings + 2 Large Fries",
            "original_price": 746,
            "offer_price": 659,
            "savings": 87
        }
    ],
    "upsells": [
        {
            "trigger": "burgers",
            "suggestion": "Would you like to add fries and a Pepsi for just ₹130?",
            "additional_cost": 130
        },
        {
            "trigger": "chicken",
            "suggestion": "Add a Pepsi for only ₹60?",
            "additional_cost": 60
        }
    ]
}

async def migrate_menu_items():
    """Migrate menu items to MongoDB"""
    try:
        logger.info("🚀 Starting menu items migration...")
        
        # Clear existing data
        await mongodb.db.menu_items.delete_many({})
        
        items_to_insert = []
        
        for category, items in MENU_DATA.items():
            for item in items:
                # Add search optimization fields
                item["search_keywords"] = item["name"].lower().split()
                item["available"] = True
                canonical_id = to_canonical_item_id(item["name"])
                item["canonical_id"] = canonical_id
                item["image_url"] = item.get("image_url") or infer_default_image_url(canonical_id)
                item["created_at"] = datetime.now()
                item["updated_at"] = datetime.now()
                
                # Add default schedule (disabled)
                item["availability_schedule"] = {
                    "enabled": False,
                    "time_slots": []
                }
                
                # Not a temporary item by default
                item["is_temporary"] = False
                
                # Add common aliases for better voice matching
                aliases = []
                name_lower = item["name"].lower()
                
                # Hot & Crispy Chicken - comprehensive aliases for voice recognition
                if "hot & crispy" in name_lower or "hot and crispy" in name_lower:
                    # Extract piece count (e.g., "2 Pc", "10 Pc")
                    piece_match = re.search(r'(\d+)\s*pc', name_lower, re.IGNORECASE)
                    if piece_match:
                        num = piece_match.group(1)
                        aliases = [
                            f"{num} piece hot crispy chicken",
                            f"{num} piece hot and crispy chicken",
                            f"{num} piece hot and crispy",
                            f"{num} piece hot crispy",
                            f"{num} pc hot and crispy chicken",
                            f"{num} pc hot crispy chicken",
                            f"{num} pc hot crispy",
                            f"{num} hot crispy",
                            f"{num} hot and crispy",
                            "hot crispy chicken",
                            "hot and crispy chicken",
                            "hot crispy",
                            "hot and crispy",
                        ]
                    else:
                        aliases = ["hot crispy chicken", "hot and crispy chicken", "hot crispy", "hot and crispy"]
                
                # Peri Peri Chicken - comprehensive aliases
                elif "peri peri" in name_lower:
                    piece_match = re.search(r'(\d+)\s*pc', name_lower, re.IGNORECASE)
                    if piece_match:
                        num = piece_match.group(1)
                        aliases = [
                            f"{num} piece peri peri chicken",
                            f"{num} piece peri peri",
                            f"{num} pc peri peri chicken",
                            f"{num} pc peri peri",
                            f"{num} peri peri",
                            f"{num} peri peri chicken",
                            "peri peri chicken",
                            "peri peri",
                        ]
                    else:
                        aliases = ["peri peri chicken", "peri peri"]
                
                elif "zinger" in name_lower:
                    aliases = ["zingar", "singer", "zinger"]
                    if "chicken zinger" in name_lower:
                        aliases.extend(["chicken zinger burger", "zinger burger", "chicken zinger"])
                    if "veg zinger" in name_lower:
                        aliases.extend(["veg zinger burger", "vegetarian zinger"])
                    if "double" in name_lower:
                        aliases.extend(["double zinger", "double chicken zinger"])
                    if "tandoori" in name_lower:
                        aliases.extend(["tandoori burger", "tandoori zinger burger"])
                
                elif "chicken tender" in name_lower or "chicken strips" in name_lower:
                    aliases = ["chicken tenders", "chicken tender", "denders", "tender", "tenders",
                               "chicken strips", "chicken strip", "strips", "strip"]
                elif "popcorn chicken" in name_lower:
                    aliases = ["pop corn chicken", "popcorn", "popcorn chicken", "chicken popcorn",
                               "pop corn", "popcorns"]
                elif "hot wings" in name_lower:
                    aliases = ["hot wing", "hotwings", "wings", "hot wings", "wing", "hotwing"]
                elif "original recipe" in name_lower:
                    aliases = ["original chicken", "regular chicken", "original"]
                elif "cola" in name_lower or "coke" in name_lower:
                    aliases = ["coke", "coca-cola", "cola", "colas"]
                elif "mountain dew" in name_lower:
                    aliases = ["mountain do", "mtn dew", "dew", "mountain dews", "dews", "mountaindew"]
                elif "pepsi" in name_lower:
                    aliases = ["pepsy", "pepsie", "pepsis"]
                elif "7up" in name_lower or "7 up" in name_lower:
                    aliases = ["7 up", "seven up", "sevenup"]
                elif "mirinda" in name_lower:
                    aliases = ["miranda", "mirinda orange"]
                elif "tower" in name_lower:
                    aliases = ["tower burger", "double burger"]
                elif "fries" in name_lower:
                    aliases = ["french fries", "chips"]
                    if "cheese" in name_lower:
                        aliases.extend(["cheese fries", "cheesy fries"])
                    if "large" in name_lower:
                        aliases.extend(["large fries", "big fries"])
                elif "chocolate lava" in name_lower:
                    aliases = ["lava cake", "chocolate cake", "lava"]
                elif "chocolate sundae" in name_lower:
                    aliases = ["sundae", "chocolate ice cream"]
                elif "soft serve" in name_lower:
                    aliases = ["ice cream", "soft serve ice cream"]
                
                item["aliases"] = aliases
                
                items_to_insert.append(item)
        
        result = await mongodb.db.menu_items.insert_many(items_to_insert)
        logger.info(f"✅ Inserted {len(result.inserted_ids)} menu items")
        
        return len(result.inserted_ids)
        
    except Exception as e:
        logger.error(f"❌ Menu items migration failed: {e}")
        raise

async def migrate_promotions():
    """Migrate promotions to MongoDB"""
    try:
        logger.info("🚀 Starting promotions migration...")
        
        await mongodb.db.promotions.delete_many({})
        
        promotions = []
        
        # Daily special
        daily_special = CURRENT_OFFERS.get("daily_special", {})
        if daily_special:
            promotions.append({
                "type": "daily_special",
                "name": daily_special.get("name", "Special Offer"),
                "description": daily_special.get("description", ""),
                "discount_percentage": 33,
                "active": True,
                "schedule": {
                    "enabled": False,
                    "valid_from": datetime.now(),
                    "valid_until": datetime.now() + timedelta(days=1),
                    "active_days": [],
                    "active_hours": {},
                    "recurring": False
                },
                "priority": 10,
                "created_at": datetime.now(),
                "updated_at": datetime.now()
            })
        
        # Combo deals
        for combo in CURRENT_OFFERS.get("combo_deals", []):
            promotions.append({
                "type": "combo_deal",
                "name": combo["name"],
                "description": combo["description"],
                "original_price": combo["original_price"],
                "offer_price": combo["offer_price"],
                "savings": combo["savings"],
                "active": True,
                "schedule": {
                    "enabled": False,
                    "valid_from": datetime.now(),
                    "valid_until": datetime.now() + timedelta(days=30),
                    "active_days": [],
                    "active_hours": {},
                    "recurring": False
                },
                "priority": 5,
                "created_at": datetime.now(),
                "updated_at": datetime.now()
            })
        
        # Upsells
        for upsell in CURRENT_OFFERS.get("upsells", []):
            promotions.append({
                "type": "upsell",
                "name": f"Upsell for {upsell['trigger']}",
                "description": upsell["suggestion"],
                "upsell_config": {
                    "trigger_type": "category",
                    "trigger_categories": [upsell["trigger"]],
                    "trigger_items": [],
                    "min_order_value": 0,
                    "suggested_items": [],
                    "additional_cost": upsell["additional_cost"],
                    "ai_priority_score": 50
                },
                "active": True,
                "schedule": {
                    "enabled": False,
                    "valid_from": datetime.now(),
                    "valid_until": datetime.now() + timedelta(days=365),
                    "active_days": [],
                    "active_hours": {},
                    "recurring": True
                },
                "priority": 3,
                "created_at": datetime.now(),
                "updated_at": datetime.now()
            })
        
        if promotions:
            result = await mongodb.db.promotions.insert_many(promotions)
            logger.info(f"✅ Inserted {len(result.inserted_ids)} promotions")
            return len(result.inserted_ids)
        else:
            logger.info("⚠️ No promotions to migrate")
            return 0
        
    except Exception as e:
        logger.error(f"❌ Promotions migration failed: {e}")
        raise

async def main():
    """Run migration"""
    try:
        logger.info("=" * 60)
        logger.info("🚀 Starting MongoDB Menu Migration")
        logger.info("=" * 60)
        
        # Connect to MongoDB
        await mongodb.connect_db()
        
        # Migrate menu items
        items_count = await migrate_menu_items()
        
        # Migrate promotions
        promos_count = await migrate_promotions()
        
        logger.info("=" * 60)
        logger.info(f"🎉 Migration completed successfully!")
        logger.info(f"   📝 Menu items: {items_count}")
        logger.info(f"   🎁 Promotions: {promos_count}")
        logger.info("=" * 60)
        logger.info("✅ You can now start using the MongoDB-based menu system")
        logger.info("💡 Run: python main_demo.py")
        logger.info("💡 Open MongoDB Compass to view the data")
        
    except Exception as e:
        logger.error(f"❌ Migration failed: {e}")
        logger.error(f"Make sure MongoDB is running on localhost:27017")
        sys.exit(1)
    finally:
        await mongodb.close_db()

if __name__ == "__main__":
    asyncio.run(main())
