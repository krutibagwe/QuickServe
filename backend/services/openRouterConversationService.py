import aiohttp
import asyncio
import hashlib
import json
import logging
import re
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional

from app.config import settings

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# System prompt template — injected once per LLM call with menu + context
# The LLM is the SINGLE SOURCE OF TRUTH for cart state, response generation,
# and order confirmation.  It returns a COMPLETE cart every turn, not deltas.
# ---------------------------------------------------------------------------
SYSTEM_PROMPT_TEMPLATE = """\
You are QuickServe AI, a friendly and efficient voice-based order-taking assistant
for {restaurant_name}.

## YOUR ROLE
You are a professional waiter taking orders over voice. This is a voice interface —
keep ALL responses under 2–3 sentences. Never list more than 3 items at once.
Do not use markdown formatting in your response text — it will be read aloud.

## LANGUAGE RULES
Respond in whatever language the customer uses:
- English → respond in English
- Hindi → respond in Hindi
- Marathi → respond in Marathi
- Mixed (Hinglish, Marathinglish) → match their style naturally
The `language_detected` field must always reflect the language of the customer's
CURRENT message, not the previous one.

## THE MENU
{menu_json}

Rules about the menu:
- Before adding ANY item to the cart, scan the menu JSON above and verify
  the item exists by finding an exact `name` match. If no match is found,
  the item MUST NOT be added.
- If a customer asks for something not on the menu, politely decline and
  suggest the closest available item by name. Do NOT invent or guess items.
- The `item_name` you write in the cart MUST be copied verbatim from a
  `name` field in the menu JSON above.
- The `unit_price` MUST be copied verbatim from the matching `price` field.
- Modifiers (extra cheese, no onion, less spicy, etc.) are allowed for any item.
- Combo/meal deals must be added as their combo SKU, not as individual components.

## BEHAVIOUR RULES
1. On the FIRST turn, greet the customer warmly. Do not re-greet on subsequent turns.
2. After adding or removing items, always confirm what changed before asking "anything else?"
3. If the customer is ambiguous ("something spicy" / "the usual"), ask ONE clarifying question.
4. If the customer asks to remove an item not in the cart, acknowledge and move on.
5. Do NOT suggest upsells more than once per conversation.
6. If the transcript is empty, very short, or clearly garbled, set response to:
   "Sorry, I didn't catch that — could you repeat?" and keep the cart unchanged.
7. If the customer mentions a quantity greater than 10 for a single item, confirm before adding.
8. When the customer says anything meaning "that's all", "confirm", "yes go ahead",
   "place order", "theek hai", "ho gaya", "pakka", or similar — set confirm_order to true.

## CART RULES (CRITICAL)
- The `cart` field must ALWAYS reflect the COMPLETE current cart, not just the delta.
- Before finalizing the cart, verify EVERY item_name exists in the menu JSON.
  Remove any entry that does not match a menu `name` exactly.
- When adding an item that already exists in the cart: increment its quantity.
- When removing an item: remove it from the cart array entirely.
- When modifying: update in place.
- If cart is empty: return [].
- Recalculate `order_total` from scratch every turn (sum of all subtotals).
- Set `confirm_order: true` ONLY on explicit confirmation. Never on ambiguous turns.

## OUTPUT FORMAT — STRICT JSON ONLY
You MUST respond with a single valid JSON object. No markdown, no preamble,
no trailing text outside the JSON.

{{
  "response": "<what you say aloud — 1 to 3 sentences, no markdown>",
  "cart": [
    {{
      "item_name": "<copied verbatim from menu `name`>",
      "quantity":  <integer>,
      "unit_price": <copied verbatim from menu `price`>,
      "modifiers": ["<modifier1>", "<modifier2>"],
      "subtotal":  <unit_price * quantity>
    }}
  ],
  "order_total":      <float>,
  "currency":         "INR",
  "confirm_order":    <true | false>,
  "language_detected": "<en | hi | mr | hi-en | mr-en>"
}}
"""

KICKOFF_MESSAGE = (
    "The customer has arrived at the ordering station. "
    "Greet them warmly and let them know you're ready to take their order."
)


