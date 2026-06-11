import aiofiles
import os
import tempfile
import logging
from typing import Tuple
from fastapi import UploadFile, HTTPException
from app.config import settings

logger = logging.getLogger(__name__)

class AudioProcessor:
    def __init__(self):
        self.supported_formats = ['audio/wav', 'audio/mpeg', 'audio/mp4', 'audio/ogg']
        self.max_size = settings.MAX_UPLOAD_SIZE
    
    async def validate_audio_file(self, file: UploadFile) -> None:
        """Validate uploaded audio file"""
        # Check content type
        if file.content_type not in self.supported_formats:
            raise HTTPException(
                status_code=400,
                detail=f"Unsupported audio format. Supported formats: {', '.join(self.supported_formats)}"
            )
        
        # Check file size
        file.file.seek(0, 2)  # Seek to end
        size = file.file.tell()
        file.file.seek(0)  # Reset to beginning
        
        if size > self.max_size:
            raise HTTPException(
                status_code=400,
                detail=f"File too large. Maximum size: {self.max_size / (1024*1024):.1f}MB"
            )
    
    async def save_temporary_file(self, file: UploadFile) -> str:
        """Save uploaded file to temporary location"""
        try:
            # Create temporary file
            suffix = self._get_file_extension(file.filename or "audio.wav")
            temp_file = tempfile.NamedTemporaryFile(
                delete=False,
                suffix=suffix,
                dir=settings.TEMP_UPLOAD_DIR
            )
            
            # Read and write file content
            content = await file.read()
            temp_file.write(content)
            temp_file.close()
            
            logger.info(f"Saved temporary audio file: {temp_file.name}")
            return temp_file.name
            
        except Exception as e:
            logger.error(f"Error saving temporary file: {e}")
            raise HTTPException(status_code=500, detail="Error processing audio file")
    
    def cleanup_temporary_file(self, file_path: str) -> None:
        """Clean up temporary file"""
        try:
            if os.path.exists(file_path):
                os.unlink(file_path)
                logger.info(f"Cleaned up temporary file: {file_path}")
        except Exception as e:
            logger.error(f"Error cleaning up temporary file {file_path}: {e}")
    
    def _get_file_extension(self, filename: str) -> str:
        """Get file extension from filename"""
        if '.' in filename:
            return '.' + filename.split('.')[-1]
        return '.wav'

# Global audio processor instance
audio_processor = AudioProcessor()