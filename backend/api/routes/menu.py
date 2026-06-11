from fastapi import APIRouter, HTTPException, Query
from typing import List, Dict, Optional
from services.menu_service import menu_service
import logging

router = APIRouter()
logger = logging.getLogger(__name__)

# DEPRECATED - Replaced with MongoDB
SAMPLE_MENU = {
    "appetizers": [
        {
            "id": "app_001",
            "name": "Buffalo Wings",
            "description": "Spicy chicken wings with blue cheese dip",
            "price": 12.99,
            "category": "appetizers",
            "available": True
        },
        {
            "id": "app_002", 
            "name": "Mozzarella Sticks",
            "description": "Crispy fried mozzarella with marinara sauce",
            "price": 8.99,
            "category": "appetizers",
            "available": True
        }
    ],
    "mains": [
        {
            "id": "main_001",
            "name": "Classic Burger",
            "description": "Beef patty with lettuce, tomato, and cheese",
            "price": 14.99,
            "category": "mains",
            "available": True
        },
        {
            "id": "main_002",
            "name": "Margherita Pizza",
            "description": "Fresh mozzarella, tomato sauce, and basil",
            "price": 16.99,
            "category": "mains",
            "available": True
        }
    ],
    "drinks": [
        {
            "id": "drink_001",
            "name": "Coca Cola",
            "description": "Classic soft drink",
            "price": 2.99,
            "category": "drinks",
            "available": True
        },
        {
            "id": "drink_002",
            "name": "Coffee",
            "description": "Freshly brewed coffee",
            "price": 3.49,
            "category": "drinks",
            "available": True
        }
    ]
}

@router.get("/menu")
async def get_full_menu():
    """Get the complete menu from MongoDB"""
    try:
        menu_data = await menu_service.get_full_menu()
        offers = await menu_service.get_active_promotions()
        
        return {
            "success": True,
            "menu": menu_data,
            "offers": offers,
            "version": menu_service.get_cache_version()
        }
    except Exception as e:
        logger.error(f"Error fetching menu: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@router.get("/menu/{category}")
async def get_menu_by_category(category: str):
    """Get menu items by category from MongoDB"""
    try:
        menu_data = await menu_service.get_full_menu()
        
        if category not in menu_data:
            raise HTTPException(status_code=404, detail="Category not found")
        
        return {
            "success": True,
            "category": category,
            "items": menu_data[category],
            "count": len(menu_data[category])
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error fetching category: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@router.get("/menu/items/{item_id}")
async def get_menu_item(item_id: int):
    """Get specific menu item by ID using O(1) hash map lookup (optimized)"""
    try:
        # Use optimized hash map lookup instead of linear search
        item = menu_service.get_item_by_id(item_id)
        
        if item:
            return {
                "success": True,
                "item": item
            }
        
        raise HTTPException(status_code=404, detail="Menu item not found")
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error fetching item: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@router.get("/menu/search")
async def search_menu(q: str = Query(..., min_length=2)):
    """Search menu items by query using MongoDB text search"""
    try:
        results = await menu_service.search_items_by_query(q)
        
        return {
            "success": True,
            "query": q,
            "results": results,
            "count": len(results)
        }
    except Exception as e:
        logger.error(f"Error searching menu: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@router.get("/promotions")
async def get_promotions(type: Optional[str] = None):
    """Get active promotions"""
    try:
        promotions = await menu_service.get_active_promotions(type)
        
        return {
            "success": True,
            "promotions": promotions,
            "count": len(promotions)
        }
    except Exception as e:
        logger.error(f"Error fetching promotions: {e}")
        raise HTTPException(status_code=500, detail=str(e))