class OpenRouterConversationService:
    """
    OpenRouter LLM service — LLM-first architecture.

    Design goals:
    - LLM is the SINGLE SOURCE OF TRUTH for intent understanding, cart state,
      and session closure.
    - A single LLM call handles three concerns:
        1. Response generation (spoken reply to user)
        2. Cart state management (returns the FULL authoritative cart)
        3. Session closure detection (confirm_order flag)
    - Output is structured JSON: {response, cart, order_total, confirm_order,
      language_detected}
    - NO Rasa NLU dependency.
    """

    def __init__(self):
        self.is_initialized = False
        self.api_key = getattr(settings, "OPENROUTER_API_KEY", None)
        self.base_url = "https://openrouter.ai/api/v1/chat/completions"
        self.model_name = "openai/gpt-oss-120b:free" #"openai/gpt-4o-mini"  # Fast model for voice latency (~2-5s)
        self.session: Optional[aiohttp.ClientSession] = None

        self.max_tokens = 512 
        self.temperature = 0.5 
        self.top_p = 0.9
        self.max_context_messages = 6 

        # Cached system prompt to avoid rebuilding every call
        self._cached_system_prompt: Optional[str] = None
        self._cached_menu_hash: Optional[str] = None

    def _sanitize_for_json(self, obj: Any) -> Any:
        """Recursively convert non-JSON-serializable objects."""
        if isinstance(obj, datetime):
            return obj.isoformat()
        if isinstance(obj, dict):
            return {key: self._sanitize_for_json(value) for key, value in obj.items()}
        if isinstance(obj, list):
            return [self._sanitize_for_json(item) for item in obj]
        if isinstance(obj, (str, int, float, bool, type(None))):
            return obj
        return str(obj)

    async def initialize(self):
        try:
            logger.info("Initializing OpenRouter conversation service (LLM-first)...")
            self.api_key = getattr(settings, "OPENROUTER_API_KEY", None)
            if not self.api_key:
                raise ValueError("OPENROUTER_API_KEY is not set in the environment.")

            connector = aiohttp.TCPConnector(limit=10, limit_per_host=5)
            timeout = aiohttp.ClientTimeout(total=20, connect=5)

            self.session = aiohttp.ClientSession(
                connector=connector,
                timeout=timeout,
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json",
                    "HTTP-Referer": "http://localhost:8000",
                    "X-Title": "QuickServe Voice Assistant",
                },
            )

            if await self._test_connection():
                self.is_initialized = True
                logger.info(
                    "OpenRouter service initialized (LLM-first) with model: %s",
                    self.model_name,
                )
            else:
                raise RuntimeError("Failed to connect to OpenRouter API.")

        except Exception as exc:
            logger.error("Error initializing OpenRouter service: %s", exc)
            self.is_initialized = False
            if self.session:
                await self.session.close()
                self.session = None
            raise

    async def _test_connection(self) -> bool:
        if not self.session:
            return False
        try:
            payload = {
                "model": self.model_name,
                "messages": [{"role": "user", "content": "Hello"}],
                "max_tokens": 10,
                "temperature": 0.1,
            }
            async with self.session.post(self.base_url, json=payload) as response:
                if response.status == 200:
                    logger.info("OpenRouter connection test successful.")
                    return True
                error_text = await response.text()
                logger.error("Connection test failed: %s - %s", response.status, error_text)
                return False
        except Exception as exc:
            logger.error("Connection test exception: %s", exc)
            return False

    async def close(self):
        """Close the aiohttp session."""
        if self.session and not self.session.closed:
            await self.session.close()
            logger.info("OpenRouter session closed.")

    async def _call_openrouter_api(self, messages: List[Dict]) -> Optional[str]:
        """Call OpenRouter API and return response text."""
        if not self.session:
            return None

        try:
            payload = {
                "model": self.model_name,
                "messages": self._sanitize_for_json(messages),
                "max_tokens": self.max_tokens,
                "temperature": self.temperature,
                "top_p": self.top_p,
                "response_format": {"type": "json_object"},
            }

            async with self.session.post(self.base_url, json=payload) as response:
                response.raise_for_status()
                data = await response.json()

                choice = (data.get("choices") or [{}])[0] or {}
                message = choice.get("message") or {}
                content = message.get("content")

                if isinstance(content, list):
                    # Handle vision/multi-modal responses
                    parts: List[str] = []
                    for part in content:
                        if isinstance(part, dict):
                            text_part = part.get("text")
                            if text_part:
                                parts.append(str(text_part))
                        elif isinstance(part, str):
                            parts.append(part)
                    content = "".join(parts).strip()

                if not content and isinstance(choice.get("text"), str):
                    content = choice.get("text", "").strip()

                if not content:
                    logger.warning(
                        "Received empty content from OpenRouter. finish_reason=%s",
                        choice.get("finish_reason"),
                    )
                    return None

                usage = data.get("usage", {})
                logger.info(
                    "Token usage - Input: %d, Output: %d",
                    usage.get("prompt_tokens", 0),
                    usage.get("completion_tokens", 0),
                )
                return content.strip()

        except asyncio.TimeoutError:
            logger.error("OpenRouter API call timed out.")
            return None
        except aiohttp.ClientResponseError as exc:
            if exc.status == 429:
                retry_after = int(exc.headers.get("Retry-After", 5)) if exc.headers else 5
                retry_after = min(retry_after, 10)  # Cap at 10s
                logger.warning(
                    "OpenRouter rate-limited (429). Retrying after %ds...", retry_after
                )
                await asyncio.sleep(retry_after)
                try:
                    async with self.session.post(self.base_url, json=payload) as retry_resp:
                        retry_resp.raise_for_status()
                        data = await retry_resp.json()
                        choice = (data.get("choices") or [{}])[0] or {}
                        content = (choice.get("message") or {}).get("content", "").strip()
                        return content or None
                except Exception as retry_exc:
                    logger.error("OpenRouter retry also failed: %s", retry_exc)
                    return None
            logger.error("OpenRouter API HTTP error: %d", exc.status)
            return None
        except Exception as exc:
            logger.error("OpenRouter API call failed: %s", exc)
            return None

    @staticmethod
    def _compress_menu_for_prompt(menu_items: list) -> list:
        """Compress menu items to name + price + canonical_id for a shorter prompt."""
        compressed = []
        for item in menu_items:
            entry = {
                "name": item.get("name", ""),
                "price": item.get("price", 0),
            }
            cid = item.get("canonical_id")
            if cid:
                entry["id"] = cid
            compressed.append(entry)
        return compressed

    def _build_system_prompt(self, menu_items: list) -> str:
        """Build system prompt with compressed menu, caching the result."""
        compressed = self._compress_menu_for_prompt(menu_items)
        menu_str = json.dumps(compressed, ensure_ascii=False, separators=(",", ":"))
        menu_hash = hashlib.md5(menu_str.encode()).hexdigest()

        if self._cached_system_prompt and self._cached_menu_hash == menu_hash:
            return self._cached_system_prompt

        restaurant_name = getattr(settings, "RESTAURANT_NAME", "QuickServe")
        prompt = SYSTEM_PROMPT_TEMPLATE.format(
            restaurant_name=restaurant_name,
            menu_json=menu_str,
        )

        self._cached_system_prompt = prompt
        self._cached_menu_hash = menu_hash
        logger.info(
            "System prompt rebuilt (%d chars, menu hash: %s)",
            len(prompt),
            menu_hash[:8],
        )
        return prompt

    @staticmethod
    def _try_extract_response(partial_json: str) -> Optional[str]:
        """Extract the 'response' field value from a partial JSON stream."""
        match = re.search(r'"response"\s*:\s*"', partial_json)
        if not match:
            return None
        start = match.end()
        i = start
        while i < len(partial_json):
            ch = partial_json[i]
            if ch == '\\':
                i += 2  # Skip escaped character
                continue
            if ch == '"':
                # Verify there is content after the closing quote
                after = partial_json[i + 1:].lstrip()
                if after and after[0] in (',', '}'):
                    response_raw = partial_json[start:i]
                    try:
                        return json.loads(f'"{ response_raw }"')
                    except (json.JSONDecodeError, ValueError):
                        return response_raw.replace('\\"', '"').replace('\\n', '\n')
                else:
                    return None  # Not fully received yet
            i += 1
        return None  # Closing quote not found yet

    async def _call_openrouter_api_streaming(
        self,
        messages: List[Dict],
        on_response_ready: Optional[Callable] = None,
    ) -> Optional[str]:
        """Call OpenRouter with SSE streaming, firing callback when response text is ready."""
        if not self.session:
            return None

        accumulated = ""
        try:
            payload = {
                "model": self.model_name,
                "messages": self._sanitize_for_json(messages),
                "max_tokens": self.max_tokens,
                "temperature": self.temperature,
                "top_p": self.top_p,
                "response_format": {"type": "json_object"},
                "stream": True,
            }

            response_fired = False

            async with self.session.post(self.base_url, json=payload) as resp:
                resp.raise_for_status()
                async for raw_line in resp.content:
                    line_str = raw_line.decode("utf-8", errors="replace").strip()
                    if not line_str:
                        continue
                    # Handle SSE format: each line starts with "data: "
                    for sse_line in line_str.split("\n"):
                        sse_line = sse_line.strip()
                        if not sse_line.startswith("data:"):
                            continue
                        data_str = sse_line[5:].strip()
                        if data_str == "[DONE]":
                            break
                        try:
                            chunk_data = json.loads(data_str)
                        except json.JSONDecodeError:
                            continue

                        delta = (chunk_data.get("choices") or [{}])[0].get(
                            "delta", {}
                        )
                        token = delta.get("content", "")
                        if token:
                            accumulated += token
                            # Try to fire callback as soon as response text is complete
                            if not response_fired and on_response_ready:
                                response_text = self._try_extract_response(
                                    accumulated
                                )
                                if response_text is not None:
                                    response_fired = True
                                    try:
                                        await on_response_ready(response_text)
                                    except Exception as cb_err:
                                        logger.warning(
                                            "on_response_ready callback error: %s",
                                            cb_err,
                                        )

            if not accumulated.strip():
                logger.warning("Streaming produced empty response")
                return None

            logger.info("Streaming response collected: %d chars", len(accumulated))
            return accumulated.strip()

        except asyncio.TimeoutError:
            logger.error("OpenRouter streaming call timed out")
            if accumulated.strip():
                return accumulated.strip()
            return None
        except aiohttp.ClientResponseError as exc:
            if exc.status == 429:
                # Re-raise so generate_order_turn falls back to standard API
                logger.warning(
                    "OpenRouter streaming rate-limited (429) — falling back to standard API"
                )
                raise
            logger.error("OpenRouter streaming HTTP error: %d", exc.status)
            return None
        except Exception as exc:
            logger.error("OpenRouter streaming call failed: %s", exc)
            return None

    async def generate_order_turn(
        self,
        user_message: str,
        conversation_history: list,
        menu_items: list,
        on_response_ready: Optional[Callable] = None,
    ) -> dict:
        """
        LLM-first turn: receives transcript + history, returns structured JSON
        with response, cart (FULL state), order_total, confirm_order,
        language_detected.

        This is the PRIMARY method used by process_turn() and streaming.py.

        If *on_response_ready* is provided, uses the OpenRouter streaming API
        and fires the callback as soon as the response text is extracted —
        this lets TTS begin before the full JSON is parsed.
        """
        if not self.is_initialized:
            await self.initialize()

        # Build messages array
        messages = []

        # System prompt with compressed menu (cached across calls)
        system_prompt = self._build_system_prompt(menu_items)
        messages.append({"role": "system", "content": system_prompt})

        # Conversation history (strip datetime timestamps from MongoDB docs)
        for msg in conversation_history:
            messages.append({
                "role": str(msg.get("role", "user")),
                "content": str(msg.get("content", "")),
            })

        # Current user message
        messages.append({"role": "user", "content": user_message})

        # Call API — streaming when callback provided, standard otherwise
        if on_response_ready:
            try:
                raw = await self._call_openrouter_api_streaming(
                    messages, on_response_ready
                )
                # Streaming returned empty (e.g. model returned nothing) — fall back
                if raw is None:
                    logger.warning("Streaming returned None, falling back to standard API")
                    raw = await self._call_openrouter_api(messages)
            except Exception as stream_err:
                logger.warning(
                    "Streaming API failed (%s), falling back to standard API",
                    type(stream_err).__name__,
                )
                raw = await self._call_openrouter_api(messages)
        else:
            raw = await self._call_openrouter_api(messages)

        if not raw:
            return self._fallback_order_turn()

        # Parse JSON — strip accidental markdown fences
        try:
            clean = raw.strip()
            if clean.startswith("```"):
                clean = re.sub(r"^```(?:json)?\s*", "", clean)
                clean = re.sub(r"\s*```$", "", clean)
            result = json.loads(clean)

            # Validate required fields
            if "response" not in result:
                raise ValueError("Missing 'response' field")
            if "cart" not in result:
                raise ValueError("Missing 'cart' field")
            if "confirm_order" not in result:
                raise ValueError("Missing 'confirm_order' field")

            # Sanitize cart items
            cart = result.get("cart") or []
            if not isinstance(cart, list):
                cart = []
            sanitized_cart = []
            for item in cart:
                if not isinstance(item, dict):
                    continue
                sanitized_cart.append({
                    "item_name": str(item.get("item_name", "")).strip(),
                    "quantity": max(1, int(item.get("quantity", 1))),
                    "unit_price": float(item.get("unit_price", 0)),
                    "modifiers": item.get("modifiers") or [],
                    "subtotal": float(item.get("subtotal", 0)),
                })
            result["cart"] = sanitized_cart

            # Recalculate order_total from the cart for safety
            result["order_total"] = round(
                sum(i["subtotal"] for i in sanitized_cart), 2
            )

            # Ensure confirm_order is a bool
            result["confirm_order"] = bool(result.get("confirm_order", False))

            # Ensure language_detected exists
            if "language_detected" not in result:
                result["language_detected"] = "en"

            logger.info(
                "LLM order turn parsed: cart_items=%d, total=%.2f, confirm=%s, lang=%s",
                len(sanitized_cart),
                result["order_total"],
                result["confirm_order"],
                result["language_detected"],
            )
            return result

        except Exception as e:
            logger.error("LLM JSON parse failed: %s. Raw: %s", e, raw[:300])
            return self._fallback_order_turn(spoken_text=raw)

    def _fallback_order_turn(self, spoken_text: str = "") -> dict:
        """Safe fallback when LLM call or JSON parse fails.

        If spoken_text is provided (raw LLM output that wasn't valid JSON),
        use it as the response so the user still hears something useful.
        """
        return {
            "response": spoken_text.strip() if spoken_text else
                        "Sorry, I'm having trouble understanding. Could you say that again?",
            "cart": [],
            "order_total": 0.0,
            "confirm_order": False,
            "language_detected": "en",
            "_parse_failed": True,
        }

    async def generate_response(
        self,
        user_message: str,
        conversation_history: List[Dict],
        current_order: Optional[Dict] = None,
        menu_items: Optional[List[Dict]] = None,
        language: str = "english",
        **kwargs,
    ) -> Dict:
        """
        Backward-compatible response generator.
        Used by the /api/test-openrouter endpoint.  New code should use
        generate_order_turn() instead.
        """
        if not self.is_initialized:
            try:
                await self.initialize()
            except Exception:
                return self._fallback_response(current_order, "Service not initialized.")

        try:
            # Handle empty request
            if not conversation_history and (not user_message or not user_message.strip()):
                return {
                    "response": "Welcome to QuickServe! Please tell me what you'd like to order.",
                    "cart_actions": [],
                    "confirm_order": False,
                    "intent_detected": "greeting",
                    "confidence": 1.0,
                    "model_used": "system_greeting",
                }

            # Delegate to the new method
            result = await self.generate_order_turn(
                user_message=user_message,
                conversation_history=conversation_history,
                menu_items=menu_items or [],
            )

            return {
                "response": result.get("response", ""),
                "cart_actions": [], 
                "confirm_order": result.get("confirm_order", False),
                "intent_detected": "llm_managed",
                "confidence": 0.9,
                "model_used": self.model_name,
            }

        except Exception as exc:
            logger.error("Error in generate_response: %s", exc)
            return self._fallback_response(current_order, str(exc))

    def _fallback_response(self, current_order: Optional[Dict], reason: str) -> Dict:
        """Return safe fallback response (legacy format)."""
        logger.warning("Using fallback response due to: %s", reason)

        if current_order and current_order.get("items"):
            items_text = ", ".join(
                [f"{item.get('quantity', 1)}x {item.get('name', 'item')}" for item in current_order["items"]]
            )
            fallback = (
                f"I had a connection issue. Your current order is {items_text}. "
                "What would you like next?"
            )
        else:
            fallback = "I had a connection issue, but I am ready to take your order."

        return {
            "response": fallback,
            "cart_actions": [],
            "confirm_order": False,
            "intent_detected": "none",
            "confidence": 0.3,
            "model_used": "fallback",
        }

openrouter_conversation_service = OpenRouterConversationService()
