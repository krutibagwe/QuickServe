from typing import Any, List, Dict, Optional
from datetime import datetime, time as dt_time
import logging
from db.mongodb import mongodb
import asyncio
import re

logger = logging.getLogger(__name__)

class MenuService:
    """Service for menu operations with full in-memory caching"""
    
    def __init__(self):
        self._menu_cache: Dict = {}
        self._cache_version: int = 0
        self._cache_lock = asyncio.Lock()
        self._last_cache_update: Optional[datetime] = None
        self._menu_by_id: Dict[int, Dict] = {}  # Hash map index for O(1) lookups
        self._menu_by_name: Dict[str, Dict] = {}
        self._menu_by_alias: Dict[str, Dict] = {}
        self._menu_by_key: Dict[str, Dict] = {}

    @staticmethod
    def _canonicalize_item_key(raw: str) -> str:
        """Normalize user/entity text to a stable lookup key."""
        normalized = (raw or "").strip().lower().replace("&", " ")
        normalized = re.sub(r"[^a-z0-9]+", "_", normalized)
        normalized = re.sub(r"_+", "_", normalized).strip("_")
        return normalized
    
    async def load_menu_to_cache(self, force_reload: bool = False):
        """Load entire menu into memory (called on startup or update)"""
        if self._menu_cache and not force_reload:
            logger.info("📦 Menu already cached, skipping reload")
            return
        
        async with self._cache_lock:
            try:
                logger.info("🔄 Loading menu into memory cache...")
                
                # Get current time for availability checks
                now = datetime.now()
                current_day = now.strftime("%A").lower()
                current_time = now.time()
                
                # Fetch all items from MongoDB
                cursor = mongodb.db.menu_items.find({})
                all_items = await cursor.to_list(length=None)
                
                # Filter and categorize available items
                menu_data = {}
                available_count = 0
                
                for item in all_items:
                    # Check basic availability
                    if not item.get("available", True):
                        continue
                    
                    # Check temporary item validity
                    if item.get("is_temporary", False):
                        valid_from = item.get("valid_from")
                        valid_until = item.get("valid_until")
                        
                        if valid_from and now < valid_from:
                            continue
                        if valid_until and now > valid_until:
                            continue
                    
                    # Check time-based schedule
                    if item.get("availability_schedule", {}).get("enabled", False):
                        if not self._check_schedule_availability(
                            item["availability_schedule"], 
                            current_day, 
                            current_time
                        ):
                            continue
                    
                    # Add to categorized menu
                    category = item.get("category", "other")
                    if category not in menu_data:
                        menu_data[category] = []
                    
                    # Convert ObjectId to string
                    item["_id"] = str(item["_id"])
                    menu_data[category].append(item)
                    available_count += 1
                
                # Load active promotions
                promotions = await self._load_active_promotions()
                
                # Create flat items list
                flat_items = [item for cat in menu_data.values() for item in cat]

                # Build deterministic lookup indexes used by NLU entity resolution.
                self._rebuild_lookup_maps(flat_items)
                
                # Update cache
                self._menu_cache = {
                    "menu": menu_data,
                    "promotions": promotions,
                    "flat_items": flat_items,
                    "version": self._cache_version + 1,
                    "cached_at": datetime.now()
                }
                
                self._cache_version += 1
                self._last_cache_update = datetime.now()
                
                logger.info(f"✅ Menu cached: {available_count} items, {len(menu_data)} categories, Version: {self._cache_version}")
                
                # Update MongoDB cache document
                await mongodb.db.menu_cache.update_one(
                    {"_id": "active_menu"},
                    {
                        "$set": {
                            "menu_data": menu_data,
                            "promotions": promotions,
                            "last_updated": datetime.now(),
                            "version": self._cache_version
                        }
                    },
                    upsert=True
                )
                
            except Exception as e:
                logger.error(f"❌ Error loading menu cache: {e}")
                raise
    
    def _check_schedule_availability(
        self, 
        schedule: Dict, 
        current_day: str, 
        current_time: dt_time
    ) -> bool:
        """Check if item is available based on schedule"""
        time_slots = schedule.get("time_slots", [])
        
        for slot in time_slots:
            # Check day of week
            if current_day not in [d.lower() for d in slot.get("day_of_week", [])]:
                continue
            
            # Check time range
            start_time = dt_time.fromisoformat(slot.get("start_time", "00:00"))
            end_time = dt_time.fromisoformat(slot.get("end_time", "23:59"))
            
            if start_time <= current_time <= end_time:
                return slot.get("available", True)
        
        return False
    
    async def _load_active_promotions(self) -> List[Dict]:
        """Load active promotions based on schedule"""
        try:
            now = datetime.now()
            current_day = now.strftime("%A").lower()
            current_time = now.time()
            
            cursor = mongodb.db.promotions.find({
                "active": True,
                "$or": [
                    {"schedule.enabled": False},
                    {
                        "schedule.enabled": True,
                        "schedule.valid_from": {"$lte": now},
                        "schedule.valid_until": {"$gte": now}
                    }
                ]
            }).sort("priority", -1)
            
            all_promos = await cursor.to_list(length=None)
            active_promos = []
            
            for promo in all_promos:
                # Check schedule details
                schedule = promo.get("schedule", {})
                if schedule.get("enabled", False):
                    # Check day
                    active_days = schedule.get("active_days", [])
                    if active_days and current_day not in [d.lower() for d in active_days]:
                        continue
                    
                    # Check time
                    hours = schedule.get("active_hours", {})
                    if hours:
                        start = dt_time.fromisoformat(hours.get("start", "00:00"))
                        end = dt_time.fromisoformat(hours.get("end", "23:59"))
                        if not (start <= current_time <= end):
                            continue
                
                promo["_id"] = str(promo["_id"])
                active_promos.append(promo)
            
            logger.info(f"✅ Loaded {len(active_promos)} active promotions")
            return active_promos
            
        except Exception as e:
            logger.error(f"❌ Error loading promotions: {e}")
            return []

    def _rebuild_lookup_maps(self, flat_items: List[Dict]) -> None:
        self._menu_by_id = {}
        self._menu_by_name = {}
        self._menu_by_alias = {}
        self._menu_by_key = {}

        for item in flat_items:
            item_id = item.get("id")
            parsed_id: Optional[int] = None
            try:
                parsed_id = int(item_id)
                self._menu_by_id[parsed_id] = item
                self._menu_by_key[str(parsed_id)] = item
                self._menu_by_key[f"item_{parsed_id}"] = item
            except Exception:
                parsed_id = None

            name = str(item.get("name") or "").strip()
            if name:
                lower_name = name.lower()
                self._menu_by_name[lower_name] = item

                canonical_id = str(item.get("canonical_id") or "").strip()
                if not canonical_id:
                    canonical_id = self._canonicalize_item_key(name)
                    if canonical_id:
                        item["canonical_id"] = canonical_id

                if canonical_id:
                    self._menu_by_key[canonical_id.lower()] = item

            for alias in item.get("aliases", []) or []:
                alias_text = str(alias).strip()
                if not alias_text:
                    continue
                alias_lower = alias_text.lower()
                self._menu_by_alias.setdefault(alias_lower, item)

                alias_key = self._canonicalize_item_key(alias_text)
                if alias_key and alias_key not in self._menu_by_key:
                    self._menu_by_key[alias_key] = item
    
    async def get_full_menu(self) -> Dict:
        """Get cached menu (ultra-fast)"""
        if not self._menu_cache:
            await self.load_menu_to_cache()
        
        return self._menu_cache.get("menu", {})
    
    async def get_menu_items_flat(self) -> List[Dict]:
        """Get flat list of all menu items (ultra-fast)"""
        if not self._menu_cache:
            await self.load_menu_to_cache()
        
        return self._menu_cache.get("flat_items", [])
    
    async def get_active_promotions(self, promo_type: Optional[str] = None) -> List[Dict]:
        """Get cached promotions"""
        if not self._menu_cache:
            await self.load_menu_to_cache()
        
        promotions = self._menu_cache.get("promotions", [])
        
        if promo_type:
            return [p for p in promotions if p.get("type") == promo_type]
        
        return promotions
    
    def get_item_by_id(self, item_id: Any) -> Optional[Dict]:
        """Get menu item by ID using O(1) hash map lookup (ultra-fast)."""
        try:
            parsed_id = int(item_id)
        except Exception:
            return None
        return self._menu_by_id.get(parsed_id)

    def resolve_item_from_nlu_value(self, raw_value: Any) -> Optional[Dict]:
        """
        Resolve an NLU entity value directly to a single menu item without fuzzy matching.

        Supported inputs:
        - numeric menu id (e.g. 21, "21", "item_21")
        - canonical id (e.g. "chicken_zinger_burger")
        - exact name (e.g. "Chicken Zinger Burger")
        - exact alias (e.g. "zinger", "7up")
        - phrases like "10 piece hot and crispy chicken" (extracts number and item)
        """
        if raw_value is None:
            return None

        if isinstance(raw_value, dict):
            if "id" in raw_value:
                resolved = self.get_item_by_id(raw_value.get("id"))
                if resolved:
                    return resolved
            raw_value = raw_value.get("value") or raw_value.get("name")

        if isinstance(raw_value, (int, float)):
            return self.get_item_by_id(raw_value)

        text = str(raw_value).strip()
        if not text:
            return None

        id_match = re.match(r"^(?:item_)?(\d+)$", text.strip().lower())
        if id_match:
            by_id = self.get_item_by_id(id_match.group(1))
            if by_id:
                return by_id

        lowered = text.lower()
        if lowered in self._menu_by_name:
            return self._menu_by_name[lowered]

        if lowered in self._menu_by_alias:
            return self._menu_by_alias[lowered]

        key = self._canonicalize_item_key(text)
        if key and key in self._menu_by_key:
            return self._menu_by_key[key]

        # ── Singular/Plural normalization ──
        # Try adding/removing 's' at the end to handle "Chicken Strip" → "Chicken Strips"
        singular_plural_variants = []
        if lowered.endswith('s') and len(lowered) > 2:
            singular_plural_variants.append(lowered[:-1])  # Remove trailing 's'
        if not lowered.endswith('s'):
            singular_plural_variants.append(lowered + 's')  # Add trailing 's'
        # Handle 'es' ending (e.g., "glasses" → "glass")
        if lowered.endswith('es') and len(lowered) > 3:
            singular_plural_variants.append(lowered[:-2])
        
        for variant in singular_plural_variants:
            if variant in self._menu_by_name:
                return self._menu_by_name[variant]
            if variant in self._menu_by_alias:
                return self._menu_by_alias[variant]
            variant_key = self._canonicalize_item_key(variant)
            if variant_key and variant_key in self._menu_by_key:
                return self._menu_by_key[variant_key]

        # ── Fuzzy fallback: Handle phrases like "10 piece hot and crispy chicken" ──
        # Extract leading number + "piece/pc" pattern and search for matching item
        piece_pattern = re.match(r'^(\d+)\s*(?:piece|pc)?\s+(.+)', lowered, re.IGNORECASE)
        if piece_pattern:
            quantity = piece_pattern.group(1)
            item_part = piece_pattern.group(2).strip()
            
            # Try to find item matching "{quantity} pc {item_part}" pattern
            search_variants = [
                f"{quantity} pc {item_part}",
                f"{quantity}pc {item_part}",
                f"{quantity} piece {item_part}",
            ]
            
            for variant in search_variants:
                variant_key = self._canonicalize_item_key(variant)
                if variant_key in self._menu_by_key:
                    return self._menu_by_key[variant_key]
                if variant.lower() in self._menu_by_name:
                    return self._menu_by_name[variant.lower()]
                if variant.lower() in self._menu_by_alias:
                    return self._menu_by_alias[variant.lower()]
            
            # Try alias match with item part (e.g., "hot and crispy chicken")
            item_key = self._canonicalize_item_key(item_part)
            for alias, item in self._menu_by_alias.items():
                alias_key = self._canonicalize_item_key(alias)
                if alias_key == item_key or item_part.lower() in alias:
                    # Found a partial match - check if the item has the right quantity variant
                    item_name_lower = str(item.get("name", "")).lower()
                    if f"{quantity} pc" in item_name_lower or f"{quantity}pc" in item_name_lower:
                        return item
            
            # Last resort: search all items for matching quantity prefix
            for item in self._menu_cache.get("flat_items", []):
                item_name_lower = str(item.get("name", "")).lower()
                # Check if item contains the quantity and item type
                if (f"{quantity} pc" in item_name_lower and 
                    any(word in item_name_lower for word in item_part.split()[:2])):
                    return item

        return None
    
    async def get_ai_upsell_suggestions(
        self, 
        order_items: List[Dict], 
        order_value: float
    ) -> List[Dict]:
        """Get AI-driven upsell suggestions"""
        try:
            upsells = await self.get_active_promotions("upsell")
            
            # Score each upsell
            scored_upsells = []
            
            for upsell in upsells:
                config = upsell.get("upsell_config", {})
                score = config.get("ai_priority_score", 0)
                
                # Increase score based on trigger match
                categories = set(item.get("category") for item in order_items)
                item_ids = [item.get("id") for item in order_items]
                
                trigger_cats = config.get("trigger_categories", [])
                trigger_items = config.get("trigger_items", [])
                
                if any(cat in trigger_cats for cat in categories):
                    score += 20
                
                if any(item_id in trigger_items for item_id in item_ids):
                    score += 30
                
                # Check order value threshold
                min_value = config.get("min_order_value", 0)
                if order_value >= min_value:
                    score += 10
                
                if score > 0:
                    upsell["calculated_score"] = score
                    scored_upsells.append(upsell)
            
            # Sort by score and return top 3
            scored_upsells.sort(key=lambda x: x["calculated_score"], reverse=True)
            
            return scored_upsells[:3]
            
        except Exception as e:
            logger.error(f"❌ Error getting AI upsells: {e}")
            return []
    
    async def detect_items_from_text(self, text: str) -> List[Dict]:
        """
        Backwards-compatible wrapper used by legacy routes.
        Uses deterministic lookup only (no fuzzy second-pass matching).
        """
        if not text:
            return []

        if not self._menu_cache:
            await self.load_menu_to_cache()

        resolved = self.resolve_item_from_nlu_value(text)
        if resolved:
            logger.info("🎯 Deterministic menu resolve: '%s' -> '%s'", text, resolved.get("name"))
            return [resolved]

        logger.info("❌ No deterministic menu match for: '%s'", text)
        return []

    async def search_items_by_query(self, query: str, limit: int = 20) -> List[Dict]:
        """Loose text search for menu browsing endpoints (not used by NLU order logic)."""
        if not query:
            return []

        if not self._menu_cache:
            await self.load_menu_to_cache()

        query_lower = query.strip().lower()
        if not query_lower:
            return []

        results: List[Dict] = []
        seen_ids = set()

        for item in self._menu_cache.get("flat_items", []):
            item_id = item.get("id")
            if item_id in seen_ids:
                continue

            name = str(item.get("name") or "").lower()
            aliases = [str(alias).lower() for alias in item.get("aliases", []) or []]

            if (
                query_lower in name
                or any(query_lower in alias for alias in aliases)
                or all(token in name for token in query_lower.split())
            ):
                results.append(item)
                seen_ids.add(item_id)

            if len(results) >= max(1, limit):
                break

        return results
    
    async def invalidate_cache(self):
        """Invalidate cache and reload (admin updates menu)"""
        logger.info("🔄 Cache invalidated, reloading menu...")
        await self.load_menu_to_cache(force_reload=True)
    
    def get_cache_version(self) -> int:
        """Get current cache version"""
        return self._cache_version

# Global instance
menu_service = MenuService()