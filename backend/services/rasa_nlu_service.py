import logging
import os
import re
import time
from typing import Any, Dict, List, Optional

import httpx

logger = logging.getLogger(__name__)


# Conjunctions that may indicate a compound command
_SPLIT_PATTERN = re.compile(
    r"\s+(?:and then|and also|and|also|then|plus|but also|but|oh and)\s+",
    flags=re.IGNORECASE,
)

_ADD_VERB_PATTERN = re.compile(
    r"\b(add|include|put|put in|plus|get|bring|give me)\b",
    flags=re.IGNORECASE,
)
_REMOVE_VERB_PATTERN = re.compile(
    r"\b(remove|delete|drop|cancel|take out|take off|without)\b",
    flags=re.IGNORECASE,
)

# Intents that represent distinct user actions.
# Only split when BOTH segments resolve to intents in this set.
# Do NOT include social intents (greet, goodbye, affirm, deny) —
# those should never be half of a compound command split.
_ACTIONABLE_INTENTS = {
    "add_item",
    "remove_item",
    "update_item",
    "clear_order",
    "view_cart",
    "confirm_order",
    "ask_price",
    "ask_item_details",
    "ask_category_menu",
    "ask_full_menu",
    "ask_recommendation",
    "compare_items",
    "add_special_request",
}


def _split_candidates(text: str) -> list:
    """
    Attempt to split text on a conjunction keyword.
    Returns [segment1, segment2] if a clean split is possible.
    Returns [] if no conjunction found or segments are too short to be meaningful.
    Only attempts a single split — does not handle three-part sentences.
    """
    parts = _SPLIT_PATTERN.split(text, maxsplit=1)
    if len(parts) == 2 and all(len(p.strip()) > 3 for p in parts):
        return [p.strip() for p in parts]
    return []


def _has_compound_action_cues(text: str) -> bool:
    """Returns true when the utterance likely contains mixed add/remove actions."""
    if not text:
        return False
    return bool(_ADD_VERB_PATTERN.search(text) and _REMOVE_VERB_PATTERN.search(text))


def _to_bool(raw: Optional[str], default: bool) -> bool:
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


