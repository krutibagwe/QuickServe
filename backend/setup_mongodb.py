#!/usr/bin/env python3
"""
Quick setup script for MongoDB migration
Run this after installing MongoDB and updating .env file
"""
import asyncio
import sys
import os

print("=" * 70)
print("QuickServe MongoDB Migration Setup")
print("=" * 70)
print()

# Check if MongoDB URL is configured
if not os.getenv("MONGODB_URL"):
    print("⚠️  MongoDB URL not configured!")
    print()
    print("Please add to your .env file:")
    print("  MONGODB_URL=mongodb://localhost:27017")
    print("  OR")
    print("  MONGODB_URL=mongodb+srv://user:pass@cluster.mongodb.net/quickserve")
    print()
    sys.exit(1)

print("✅ MongoDB URL configured")
print()

# Run migration
print("🚀 Running menu data migration...")
print()

try:
    from scripts.migrate_menu_to_mongodb import main as migrate_main
    asyncio.run(migrate_main())
    
    print()
    print("=" * 70)
    print("✅ Setup Complete!")
    print("=" * 70)
    print()
    print("Next steps:")
    print("  1. Start the server: uvicorn main:app --reload")
    print("  2. Test the API: http://localhost:8000/api/menu")
    print("  3. Read MONGODB_MIGRATION.md for full documentation")
    print()
    print("Happy coding! 🚀")
    print()
    
except Exception as e:
    print()
    print("❌ Migration failed!")
    print(f"Error: {e}")
    print()
    print("Troubleshooting:")
    print("  1. Ensure MongoDB is running")
    print("  2. Check MONGODB_URL in .env")
    print("  3. Read MONGODB_MIGRATION.md for help")
    print()
    sys.exit(1)
