import yaml
import random
import re
import copy
import sys

# Load file
filepath = r"c:\Users\tanma\Desktop\QuickServe\rasa\data\nlu.yml"

try:
    with open(filepath, 'r', encoding='utf-8') as f:
        original_text = f.read()
except FileNotFoundError:
    print("nlu.yml not found.")
    sys.exit(1)

# Basic items list from QuickServe menu (extracted from typical quick-serve/KFC like menu present in the provided context)
ITEMS = [
    "Veg Zinger Burger", "Double Chicken Zinger", "Tandoori Zinger Burger", 
    "Classic Chicken Burger", "Zinger Burger Box", "Veg Zinger Box",
    "Chicken Popcorn (Large)", "2 Pc Hot & Crispy Chicken",
    "Ultimate Savings Bucket",
    "Large Fries", "French Fries",
    "Pepsi", "Chocolate Sundae", "Cold Coffee"
]

CATEGORIES = [
    "burgers", "beverages", "sides", "desserts", "chicken", "combo", "snacks", "value meals", "buckets"
]

NOISE_WORDS = ["uh", "um", "hmm", "like", "you know", "i mean", "so", "actually", "basically", "literally"]

def add_noise(phrase):
    if random.random() < 0.3:
        phrase = f"{random.choice(NOISE_WORDS)} {phrase}"
    if random.random() < 0.2:
        parts = phrase.split()
        if len(parts) > 2:
            idx = random.randint(1, len(parts)-1)
            parts.insert(idx, random.choice(NOISE_WORDS))
            phrase = " ".join(parts)
    return phrase

def add_typo(phrase):
    if random.random() < 0.1 and len(phrase) > 5:
        idx = random.randint(0, len(phrase)-2)
        chars = list(phrase)
        chars[idx], chars[idx+1] = chars[idx+1], chars[idx]
        phrase = "".join(chars)
    return phrase

# Intent generators
def generate_greet():
    bases = ["hi", "hello", "hey", "good morning", "good evening", "good afternoon", "howdy", "what's up", "hey there", "hi there", "hola", "yo", "sup", "heya", "hello there", "hi I'd like to order", "hey can I place an order", "start", "begin"]
    res = []
    for _ in range(100):
        res.append(add_typo(add_noise(random.choice(bases))))
    return res

def generate_goodbye():
    bases = ["bye", "goodbye", "see you", "that's all thanks", "I'm done", "thanks bye", "have a good day", "I'll go now", "ok thanks bye", "cheers", "take care", "later", "see ya", "thank you goodbye", "all good bye", "I think that's everything bye", "end", "stop", "finish"]
    res = []
    for _ in range(100):
        res.append(add_typo(add_noise(random.choice(bases))))
    return res

def generate_affirm():
    bases = ["yes", "yeah", "yep", "yup", "sure", "correct", "that's right", "definitely", "absolutely", "ok", "okay", "sounds good", "perfect", "exactly", "right", "yes please", "go ahead", "that works", "confirmed", "all good", "of course", "looks good", "do it", "make it so"]
    res = []
    for _ in range(100):
        res.append(add_typo(add_noise(random.choice(bases))))
    return res

def generate_deny():
    bases = ["no", "nope", "no thanks", "not really", "that's wrong", "incorrect", "nah", "no way", "never mind", "not that", "skip it", "negative", "no need", "that's okay", "I'm fine", "don't do that", "stop it", "abort"]
    res = []
    for _ in range(100):
        res.append(add_typo(add_noise(random.choice(bases))))
    return res

def generate_ask_full_menu():
    bases = ["show me the menu", "what's on the menu", "what do you have", "show menu", "menu please", "what can I order", "what do you serve", "let me see the menu", "what are the options", "show me everything you have", "what's available", "can I see the full menu", "give me the menu", "I want to look at the menu", "pull up the menu", "display menu", "list menu"]
    res = []
    for _ in range(100):
        res.append(add_typo(add_noise(random.choice(bases))))
    return res

