"""
DEPRECATED: Vosk ASR has been replaced by Deepgram streaming.
This file is kept only as a stub for backwards compatibility.

For the new streaming implementation, see:
  - services/deepgram_stream_service.py
"""
import logging

logger = logging.getLogger(__name__)
logger.warning(
    "vosk_asr_service.py is deprecated. Use deepgram_stream_service.py instead."
)


class VoskASRService:
    """Deprecated stub. Use DeepgramStreamService instead."""

    def __init__(self, model_path: str = None):
        raise RuntimeError(
            "VoskASRService is deprecated. "
            "Vosk has been replaced by Deepgram. "
            "Use services.deepgram_stream_service.get_deepgram_service() instead."
        )
