import torch
from transformers import AutoTokenizer, AutoModelForCausalLM, BitsAndBytesConfig
import json
import logging
from typing import List, Dict, Optional
import asyncio
from concurrent.futures import ThreadPoolExecutor
import re
from app.config import settings

logger = logging.getLogger(__name__)

class MistralConversationService:
    def __init__(self):
        self.model = None
        self.tokenizer = None
        self.is_initialized = False
        self.executor = ThreadPoolExecutor(max_workers=1)  # One at a time for memory
        
        # Mistral configuration
        self.max_length = 2048
        self.temperature = 0.7
        self.top_p = 0.9
        self.do_sample = True
        
    async def initialize(self):
        """Initialize Mistral-7B model"""
        try:
            logger.info("Initializing Mistral-7B model...")
            
            model_name = "mistralai/Mistral-7B-Instruct-v0.3"
            
            # Configure for efficient inference
            device = "cuda" if torch.cuda.is_available() else "cpu"
            
            # Use 4-bit quantization if on GPU to save memory
            if device == "cuda":
                quantization_config = BitsAndBytesConfig(
                    load_in_4bit=True,
                    bnb_4bit_compute_dtype=torch.float16,
                    bnb_4bit_use_double_quant=True,
                    bnb_4bit_quant_type="nf4"
                )
            else:
                quantization_config = None
            
            # Load tokenizer
            self.tokenizer = AutoTokenizer.from_pretrained(
                model_name,
                cache_dir=settings.HUGGINGFACE_CACHE_DIR
            )
            self.tokenizer.pad_token = self.tokenizer.eos_token
            
            # Load model
            self.model = AutoModelForCausalLM.from_pretrained(
                model_name,
                quantization_config=quantization_config,
                device_map="auto" if device == "cuda" else None,
                torch_dtype=torch.float16 if device == "cuda" else torch.float32,
                cache_dir=settings.HUGGINGFACE_CACHE_DIR
            )
            
            if device == "cpu":
                self.model = self.model.to(device)
            
            self.is_initialized = True
            logger.info("Mistral-7B initialized successfully")
            
        except Exception as e:
            logger.error(f"Error initializing Mistral-7B: {e}")
            raise
    
    async def generate_response(
        self, 
        user_message: str, 
        conversation_history: List[Dict],
        current_order: Dict,
        menu_items: List[Dict],
        language: str = "english"
    ) -> Dict:
        """Generate conversational response using Mistral-7B"""
        
        if not self.is_initialized:
            await self.initialize()
        
        try:
            # Run generation in thread pool
            response_data = await asyncio.get_event_loop().run_in_executor(
                self.executor,
                self._generate_response_sync,
                user_message,
                conversation_history,
                current_order,
                menu_items,
                language
            )
            
            return response_data
            
        except Exception as e:
            logger.error(f"Error generating response: {e}")
            return {
                "response": "I apologize, I'm having trouble processing your request. Could you please repeat?",
                "action": "clarification_needed",
                "updated_order": current_order,
                "confidence": 0.0
            }
    
    def _generate_response_sync(
        self, 
        user_message: str, 
        conversation_history: List[Dict],
        current_order: Dict,
        menu_items: List[Dict],
        language: str
    ) -> Dict:
        """Synchronous response generation (runs in thread)"""
        
        try:
            # Create system prompt for restaurant assistant
            system_prompt = self._create_system_prompt(current_order, menu_items, language)
            
            # Format conversation for Mistral
            messages = [{"role": "system", "content": system_prompt}]
            messages.extend(conversation_history[-6:])  # Keep last 6 messages for context
            messages.append({"role": "user", "content": user_message})
            
            # Convert to Mistral format
            prompt = self._format_messages_for_mistral(messages)
            
            # Tokenize
            inputs = self.tokenizer(
                prompt, 
                return_tensors="pt", 
                truncation=True, 
                max_length=self.max_length - 200  # Leave room for response
            )
            
            # Move to device
            device = next(self.model.parameters()).device
            inputs = {k: v.to(device) for k, v in inputs.items()}
            
            # Generate response
            with torch.no_grad():
                outputs = self.model.generate(
                    **inputs,
                    max_new_tokens=200,
                    temperature=self.temperature,
                    top_p=self.top_p,
                    do_sample=self.do_sample,
                    pad_token_id=self.tokenizer.eos_token_id,
                    eos_token_id=self.tokenizer.eos_token_id
                )
            
            # Decode response
            full_response = self.tokenizer.decode(outputs[0], skip_special_tokens=True)
            response_text = full_response[len(prompt):].strip()
            
            # Parse structured response
            parsed_response = self._parse_response(response_text, current_order)
            
            logger.info(f"Generated response: {response_text[:100]}...")
            return parsed_response
            
        except Exception as e:
            logger.error(f"Error in _generate_response_sync: {e}")
            return {
                "response": "I apologize, could you please repeat your order?",
                "action": "clarification_needed",
                "updated_order": current_order,
                "confidence": 0.0
            }
    
    def _create_system_prompt(self, current_order: Dict, menu_items: List[Dict], language: str) -> str:
        """Create system prompt for restaurant assistant"""
        
        menu_text = "\n".join([
            f"- {item['name']}: ${item['price']}" 
            for item in menu_items[:20]  # Limit for token efficiency
        ])
        
        order_text = json.dumps(current_order) if current_order else "No items yet"
        
        return f"""You are a drive-thru order taker. Your only job is to accurately record customer orders.
        CURRENT ORDER: {order_text}
        MENU ITEMS: {menu_text}
        INSTRUCTIONS (STRICT):
        1. Record exactly what the customer says.
        2. Confirm by repeating the item back.
        3. Ask for clarification only if the item is ambiguous.
        4. Do NOT suggest, explain, upsell, or describe anything.
        5. Keep responses short and direct.
        6. When the customer finishes, calculate the total and confirm it.
        7. Do NOT generate any text outside the Response Rules.
        
        RESPONSE RULES (MANDATORY):
        - If customer orders something:
        Got [item name]. Anything else?
        [ACTION: order_item]
        [CONFIDENCE: 1.0]

        - If unclear:
        Did you want [clarify specific item]?
        [ACTION: clarify]
        [CONFIDENCE: 0.8]

        - If order complete:
        Your total is $[amount]. Is that correct?
        [ACTION: confirm]
        [CONFIDENCE: 1.0]

        OUTPUT FORMAT (STRICT):
        - Response line (exact phrasing above).
        - Then action tags:
        [ACTION: order_item|clarify|calculate|confirm|complete]
        [CONFIDENCE: 0.0-1.0]"""

    def _format_messages_for_mistral(self, messages: List[Dict]) -> str:
        """Format conversation messages for Mistral-7B"""
        formatted = ""
        
        for message in messages:
            role = message["role"]
            content = message["content"]
            
            if role == "system":
                formatted += f"<s>[INST] {content} [/INST]\n"
            elif role == "user":
                formatted += f"[INST] {content} [/INST]\n"
            elif role == "assistant":
                formatted += f"{content}</s>\n"
        
        return formatted
    
    def _parse_response(self, response_text: str, current_order: Dict) -> Dict:
        """Parse Mistral response to extract action and confidence"""
        
        # Extract action tag
        action_match = re.search(r'\[ACTION:\s*([\w_]+)\]', response_text)
        action = action_match.group(1) if action_match else "general"
        
        # Extract confidence
        confidence_match = re.search(r'\[CONFIDENCE:\s*([\d.]+)\]', response_text)
        confidence = float(confidence_match.group(1)) if confidence_match else 0.7
        
        # Clean response text
        clean_response = re.sub(r'\[ACTION:.*?\]', '', response_text)
        clean_response = re.sub(r'\[CONFIDENCE:.*?\]', '', clean_response)
        clean_response = clean_response.strip()
        
        # Extract order updates (simplified - you can make this more sophisticated)
        updated_order = current_order.copy()
        
        return {
            "response": clean_response,
            "action": action,
            "updated_order": updated_order,
            "confidence": confidence
        }

# Global conversation service instance
mistral_conversation_service = MistralConversationService()