def generate_ask_category_menu():
    templates = [
        "what [{cat}](category) do you have",
        "show me your [{cat}](category)",
        "what [{cat}](category) are available",
        "any [{cat}](category)",
        "what [{cat}](category) items do you have",
        "show me the [{cat}](category) options",
        "what are your [{cat}](category) options",
        "list your [{cat}](category)",
        "what [{cat}](category) do you offer",
        "do you have [{cat}](category) options",
        "tell me about your [{cat}](category)",
        "what [{cat}](category) do you carry",
        "can i get some [{cat}](category)",
        "i want to see the [{cat}](category)"
    ]
    res = []
    for _ in range(100):
        cat = random.choice(CATEGORIES)
        t = random.choice(templates).format(cat=cat)
        res.append(add_typo(add_noise(t)))
    return res

def generate_ask_item_details():
    templates = [
        "what's in the [{item}](item_name)",
        "tell me about the [{item}](item_name)",
        "what does the [{item}](item_name) include",
        "describe the [{item}](item_name)",
        "what comes with the [{item}](item_name)",
        "what's inside the [{item}](item_name)",
        "ingredients in [{item}](item_name)",
        "what is the [{item}](item_name)",
        "is the [{item}](item_name) spicy",
        "how big is the [{item}](item_name)",
        "is [{item}](item_name) a snack or main",
        "what sides come with the [{item}](item_name)",
        "explain [{item}](item_name) to me"
    ]
    res = []
    for _ in range(100):
        item = random.choice(ITEMS)
        t = random.choice(templates).format(item=item)
        res.append(add_typo(add_noise(t)))
    return res

def generate_ask_price():
    templates = [
        "how much is the [{item}](item_name)",
        "price of [{item}](item_name)",
        "what does the [{item}](item_name) cost",
        "how much for a [{item}](item_name)",
        "what's the price of [{item}](item_name)",
        "cost of [{item}](item_name)",
        "how expensive is the [{item}](item_name)",
        "[{item}](item_name) price please",
        "how much is [{item}](item_name)",
        "price check on [{item}](item_name)",
        "how much do [{item}](item_name) cost"
    ]
    res = []
    for _ in range(100):
        item = random.choice(ITEMS)
        t = random.choice(templates).format(item=item)
        res.append(add_typo(add_noise(t)))
    return res

def generate_ask_recommendation():
    bases = [
        "what do you recommend", "what's your best seller", "what's popular", "what should I try", "any suggestions", 
        "what's good here", "what's your favorite", "what do most people order", "what's the most ordered item", 
        "surprise me", "what's trending", "what would you suggest", "what's a good combo", "any deals I should know about", 
        "what's the crowd favorite"
    ]
    res = []
    for _ in range(100):
        res.append(add_typo(add_noise(random.choice(bases))))
    return res

def generate_add_item():
    templates = [
        "I want a [{item}](item_name)",
        "give me [{qty}](quantity) [{item}](item_name)",
        "add a [{item}](item_name)",
        "I'd like [{item}](item_name)",
        "can I get a [{item}](item_name)",
        "[{qty}](quantity) [{item}](item_name) please",
        "add [{item}](item_name) to my order",
        "I'll have a [{item}](item_name)",
        "bring me [{qty}](quantity) [{item}](item_name)",
        "put [{qty}](quantity) [{item}](item_name) in my cart",
        "we want [{qty}](quantity) [{item}](item_name)"
    ]
    res = []
    for _ in range(150):
        item = random.choice(ITEMS)
        qty = random.choice(["1", "2", "3", "4", "5", "one", "two", "three", "four", "five"])
        t = random.choice(templates).format(item=item, qty=qty)
        res.append(add_typo(add_noise(t)))
    return res

def generate_remove_item():
    templates = [
        "remove the [{item}](item_name)",
        "take out the [{item}](item_name)",
        "I don't want the [{item}](item_name) anymore",
        "cancel the [{item}](item_name)",
        "delete [{item}](item_name) from my order",
        "drop the [{item}](item_name)",
        "actually take off the [{item}](item_name)",
        "remove [{qty}](quantity) [{item}](item_name)"
    ]
    res = []
    for _ in range(100):
        item = random.choice(ITEMS)
        qty = random.choice(["1", "2"])
        t = random.choice(templates).format(item=item, qty=qty)
        res.append(add_typo(add_noise(t)))
    return res

