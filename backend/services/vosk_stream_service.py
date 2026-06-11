"""
DEPRECATED: Vosk streaming ASR has been replaced by Deepgram.
This file is kept only as a stub for backwards compatibility.

For the new streaming implementation, see:
  - services/deepgram_stream_service.py
  - app/deepgram_config.py

Migration note:
  - Vosk (local, offline, ~100MB model) → Deepgram Nova-3 (cloud, multilingual)
  - get_vosk_service() → get_deepgram_service()
  - VoskStreamService → DeepgramStreamService
"""

import logging

logger = logging.getLogger(__name__)


class VoskStreamService:
    """Deprecated stub. Use DeepgramStreamService instead."""

    def __init__(self, model_path: str = None):
        raise RuntimeError(
            "VoskStreamService is deprecated. "
            "Use services.deepgram_stream_service.get_deepgram_service() instead."
        )


def get_vosk_service():
    """
    DEPRECATED: Use get_deepgram_service() from services.deepgram_stream_service
    """
    raise RuntimeError(
        "get_vosk_service() is deprecated. "
        "Use get_deepgram_service() from services.deepgram_stream_service instead."
    )