class RasaNLUService:
    """
    Lightweight adapter around a running Rasa server.
    Expects Rasa HTTP API with /status and /model/parse.
    """

    def __init__(self):
        self.enabled = _to_bool(os.getenv("RASA_NLU_ENABLED"), True)
        self.base_url = os.getenv("RASA_NLU_URL", "http://127.0.0.1:5005").rstrip("/")
        self.timeout_seconds = float(os.getenv("RASA_NLU_TIMEOUT_SECONDS", "4"))
        self.min_confidence = float(os.getenv("RASA_NLU_MIN_CONFIDENCE", "0.6"))

        self.is_available = False
        self.last_error: Optional[str] = None
        self.last_checked_at: Optional[float] = None
        self._client: Optional[httpx.AsyncClient] = None

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(
                base_url=self.base_url,
                timeout=self.timeout_seconds,
            )
        return self._client

    async def initialize(self) -> bool:
        if not self.enabled:
            self.is_available = False
            logger.info("Rasa NLU is disabled (RASA_NLU_ENABLED=false)")
            return False

        health = await self.health_check()
        self.is_available = bool(health.get("available"))
        if self.is_available:
            logger.info("Rasa NLU connected at %s", self.base_url)
        else:
            logger.warning("Rasa NLU unavailable at %s: %s", self.base_url, health.get("error"))
        return self.is_available

    async def close(self):
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    async def health_check(self) -> Dict[str, Any]:
        self.last_checked_at = time.time()

        if not self.enabled:
            self.is_available = False
            self.last_error = "Rasa NLU disabled"
            return {
                "enabled": False,
                "available": False,
                "base_url": self.base_url,
                "error": self.last_error,
            }

        try:
            client = await self._get_client()
            response = await client.get("/status")
            response.raise_for_status()
            payload = response.json()

            self.is_available = True
            self.last_error = None

            return {
                "enabled": True,
                "available": True,
                "base_url": self.base_url,
                "model_file": payload.get("model_file"),
                "model_id": payload.get("model_id"),
                "num_active_training_jobs": payload.get("num_active_training_jobs"),
            }
        except Exception as exc:
            self.is_available = False
            self.last_error = str(exc)
            return {
                "enabled": True,
                "available": False,
                "base_url": self.base_url,
                "error": self.last_error,
            }

    async def parse_message(
        self,
        text: str,
        message_id: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        text = (text or "").strip()
        if not text:
            return self._fallback_result("", reason="Empty input")

        if not self.enabled:
            return self._fallback_result(text, reason="Rasa NLU disabled")

        payload: Dict[str, Any] = {"text": text}
        if message_id:
            payload["message_id"] = message_id
        if metadata:
            payload["metadata"] = metadata

        try:
            client = await self._get_client()
            response = await client.post("/model/parse", json=payload)
            response.raise_for_status()
            raw = response.json()

            self.is_available = True
            self.last_error = None

            return self._normalize_result(text, raw)
        except Exception as exc:
            self.is_available = False
            self.last_error = str(exc)
            return self._fallback_result(text, reason=f"Rasa call failed: {exc}")

    def _normalize_result(self, text: str, raw: Dict[str, Any]) -> Dict[str, Any]:
        intent = raw.get("intent") or {}
        intent_name = intent.get("name") or "nlu_fallback"
        confidence = float(intent.get("confidence") or 0.0)

        # Normalize legacy/alternate entity labels to the canonical names used
        # by order-management code paths.
        entity_aliases = {
            "item": "item_name",
        }

        entities: List[Dict[str, Any]] = []
        for entity in raw.get("entities", []) or []:
            entity_name = entity_aliases.get(entity.get("entity"), entity.get("entity"))
            entities.append(
                {
                    "entity": entity_name,
                    "value": entity.get("value"),
                    "role": entity.get("role"),
                    "group": entity.get("group"),
                    "start": entity.get("start"),
                    "end": entity.get("end"),
                    "confidence_entity": entity.get("confidence_entity"),
                    "extractor": entity.get("extractor"),
                }
            )

        grouped_entities: Dict[str, List[Dict[str, Any]]] = {}
        for entity in entities:
            group_key = str(entity.get("group") or "_ungrouped")
            grouped_entities.setdefault(group_key, []).append(entity)

        ranking = []
        for rank_item in raw.get("intent_ranking", [])[:5]:
            ranking.append(
                {
                    "name": rank_item.get("name"),
                    "confidence": float(rank_item.get("confidence") or 0.0),
                }
            )

        return {
            "source": "rasa",
            "text": text,
            "intent": {
                "name": intent_name,
                "confidence": confidence,
                "is_confident": confidence >= self.min_confidence,
            },
            "intent_ranking": ranking,
            "entities": entities,
            "entity_groups": grouped_entities,
            "fallback_used": False,
        }

    def _fallback_result(self, text: str, reason: str) -> Dict[str, Any]:
        return {
            "source": "fallback",
            "text": text,
            "intent": {
                "name": "nlu_fallback",
                "confidence": 0.0,
                "is_confident": False,
            },
            "intent_ranking": [],
            "entities": [],
            "entity_groups": {},
            "fallback_used": True,
            "fallback_reason": reason,
        }

    async def parse_message_multi(
        self,
        text: str,
        message_id: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """
        Primary entry point for all NLU parsing.
        Attempts multi-intent detection via Layer 1 (native Rasa "+") then
        Layer 2 (validated regex split). Always returns a uniform schema
        with 'intents' as a list regardless of which path was taken.
        Downstream code should always read from 'intents' — never assume
        a single result.
        """
        text = (text or "").strip()
        if not text:
            return self._multi_fallback(reason="Empty input")

        if not self.enabled:
            return self._multi_fallback(reason="Rasa NLU disabled")

        # --- Full text parse (covers single intents and Layer 1 native multi-intents) ---
        full_result = await self.parse_message(text, message_id=message_id, metadata=metadata)

        native_multi_intent = "+" in full_result.get("intent", {}).get("name", "")
        compound_cues_present = _has_compound_action_cues(text)

        # Layer 2: Attempt validated regex split.
        # Even if Layer 1 returns a native combo intent (e.g. add_item+remove_item),
        # prefer split segments when both segments are confident actionable intents.
        segments = _split_candidates(text)
        if segments:
            seg_results = []
            for seg in segments:
                r = await self.parse_message(seg, metadata=metadata)
                seg_results.append((seg, r))

            intents_found = [r["intent"]["name"] for _, r in seg_results]
            confidences   = [r["intent"]["confidence"] for _, r in seg_results]

            both_actionable  = all(i in _ACTIONABLE_INTENTS for i in intents_found)
            intents_differ   = intents_found[0] != intents_found[1]
            both_confident   = all(c >= self.min_confidence for c in confidences)

            if both_actionable and both_confident and (intents_differ or native_multi_intent):
                return self._wrap_as_multi(
                    text=text,
                    results=[
                        {**r, "segment": seg}
                        for seg, r in seg_results
                    ],
                    multi_intent=True,
                    layer="native_refined_split" if native_multi_intent else "regex_split",
                )

            # Confidence-calibrated split fallback for clearly compound add/remove phrases.
            # This prevents single-intent collapse when one side confidence is slightly low.
            relaxed_min_conf = max(0.45, self.min_confidence - 0.1)
            relaxed_confident = all(c >= relaxed_min_conf for c in confidences)
            if (
                compound_cues_present
                and both_actionable
                and intents_differ
                and relaxed_confident
            ):
                return self._wrap_as_multi(
                    text=text,
                    results=[
                        {**r, "segment": seg}
                        for seg, r in seg_results
                    ],
                    multi_intent=True,
                    layer="compound_cue_split",
                )

        # Layer 1: Native multi-intent detected by Rasa (intent contains "+").
        # Keep as-is when segment refinement is not reliable.
        if native_multi_intent:
            return self._wrap_as_multi(
                text=text,
                results=[full_result],
                multi_intent=True,
                layer="native",
            )

        # Single intent — wrap in uniform schema
        return self._wrap_as_multi(
            text=text,
            results=[full_result],
            multi_intent=False,
            layer="single",
        )

    def _wrap_as_multi(
        self,
        text: str,
        results: list,
        multi_intent: bool,
        layer: str,
    ) -> Dict[str, Any]:
        """
        Wraps any parse result(s) into the uniform multi-intent response schema.
        'layer' is included for observability/debugging — log it, don't act on it.
        """
        return {
            "source": results[0].get("source", "rasa") if results else "fallback",
            "text": text,
            "multi_intent": multi_intent,
            "layer": layer,
            "intents": results,
            "fallback_used": results[0].get("fallback_used", False) if results else True,
        }

    def _multi_fallback(self, reason: str) -> Dict[str, Any]:
        """Returns a uniform multi-intent schema in the fallback state."""
        fb = self._fallback_result("", reason=reason)
        return {
            "source": "fallback",
            "text": "",
            "multi_intent": False,
            "layer": "fallback",
            "intents": [fb],
            "fallback_used": True,
            "fallback_reason": reason,
        }



rasa_nlu_service = RasaNLUService()
