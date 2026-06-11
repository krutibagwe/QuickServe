import torch
from transformers import pipeline
import asyncio
from typing import Optional, Tuple, Dict, List
import logging
import time
from app.config import settings
from services.custom_asr_service import custom_asr_service
import whisper

logger = logging.getLogger(__name__)

class MLService:
    def __init__(self):
        self.whisper_model = None
        self.intent_classifier = None
        self.entity_extractor = None
        self.is_initialized = False
        self.use_custom_asr = True  # Use custom ASR for better Indian accent recognition
        
    async def initialize(self):
        """Initialize all ML models"""
        try:
            logger.info("Initializing ML models...")
            
            # Initialize custom Indian accent ASR
            if self.use_custom_asr:
                try:
                    await custom_asr_service.initialize()
                    logger.info("Custom Indian accent ASR model loaded successfully")
                except Exception as e:
                    logger.warning(f"Failed to load custom ASR model: {e}")
                    logger.info("Falling back to Whisper...")
                    self.use_custom_asr = False
            
            # Initialize Whisper as fallback
            if not self.use_custom_asr:
                logger.info(f"Loading Whisper model: {settings.WHISPER_MODEL_SIZE}")
                self.whisper_model = whisper.load_model(
                    settings.WHISPER_MODEL_SIZE,
                    download_root=settings.HUGGINGFACE_CACHE_DIR
                )
            
            # Load intent classifier for restaurant orders
            # This should be replaced with your teammate's restaurant-specific intent model
            logger.info("Loading restaurant intent classifier...")
            self.intent_classifier = pipeline(
                "text-classification",
                model="facebook/bart-large-mnli",
                device=0 if torch.cuda.is_available() else -1
            )
            
            # Load entity extractor for food items
            # This should be replaced with your teammate's restaurant-specific NER model
            logger.info("Loading restaurant entity extractor...")
            self.entity_extractor = pipeline(
                "ner",
                model="dbmdz/bert-large-cased-finetuned-conll03-english",
                aggregation_strategy="simple",
                device=0 if torch.cuda.is_available() else -1
            )
            
            self.is_initialized = True
            logger.info("ML models initialized successfully")
            
        except Exception as e:
            logger.error(f"Error initializing ML models: {e}")
            raise
    
    async def transcribe_audio(self, audio_path: str) -> Tuple[str, float]:
        """
        Transcribe audio using custom Indian accent ASR for better accuracy
        """
        if not self.is_initialized:
            await self.initialize()
            
        start_time = time.time()
        
        try:
            if self.use_custom_asr:
                # Use custom ASR for better Indian accent recognition
                logger.info("Using custom Indian accent ASR for transcription")
                transcription, processing_time = await custom_asr_service.transcribe_audio_file(audio_path)
                
                # Post-process transcription for restaurant domain
                transcription = self._apply_restaurant_post_processing(transcription)
                
                total_time = time.time() - start_time
                logger.info(f"Custom ASR transcription completed in {total_time:.2f}s: '{transcription[:50]}...'")
                return transcription, total_time
                
            else:
                # Fallback to Whisper
                logger.info("Using Whisper model for transcription")
                result = self.whisper_model.transcribe(audio_path)
                transcription = result["text"].strip()
                
                # Apply same post-processing
                transcription = self._apply_restaurant_post_processing(transcription)
                
                processing_time = time.time() - start_time
                logger.info(f"Whisper transcription completed in {processing_time:.2f}s: '{transcription[:50]}...'")
                return transcription, processing_time
                
        except Exception as e:
            logger.error(f"Error transcribing audio: {e}")
            
            # Try fallback if custom ASR fails
            if self.use_custom_asr:
                logger.info("Custom ASR failed, trying Whisper fallback...")
                try:
                    if not self.whisper_model:
                        self.whisper_model = whisper.load_model(settings.WHISPER_MODEL_SIZE)
                    
                    result = self.whisper_model.transcribe(audio_path)
                    transcription = result["text"].strip()
                    transcription = self._apply_restaurant_post_processing(transcription)
                    processing_time = time.time() - start_time
                    
                    logger.info(f"Whisper fallback successful in {processing_time:.2f}s")
                    return transcription, processing_time
                    
                except Exception as fallback_error:
                    logger.error(f"Whisper fallback also failed: {fallback_error}")
                    raise
            else:
                raise
    
    def _apply_restaurant_post_processing(self, transcription: str) -> str:
        """
        Apply restaurant-specific post-processing to improve transcription
        This compensates for the fact that ASR model wasn't trained on restaurant data
        """
        text = transcription.lower().strip()
        
        # Common pronunciation corrections for Indian English in restaurant context
        corrections = {
            # Food items - common mispronunciations
            "pizza": ["piza", "peeza", "pitza", "pitsa"],
            "burger": ["berger", "burgur", "bogger", "barger"],
            "chicken": ["chiken", "chikken", "chikin", "chicken"],
            "mutton": ["matan", "mattan", "muton"],
            "paneer": ["panier", "paner", "panir"],
            "biryani": ["biriyani", "briyani", "biryaani"],
            "samosa": ["samoja", "samosaa"],
            "dosa": ["dosaa", "dosha"],
            "idli": ["idly", "idlee"],
            "vada": ["wada", "vadaa"],
            "chole": ["choley", "chhole"],
            "masala": ["masaala", "masla"],
            "tandoori": ["tanduri", "tandoori"],
            "naan": ["nan", "naan"],
            "roti": ["rooti", "rotee"],
            "dal": ["daal", "dhaal"],
            "curry": ["curri", "kari"],
            
            # Beverages
            "coffee": ["coffe", "cofee", "koffee", "kafi"],
            "tea": ["tee", "chai"],
            "lassi": ["lasi", "lasee"],
            "juice": ["joos", "juce"],
            
            # Numbers - Indian English pronunciation
            "one": ["von", "wan"],
            "two": ["too", "tu"],
            "three": ["tree", "tri"],
            "four": ["for", "faar"],
            "five": ["faiv", "paanch"],  # Sometimes people say Hindi numbers
            "six": ["siks", "chha"],
            "seven": ["sevan", "saat"],
            "eight": ["ait", "aath"],
            "nine": ["nain", "nau"],
            "ten": ["tan", "das"],
            
            # Sizes and quantities
            "large": ["larg", "big", "bada"],
            "medium": ["mediam", "madhyam"],
            "small": ["smal", "chota"],
            "half": ["haaf", "aadha"],
            "full": ["ful", "poora"],
            "quarter": ["kwartar", "paav"],
            
            # Common order phrases
            "I want": ["i vant", "me chahiye"],
            "I would like": ["i vould like", "mujhe chahiye"],
            "please": ["plij", "please"],
            "without": ["vidout", "bina"],
            "with": ["vith", "ke saath"],
            "extra": ["ekstra", "jyada"],
            "less": ["les", "kam"],
            "more": ["mor", "zyada"],
            "spicy": ["spaisi", "teekha"],
            "sweet": ["sveet", "meetha"],
            "salty": ["salti", "namkeen"]
        }
        
        # Apply corrections
        for correct_word, variants in corrections.items():
            for variant in variants:
                # Use word boundaries to avoid partial replacements
                import re
                pattern = r'\b' + re.escape(variant) + r'\b'
                text = re.sub(pattern, correct_word, text)
        
        # Handle common Indian English grammar patterns
        text = self._fix_indian_english_grammar(text)
        
        return text.strip()
    
    def _fix_indian_english_grammar(self, text: str) -> str:
        """Fix common Indian English grammar patterns in restaurant orders"""
        
        # Common patterns in Indian English restaurant orders
        grammar_fixes = [
            # "Give me one pizza" -> "I want one pizza" 
            (r'\bgive me\b', 'i want'),
            
            # "Make it spicy" -> "make it spicy"
            (r'\bmake it\b', 'make it'),
            
            # "Put extra cheese" -> "add extra cheese"
            (r'\bput extra\b', 'add extra'),
            
            # "No onion" -> "no onions" / "without onions"
            (r'\bno onion\b', 'no onions'),
            (r'\bno tomato\b', 'no tomatoes'),
            
            # "How much for" -> "what is the price of"
            (r'\bhow much for\b', 'what is the price of'),
            
            # "Bill please" -> "can i get the bill please"
            (r'\bbill please\b', 'can i get the bill please'),
        ]
        
        for pattern, replacement in grammar_fixes:
            import re
            text = re.sub(pattern, replacement, text, flags=re.IGNORECASE)
        
        return text
    
    async def classify_intent(self, text: str) -> Tuple[str, float]:
        """Classify the intent - this should use your teammate's trained intent model"""
        if not self.is_initialized:
            await self.initialize()
        
        try:
            # Restaurant-specific intent labels
            candidate_labels = [
                "place new order",           # Customer wants to order food
                "add to existing order",     # Add items to current order
                "modify order",              # Change existing order items
                "remove from order",         # Remove items from order
                "cancel entire order",       # Cancel the whole order
                "ask about menu",            # Questions about available items
                "ask about price",           # Price inquiries
                "ask about ingredients",     # What's in the food
                "ask about availability",    # Is item available
                "ask for recommendations",   # Suggest something
                "request bill",              # Want to pay
                "complaint",                 # Something wrong
                "compliment",               # Positive feedback
                "general inquiry",          # Other questions
                "dietary restrictions"       # Vegan, vegetarian, allergies
            ]
            
            result = self.intent_classifier(text, candidate_labels)
            intent = result['labels'][0].replace(' ', '_')
            confidence = result['scores'][0]
            
            logger.info(f"Intent classified as: {intent} (confidence: {confidence:.2f})")
            return intent, confidence
            
        except Exception as e:
            logger.error(f"Error classifying intent: {e}")
            return "general_inquiry", 0.0
    
    def extract_entities(self, text: str) -> Dict[str, List[str]]:
        """
        Extract entities - enhanced for Indian restaurant context
        This should eventually use your teammate's trained NER model
        """
        try:
            # Use NER model for person names, locations, etc.
            ner_results = self.entity_extractor(text)
            
            # Initialize entity categories for restaurant orders
            entities = {
                "food_items": [],
                "beverages": [],
                "quantities": [],
                "sizes": [],
                "modifiers": [],
                "dietary_preferences": [],
                "special_instructions": [],
                "price_mentions": []
            }
            
            # Extract quantities (numbers and words)
            import re
            quantity_patterns = [
                r'\b(\d+)\b',  # digits
                r'\b(one|two|three|four|five|six|seven|eight|nine|ten)\b',  # English numbers
                r'\b(ek|do|teen|char|paanch|chha|saat|aath|nau|das)\b',  # Hindi numbers
                r'\b(half|quarter|full)\b',  # fractions
                r'\b(aadha|paav|poora)\b'  # Hindi fractions
            ]
            
            for pattern in quantity_patterns:
                matches = re.findall(pattern, text.lower())
                entities["quantities"].extend(matches)
            
            # Extract food items using comprehensive keyword matching
            food_keywords = {
                "pizza": ["pizza", "piza", "peeza"],
                "burger": ["burger", "berger", "burgur"],
                "sandwich": ["sandwich", "sandwitch"],
                "biryani": ["biryani", "biriyani", "briyani"],
                "chicken": ["chicken", "chiken", "murgi"],
                "mutton": ["mutton", "matan", "bakra"],
                "paneer": ["paneer", "panier"],
                "dal": ["dal", "daal", "dhaal"],
                "rice": ["rice", "chawal"],
                "roti": ["roti", "rooti", "chapati"],
                "naan": ["naan", "nan"],
                "dosa": ["dosa", "dosaa"],
                "idli": ["idli", "idly"],
                "samosa": ["samosa", "samoja"],
                "vada": ["vada", "wada"],
                "curry": ["curry", "curri", "sabzi"],
                "salad": ["salad", "salaat"]
            }
            
            beverage_keywords = {
                "tea": ["tea", "chai", "tee"],
                "coffee": ["coffee", "coffe", "kafi"],
                "lassi": ["lassi", "lasi"],
                "juice": ["juice", "joos", "ras"],
                "water": ["water", "paani"],
                "soda": ["soda", "cold drink"],
                "milk": ["milk", "doodh"]
            }
            
            text_lower = text.lower()
            
            # Find food items
            for standard_name, variants in food_keywords.items():
                for variant in variants:
                    if variant in text_lower:
                        if standard_name not in entities["food_items"]:
                            entities["food_items"].append(standard_name)
            
            # Find beverages
            for standard_name, variants in beverage_keywords.items():
                for variant in variants:
                    if variant in text_lower:
                        if standard_name not in entities["beverages"]:
                            entities["beverages"].append(standard_name)
            
            # Extract sizes
            size_keywords = ["large", "medium", "small", "big", "bada", "chota"]
            for size in size_keywords:
                if size in text_lower:
                    entities["sizes"].append(size)
            
            # Extract modifiers
            modifier_keywords = [
                "spicy", "teekha", "mild", "sweet", "meetha", 
                "extra", "jyada", "less", "kam", "no", "without", "bina",
                "with", "ke saath", "hot", "garam", "cold", "thanda"
            ]
            for modifier in modifier_keywords:
                if modifier in text_lower:
                    entities["modifiers"].append(modifier)
            
            # Extract dietary preferences
            dietary_keywords = [
                "vegetarian", "veg", "shakahari",
                "non-vegetarian", "non-veg", "mansahari",
                "vegan", "jain", "no onion", "no garlic"
            ]
            for dietary in dietary_keywords:
                if dietary in text_lower:
                    entities["dietary_preferences"].append(dietary)
            
            # Remove duplicates
            for key in entities:
                entities[key] = list(set(entities[key]))
            
            logger.info(f"Extracted entities: {entities}")
            return entities
            
        except Exception as e:
            logger.error(f"Error extracting entities: {e}")
            return {
                "food_items": [],
                "beverages": [],
                "quantities": [],
                "sizes": [],
                "modifiers": [],
                "dietary_preferences": [],
                "special_instructions": [],
                "price_mentions": []
            }
    
    async def process_text(self, text: str) -> Dict:
        """Process text to extract order information"""
        start_time = time.time()
        
        try:
            # Classify intent
            intent, confidence = await self.classify_intent(text)
            
            # Extract entities
            entities = self.extract_entities(text)
            
            processing_time = time.time() - start_time
            
            return {
                "intent": intent,
                "entities": entities,
                "raw_text": text,
                "confidence": confidence,
                "processing_time": processing_time
            }
            
        except Exception as e:
            logger.error(f"Error processing text: {e}")
            raise

# Global ML service instance
ml_service = MLService()