def generate_modify_item():
    templates = [
        "change my [{item}](item_name) to [{new_qty}](quantity)",
        "make that [{new_qty}](quantity) [{item}](item_name)",
        "update [{item}](item_name) quantity to [{new_qty}](quantity)",
        "i need [{new_qty}](quantity) [{item}](item_name) instead"
    ]
    res = []
    for _ in range(100):
        item = random.choice(ITEMS)
        new_qty = random.choice(["1", "2", "3", "4", "5", "one", "two", "three", "four", "five"])
        t = random.choice(templates).format(item=item, new_qty=new_qty)
        res.append(add_typo(add_noise(t)))
    return res

def generate_replace_item():
    templates = [
        "replace the [{old_item}](old_item) with [{new_item}](new_item)",
        "swap [{old_item}](old_item) for [{new_item}](new_item)",
        "instead of [{old_item}](old_item) give me [{new_item}](new_item)",
        "change [{old_item}](old_item) to [{new_item}](new_item)"
    ]
    res = []
    for _ in range(100):
        old_item = random.choice(ITEMS)
        new_item = random.choice(ITEMS)
        while old_item == new_item:
            new_item = random.choice(ITEMS)
        t = random.choice(templates).format(old_item=old_item, new_item=new_item)
        res.append(add_typo(add_noise(t)))
    return res

def generate_fallback():
    # just in case
    return ["what", "huh", "i don't know", "repeat", "pardon"]

INTENT_MAP = {
    "greet": generate_greet,
    "goodbye": generate_goodbye,
    "affirm": generate_affirm,
    "deny": generate_deny,
    "ask_full_menu": generate_ask_full_menu,
    "ask_category_menu": generate_ask_category_menu,
    "ask_item_details": generate_ask_item_details,
    "ask_price": generate_ask_price,
    "ask_recommendation": generate_ask_recommendation,
    "add_item": generate_add_item,
    "remove_item": generate_remove_item,
    "modify_item": generate_modify_item,
    "replace_item": generate_replace_item,
}

lines = original_text.split('\n')
new_lines = []
i = 0
current_intent = None
examples_buffer = []

def flush_intent():
    if not current_intent:
        return
    # Add generated examples to buffer
    gen_func = INTENT_MAP.get(current_intent)
    new_ex = []
    if gen_func:
        new_ex = gen_func()
    
    # deduplicate but keep order mostly
    existing = set([e.strip("- \r") for e in examples_buffer])
    for ex in new_ex:
        if ex not in existing:
            examples_buffer.append(f"    - {ex}")
            existing.add(ex)
            
    for ex in examples_buffer:
        new_lines.append(ex)

in_examples = False

while i < len(lines):
    line = lines[i]
    m = re.match(r'^\s*-\s*intent:\s*(\w+)', line)
    if m:
        if current_intent:
            flush_intent()
        current_intent = m.group(1)
        examples_buffer = []
        new_lines.append(line)
        i += 1
        continue
        
    m2 = re.match(r'^\s*examples:\s*\|?', line)
    if m2 and current_intent:
        new_lines.append(line)
        in_examples = True
        i += 1
        continue
        
    if in_examples:
        # Check if we exited examples (empty line or next intent or some other root level key)
        if not line.strip() or line.startswith('- ') or line.startswith('#'):
            if line.strip().startswith('- ') and not line.startswith('    -'):
                 # It's a new intent or something else top-level
                 in_examples = False
                 flush_intent()
                 current_intent = None
                 new_lines.append(line)
            else:
                if line.strip().startswith('- '):
                    examples_buffer.append(line)
                else:
                    if not line.strip():
                        pass
                    # If it's something else we just append
            i += 1
            if not in_examples: continue
        else:
            examples_buffer.append(line)
            i += 1
    else:
        new_lines.append(line)
        i += 1

if current_intent:
    flush_intent()

with open(filepath, 'w', encoding='utf-8') as f:
    f.write('\n'.join(new_lines))

print("nlu.yml expanded successfully.")

