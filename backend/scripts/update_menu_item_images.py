"""
Bulk update menu item image URLs in MongoDB from a JSON mapping file.

Usage:
  python scripts/update_menu_item_images.py --mapping scripts/menu_image_map.json
  python scripts/update_menu_item_images.py --mapping scripts/menu_image_map.json --dry-run

Supported mapping formats:
1) Object map by id/canonical_id:
   {
     "21": "https://cdn.example.com/chicken-zinger.jpg",
     "chicken_zinger_burger": "https://cdn.example.com/chicken-zinger.jpg"
   }

2) List of objects:
   [
     {"id": 21, "image_url": "https://cdn.example.com/chicken-zinger.jpg"},
     {"canonical_id": "chicken_zinger_burger", "image_url": "https://cdn.example.com/chicken-zinger.jpg"},
     {"name": "Chicken Zinger Burger", "image_url": "https://cdn.example.com/chicken-zinger.jpg"}
   ]
"""

import argparse
import asyncio
import json
import logging
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Tuple

# Add backend root to sys.path
sys.path.insert(0, str(Path(__file__).parent.parent))

from db.mongodb import mongodb
from services.menu_service import menu_service

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def _extract_url(value: Any) -> str:
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, dict):
        candidate = str(value.get("image_url") or value.get("url") or "").strip()
        return candidate
    return ""


def _query_for_key(key: str) -> Dict[str, Any]:
    cleaned = key.strip()
    id_match = re.fullmatch(r"(?:item_)?(\d+)", cleaned.lower())
    if id_match:
        return {"id": int(id_match.group(1))}
    return {"canonical_id": cleaned}


def _parse_mapping(payload: Any) -> List[Tuple[Dict[str, Any], str]]:
    updates: List[Tuple[Dict[str, Any], str]] = []

    if isinstance(payload, dict):
        for key, value in payload.items():
            image_url = _extract_url(value)
            if not image_url:
                continue
            updates.append((_query_for_key(str(key)), image_url))
        return updates

    if not isinstance(payload, list):
        raise ValueError("Mapping must be a JSON object or array")

    for row in payload:
        if not isinstance(row, dict):
            continue

        image_url = _extract_url(row)
        if not image_url:
            continue

        if row.get("id") is not None:
            try:
                updates.append(({"id": int(row["id"])}, image_url))
                continue
            except Exception:
                pass

        canonical_id = str(row.get("canonical_id") or "").strip()
        if canonical_id:
            updates.append(({"canonical_id": canonical_id}, image_url))
            continue

        name = str(row.get("name") or "").strip()
        if name:
            updates.append(({"name": name}, image_url))

    return updates


async def apply_image_updates(mapping_path: Path, dry_run: bool = False) -> None:
    if not mapping_path.exists():
        raise FileNotFoundError(f"Mapping file not found: {mapping_path}")

    payload = json.loads(mapping_path.read_text(encoding="utf-8"))
    updates = _parse_mapping(payload)

    if not updates:
        logger.warning("No valid image mappings found")
        return

    logger.info("Loaded %s valid image mapping rows", len(updates))

    if dry_run:
        for idx, (query, image_url) in enumerate(updates[:10], start=1):
            logger.info("[dry-run %s] %s -> %s", idx, query, image_url)
        if len(updates) > 10:
            logger.info("... and %s more rows", len(updates) - 10)
        return

    matched = 0
    changed = 0
    missing = 0

    for query, image_url in updates:
        result = await mongodb.db.menu_items.update_one(
            query,
            {
                "$set": {
                    "image_url": image_url,
                    "updated_at": datetime.now(),
                }
            },
        )

        if result.matched_count == 0:
            missing += 1
            logger.warning("No menu item matched query: %s", query)
            continue

        matched += 1
        if result.modified_count > 0:
            changed += 1

    if matched > 0:
        await menu_service.invalidate_cache()

    logger.info("Image update complete")
    logger.info("Matched: %s", matched)
    logger.info("Changed: %s", changed)
    logger.info("Missing: %s", missing)


async def main() -> None:
    parser = argparse.ArgumentParser(description="Bulk update menu item image URLs")
    parser.add_argument(
        "--mapping",
        type=str,
        default=str(Path(__file__).with_name("menu_image_map.json")),
        help="Path to mapping JSON file",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate mapping and preview updates without writing to MongoDB",
    )
    args = parser.parse_args()

    mapping_path = Path(args.mapping)
    if not mapping_path.is_absolute():
        mapping_path = (Path.cwd() / mapping_path).resolve()

    try:
        await mongodb.connect_db()
        await apply_image_updates(mapping_path, dry_run=args.dry_run)
    except Exception as exc:
        logger.error("Failed to update menu images: %s", exc)
        raise
    finally:
        await mongodb.close_db()


if __name__ == "__main__":
    asyncio.run(main())
