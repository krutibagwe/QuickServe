from motor.motor_asyncio import AsyncIOMotorClient
from pymongo import ASCENDING, DESCENDING, TEXT
from datetime import datetime, timedelta
import os
import logging
from typing import Optional

logger = logging.getLogger(__name__)

class MongoDB:
    client: Optional[AsyncIOMotorClient] = None
    db = None
    
    @classmethod
    async def connect_db(cls):
        """Connect to MongoDB with optimized settings"""
        try:
            mongodb_url = os.getenv("MONGODB_URL", "mongodb://localhost:27017")
            
            # Connection with pooling for low latency
            cls.client = AsyncIOMotorClient(
                mongodb_url,
                maxPoolSize=50,
                minPoolSize=10,
                maxIdleTimeMS=30000,
                serverSelectionTimeoutMS=5000
            )
            
            cls.db = cls.client.quickserve
            
            # Test connection
            await cls.client.admin.command('ping')
            logger.info("✅ Connected to MongoDB with connection pooling")
            
            # Create indexes
            await cls.create_indexes()
            
            # Initialize menu cache
            await cls.initialize_menu_cache()
            
        except Exception as e:
            logger.error(f"❌ MongoDB connection failed: {e}")
            raise
    
    @classmethod
    async def create_indexes(cls):
        """Create all database indexes"""
        try:
            # Menu Items Indexes
            await cls.db.menu_items.create_index([("id", ASCENDING)], unique=True)
            await cls.db.menu_items.create_index([("category", ASCENDING), ("available", ASCENDING)])
            await cls.db.menu_items.create_index([("popular", ASCENDING), ("available", ASCENDING)])
            await cls.db.menu_items.create_index([("is_temporary", ASCENDING), ("valid_until", ASCENDING)])
            await cls.db.menu_items.create_index([
                ("name", TEXT), 
                ("search_keywords", TEXT)
            ], name="text_search_index")
            
            # Promotions Indexes
            await cls.db.promotions.create_index([("type", ASCENDING), ("active", ASCENDING)])
            await cls.db.promotions.create_index([
                ("schedule.valid_from", ASCENDING), 
                ("schedule.valid_until", ASCENDING)
            ])
            await cls.db.promotions.create_index([("upsell_config.trigger_categories", ASCENDING)])
            await cls.db.promotions.create_index([("upsell_config.ai_priority_score", DESCENDING)])
            
            # Sessions Indexes
            await cls.db.sessions.create_index([("session_id", ASCENDING)], unique=True)
            await cls.db.sessions.create_index([("expires_at", ASCENDING)], expireAfterSeconds=0)
            await cls.db.sessions.create_index([("is_active", ASCENDING), ("last_activity", DESCENDING)])
            await cls.db.sessions.create_index([("last_activity", DESCENDING)])
            
            logger.info("✅ Database indexes created successfully")
            
        except Exception as e:
            logger.error(f"❌ Index creation failed: {e}")
            raise
    
    @classmethod
    async def initialize_menu_cache(cls):
        """Initialize menu cache document"""
        try:
            cache = await cls.db.menu_cache.find_one({"_id": "active_menu"})
            if not cache:
                await cls.db.menu_cache.insert_one({
                    "_id": "active_menu",
                    "menu_data": {},
                    "promotions": [],
                    "last_updated": datetime.now(),
                    "version": 1,
                    "scheduled_items": []
                })
                logger.info("✅ Menu cache initialized")
        except Exception as e:
            logger.error(f"❌ Menu cache initialization failed: {e}")
    
    @classmethod
    async def close_db(cls):
        """Close MongoDB connection"""
        if cls.client:
            cls.client.close()
            logger.info("✅ MongoDB connection closed")

# Global instance
mongodb = MongoDB()

# Helper functions for backward compatibility
async def connect_db():
    """Helper function to connect to MongoDB"""
    await mongodb.connect_db()

def get_db():
    """Helper function to get database instance"""
    return mongodb.db

async def create_indexes():
    """Helper function to create indexes"""
    await mongodb.create_indexes()

async def close_db():
    """Helper function to close connection"""
    await mongodb.close_db()
