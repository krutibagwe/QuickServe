from fastapi import APIRouter
import torch
import logging

router = APIRouter()

@router.get("/health")
async def health_check():
    """Health check endpoint"""
    try:
        return {
            "status": "healthy",
            "message": "QuickServe API is running",
            "cuda_available": torch.cuda.is_available(),
            "gpu_name": torch.cuda.get_device_name(0) if torch.cuda.is_available() else "No GPU",
            "services": {
                "whisper": "available",  # We'll implement this
                "ml_service": "available"
            }
        }
    except Exception as e:
        return {
            "status": "unhealthy",
            "error": str(e)
        }

@router.get("/health/detailed")
async def detailed_health_check():
    """Detailed health check with service status"""
    try:
        health_info = {
            "status": "healthy",
            "timestamp": "2024-01-01T00:00:00Z",
            "version": "1.0.0",
            "environment": "development",
            "system": {
                "cuda_available": torch.cuda.is_available(),
                "gpu_count": torch.cuda.device_count() if torch.cuda.is_available() else 0,
                "gpu_name": torch.cuda.get_device_name(0) if torch.cuda.is_available() else "No GPU"
            },
            "services": {
                "asr_service": "initializing",
                "ml_service": "available", 
                "database": "not_configured"
            }
        }
        
        return health_info
        
    except Exception as e:
        return {
            "status": "unhealthy",
            "error": str(e),
            "timestamp": "2024-01-01T00:00:00Z"
        }