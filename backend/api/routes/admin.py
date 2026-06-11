from fastapi import APIRouter, HTTPException, Body
from typing import Optional, List
from pydantic import BaseModel, Field
from datetime import datetime
from db.mongodb import mongodb
from services.menu_service import menu_service
import logging

router = APIRouter(prefix="/admin", tags=["admin"])
logger = logging.getLogger(__name__)

# Pydantic models for validation
class MenuItemCreate(BaseModel):
    id: int
    name: str
    price: float
    description: str
    category: str
    image_url: Optional[str] = None
    popular: bool = False
    spicy: bool = False
    premium: bool = False
    family: bool = False
    sizes: Optional[List[str]] = None
    includes: Optional[List[str]] = None
    available: bool = True
    aliases: Optional[List[str]] = None
    is_temporary: bool = False
    valid_from: Optional[datetime] = None
    valid_until: Optional[datetime] = None

class MenuItemUpdate(BaseModel):
    name: Optional[str] = None
    price: Optional[float] = None
    description: Optional[str] = None
    category: Optional[str] = None
    image_url: Optional[str] = None
    popular: Optional[bool] = None
    available: Optional[bool] = None
    spicy: Optional[bool] = None
    premium: Optional[bool] = None
    aliases: Optional[List[str]] = None

# MENU ITEMS CRUD

@router.get("/menu/items")
async def list_all_menu_items(category: Optional[str] = None, available: Optional[bool] = None):
    """List all menu items with optional filters"""
    try:
        query = {}
        if category:
            query["category"] = category
        if available is not None:
            query["available"] = available
        
        cursor = mongodb.db.menu_items.find(query)
        items = await cursor.to_list(length=None)
        
        for item in items:
            item["_id"] = str(item["_id"])
        
        return {
            "success": True,
            "items": items,
            "count": len(items)
        }
    except Exception as e:
        logger.error(f"Error listing menu items: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@router.post("/menu/items")
async def create_menu_item(item: MenuItemCreate):
    """Create new menu item"""
    try:
        # Check if ID already exists
        existing = await mongodb.db.menu_items.find_one({"id": item.id})
        if existing:
            raise HTTPException(status_code=400, detail="Item ID already exists")
        
        item_dict = item.dict()
        item_dict["search_keywords"] = item.name.lower().split()
        item_dict["created_at"] = datetime.now()
        item_dict["updated_at"] = datetime.now()
        item_dict["availability_schedule"] = {"enabled": False, "time_slots": []}
        
        result = await mongodb.db.menu_items.insert_one(item_dict)
        
        # Invalidate cache
        await menu_service.invalidate_cache()
        
        return {
            "success": True,
            "message": "Menu item created",
            "id": str(result.inserted_id)
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error creating menu item: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@router.put("/menu/items/{item_id}")
async def update_menu_item(item_id: int, updates: MenuItemUpdate):
    """Update menu item"""
    try:
        update_dict = {k: v for k, v in updates.dict().items() if v is not None}
        
        if not update_dict:
            raise HTTPException(status_code=400, detail="No updates provided")
        
        update_dict["updated_at"] = datetime.now()
        
        # Update search keywords if name changed
        if "name" in update_dict:
            update_dict["search_keywords"] = update_dict["name"].lower().split()
        
        result = await mongodb.db.menu_items.update_one(
            {"id": item_id},
            {"$set": update_dict}
        )
        
        if result.matched_count == 0:
            raise HTTPException(status_code=404, detail="Item not found")
        
        # Invalidate cache
        await menu_service.invalidate_cache()
        
        return {
            "success": True,
            "message": "Menu item updated",
            "modified_count": result.modified_count
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@router.delete("/menu/items/{item_id}")
async def delete_menu_item(item_id: int, soft_delete: bool = True):
    """Delete menu item (soft delete by default)"""
    try:
        if soft_delete:
            result = await mongodb.db.menu_items.update_one(
                {"id": item_id},
                {"$set": {"available": False, "updated_at": datetime.now()}}
            )
            if result.matched_count == 0:
                raise HTTPException(status_code=404, detail="Item not found")
        else:
            result = await mongodb.db.menu_items.delete_one({"id": item_id})
            if result.deleted_count == 0:
                raise HTTPException(status_code=404, detail="Item not found")
        
        # Invalidate cache
        await menu_service.invalidate_cache()
        
        return {
            "success": True,
            "message": "Menu item deleted" if not soft_delete else "Menu item marked unavailable"
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@router.post("/menu/cache/refresh")
async def refresh_menu_cache():
    """Manually refresh the menu cache"""
    try:
        await menu_service.invalidate_cache()
        return {
            "success": True,
            "message": "Menu cache refreshed",
            "version": menu_service.get_cache_version()
        }
    except Exception as e:
        logger.error(f"Error refreshing cache: {e}")
        raise HTTPException(status_code=500, detail=str(e))

# PROMOTIONS CRUD

@router.get("/promotions")
async def list_all_promotions(active_only: bool = False):
    """List all promotions"""
    try:
        query = {}
        if active_only:
            query["active"] = True
        
        cursor = mongodb.db.promotions.find(query).sort("priority", -1)
        promotions = await cursor.to_list(length=None)
        
        for promo in promotions:
            promo["_id"] = str(promo["_id"])
        
        return {
            "success": True,
            "promotions": promotions,
            "count": len(promotions)
        }
    except Exception as e:
        logger.error(f"Error listing promotions: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@router.patch("/promotions/{promo_id}/toggle")
async def toggle_promotion(promo_id: str, active: bool):
    """Activate or deactivate a promotion"""
    try:
        from bson import ObjectId
        
        result = await mongodb.db.promotions.update_one(
            {"_id": ObjectId(promo_id)},
            {
                "$set": {
                    "active": active,
                    "updated_at": datetime.now()
                }
            }
        )
        
        if result.matched_count == 0:
            raise HTTPException(status_code=404, detail="Promotion not found")
        
        # Invalidate cache to reload promotions
        await menu_service.invalidate_cache()
        
        return {
            "success": True,
            "message": f"Promotion {'activated' if active else 'deactivated'}"
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error toggling promotion: {e}")
        raise HTTPException(status_code=500, detail=str(e))
