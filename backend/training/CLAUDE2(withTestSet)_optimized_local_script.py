# Optimized Whisper Fine-tuning Script for Local RTX 4070 16GB
import os
import torch
import warnings
from datasets import load_dataset, DatasetDict, Audio
from transformers import (
    WhisperFeatureExtractor, WhisperTokenizer, WhisperProcessor,
    WhisperForConditionalGeneration, Seq2SeqTrainingArguments, Seq2SeqTrainer
)
from peft import LoraConfig, get_peft_model, prepare_model_for_kbit_training
from audiomentations import Compose, AddGaussianNoise, TimeStretch, PitchShift, Gain
import evaluate
from dataclasses import dataclass
from typing import Any, Dict, List, Union
import numpy as np

# === CONFIGURATION ===
# GPU and Memory Optimization
os.environ["CUDA_VISIBLE_DEVICES"] = "0"
torch.backends.cudnn.benchmark = True  # Optimize for consistent input sizes
torch.backends.cuda.matmul.allow_tf32 = True  # Use TF32 for better performance on RTX cards

# Model Configuration
model_name_or_path = "openai/whisper-large-v2"
language = "English"
language_abbr = "default"
task = "transcribe"
dataset_name = "tannmayy14/Quickserve_Indian_english_asr"

# Training Configuration - Optimized for RTX 4070 16GB
BATCH_SIZE = 16  # Increased from 8 due to more VRAM
GRADIENT_ACCUMULATION = 2  # Effective batch size = 32
LEARNING_RATE = 1e-4  # Slightly higher for faster convergence
NUM_EPOCHS = 5  # More epochs for better results
NUM_WORKERS = 8  # Utilize your CPU cores for data loading
SAVE_STRATEGY = "steps"
SAVE_STEPS = 500
EVAL_STEPS = 500
LOGGING_STEPS = 50

print(f"PyTorch version: {torch.__version__}")
print(f"CUDA available: {torch.cuda.is_available()}")
if torch.cuda.is_available():
    print(f"GPU: {torch.cuda.get_device_name()}")
    print(f"VRAM: {torch.cuda.get_device_properties(0).total_memory / 1e9:.1f} GB")

# === AUTHENTICATION (Local version - use token file) ===
# Create a file called 'hf_token.txt' with your HuggingFace token
try:
    with open('hf_token.txt', 'r') as f:
        hf_token = f.read().strip()
    from huggingface_hub import login
    login(token=hf_token)
    print("Authenticated with HuggingFace Hub")
except FileNotFoundError:
    print("Warning: hf_token.txt not found. Manual authentication may be required.")
    # Uncomment the line below if you want interactive login
    # from huggingface_hub import notebook_login; notebook_login()

# === DATA LOADING ===
print("Loading dataset...")
common_voice = DatasetDict()
common_voice["train"] = load_dataset(dataset_name, language_abbr, split="train")
common_voice["validation"] = load_dataset(dataset_name, language_abbr, split="validation")
common_voice["test"] = load_dataset(dataset_name, language_abbr, split="test")

print("Dataset loaded:")
print(common_voice)

# Remove unnecessary columns
common_voice = common_voice.remove_columns(["accent", "dataset_source"])

# === MODEL COMPONENTS ===
print("Loading model components...")
feature_extractor = WhisperFeatureExtractor.from_pretrained(model_name_or_path)
tokenizer = WhisperTokenizer.from_pretrained(model_name_or_path, language=language, task=task)
processor = WhisperProcessor.from_pretrained(model_name_or_path, language=language, task=task)

# === DATA PREPROCESSING ===
# Cast audio to 16kHz
common_voice = common_voice.cast_column("audio", Audio(sampling_rate=16000))

# Enhanced data augmentation for local training
augment_train = Compose([
    AddGaussianNoise(min_amplitude=0.001, max_amplitude=0.015, p=0.5),
    TimeStretch(min_rate=0.85, max_rate=1.15, p=0.6),
    PitchShift(min_semitones=-2, max_semitones=2, p=0.4),
    Gain(min_gain_db=-8, max_gain_db=8, p=0.6),
])

# Light augmentation for validation (optional)
augment_val = Compose([
    AddGaussianNoise(min_amplitude=0.001, max_amplitude=0.005, p=0.2),
    Gain(min_gain_db=-3, max_gain_db=3, p=0.3),
])

def prepare_dataset(batch, is_train=True, apply_augmentation=True):
    """Enhanced dataset preparation with better error handling"""
    try:
        audio = batch["audio"]["array"]
        sr = batch["audio"]["sampling_rate"]
        
        # Apply data augmentation
        if is_train and apply_augmentation:
            audio = augment_train(samples=audio, sample_rate=sr)
        elif not is_train and apply_augmentation:
            audio = augment_val(samples=audio, sample_rate=sr)
        
        # Compute input features
        batch["input_features"] = feature_extractor(
            audio, sampling_rate=sr, padding=True
        ).input_features[0]
        
        # Tokenize labels
        batch["labels"] = tokenizer(batch["text"]).input_ids
        
        return batch
    except Exception as e:
        print(f"Error processing batch: {e}")
        # Return empty batch to skip problematic samples
        batch["input_features"] = np.zeros((80, 3000))  # Default spectrogram shape
        batch["labels"] = [tokenizer.pad_token_id]
        return batch

# Process datasets with more workers for speed
print("Processing datasets...")
common_voice["train"] = common_voice["train"].map(
    lambda batch: prepare_dataset(batch, is_train=True),
    num_proc=NUM_WORKERS,
    remove_columns=common_voice.column_names["train"],
    desc="Processing train set"
)

common_voice["validation"] = common_voice["validation"].map(
    lambda batch: prepare_dataset(batch, is_train=False),
    num_proc=NUM_WORKERS,
    remove_columns=common_voice.column_names["validation"],
    desc="Processing validation set"
)

common_voice["test"] = common_voice["test"].map(
    lambda batch: prepare_dataset(batch, is_train=False, apply_augmentation=False),
    num_proc=NUM_WORKERS,
    remove_columns=common_voice.column_names["test"],
    desc="Processing test set"
)

# === DATA COLLATOR ===
@dataclass
class DataCollatorSpeechSeq2SeqWithPadding:
    processor: Any
    
    def __call__(self, features: List[Dict[str, Union[List[int], torch.Tensor]]]) -> Dict[str, torch.Tensor]:
        input_features = [{"input_features": feature["input_features"]} for feature in features]
        batch = self.processor.feature_extractor.pad(input_features, return_tensors="pt")
        
        label_features = [{"input_ids": feature["labels"]} for feature in features]
        labels_batch = self.processor.tokenizer.pad(label_features, return_tensors="pt")
        
        labels = labels_batch["input_ids"].masked_fill(labels_batch.attention_mask.ne(1), -100)
        
        if (labels[:, 0] == self.processor.tokenizer.bos_token_id).all().cpu().item():
            labels = labels[:, 1:]
            
        batch["labels"] = labels
        return batch

data_collator = DataCollatorSpeechSeq2SeqWithPadding(processor=processor)

# === METRICS ===
metric = evaluate.load("wer")

def compute_metrics(pred):
    """Robust compute_metrics function"""
    pred_ids = pred.predictions
    label_ids = pred.label_ids
    
    # Handle logits vs token IDs
    if len(pred_ids.shape) == 3:
        pred_ids = pred_ids.argmax(axis=-1)
    
    # Replace -100 with pad_token_id
    label_ids = np.where(label_ids != -100, label_ids, tokenizer.pad_token_id)
    
    # Decode predictions and labels
    pred_str = tokenizer.batch_decode(pred_ids, skip_special_tokens=True)
    label_str = tokenizer.batch_decode(label_ids, skip_special_tokens=True)
    
    # Clean strings
    pred_str = [pred.strip() for pred in pred_str]
    label_str = [label.strip() for label in label_str]
    
    # Calculate WER
    wer = 100 * metric.compute(predictions=pred_str, references=label_str)
    
    return {"wer": wer}

# === MODEL SETUP ===
print("Loading and preparing model...")

# For RTX 4070 16GB, you can use mixed precision training
model = WhisperForConditionalGeneration.from_pretrained(
    model_name_or_path,
    load_in_8bit=True,  # Keep 8-bit for memory efficiency
    device_map="auto",
    torch_dtype=torch.float16  # Use FP16 for better performance
)

model.config.forced_decoder_ids = None
model.config.suppress_tokens = []

# Prepare for k-bit training
model = prepare_model_for_kbit_training(model)

# LoRA Configuration - Enhanced for local training
config = LoraConfig(
    r=64,  # Increased rank for better capacity
    lora_alpha=128,  # Increased alpha
    target_modules=["q_proj", "v_proj", "k_proj", "out_proj"],  # More target modules
    lora_dropout=0.1,  # Slightly higher dropout for regularization
    bias="none"
)

model = get_peft_model(model, config)
model.print_trainable_parameters()

# === TRAINING ARGUMENTS ===
training_args = Seq2SeqTrainingArguments(
    output_dir="./whisper-finetuned-local",
    per_device_train_batch_size=BATCH_SIZE,
    per_device_eval_batch_size=BATCH_SIZE,
    gradient_accumulation_steps=GRADIENT_ACCUMULATION,
    learning_rate=LEARNING_RATE,
    warmup_steps=100,
    num_train_epochs=NUM_EPOCHS,
    
    # Evaluation and Saving
    eval_strategy="steps",
    eval_steps=EVAL_STEPS,
    save_strategy=SAVE_STRATEGY,
    save_steps=SAVE_STEPS,
    save_total_limit=3,
    load_best_model_at_end=True,
    metric_for_best_model="wer",
    greater_is_better=False,
    
    # Performance optimization
    fp16=True,  # Use mixed precision
    dataloader_num_workers=4,  # Parallel data loading
    dataloader_pin_memory=True,  # Faster GPU transfer
    
    # Logging
    logging_strategy="steps",
    logging_steps=LOGGING_STEPS,
    report_to=["tensorboard"],  # Use TensorBoard for monitoring
    
    # Generation settings (commented out to avoid issues)
    # predict_with_generate=True,
    generation_max_length=128,
    
    # Required for PEFT
    remove_unused_columns=False,
    label_names=["labels"],
    
    # Local settings
    push_to_hub=False,
    hub_model_id=None,
)

# === PROPER TRAIN/VAL/TEST SPLIT STRATEGY ===
# Combine train+validation for training, use test for final evaluation
print("Combining train and validation sets for training...")
from datasets import concatenate_datasets

# Combine train and validation for more training data
combined_train = concatenate_datasets([common_voice["train"], common_voice["validation"]])

# Create a small validation split from test set for monitoring
test_size = len(common_voice["test"])
val_size = min(200, test_size // 4)  # Use 1/4 of test set for validation, max 200 samples

validation_set = common_voice["test"].select(range(val_size))
final_test_set = common_voice["test"].select(range(val_size, test_size))

print(f"Training samples: {len(combined_train)}")
print(f"Validation samples (for monitoring): {len(validation_set)}")
print(f"Final test samples: {len(final_test_set)}")

# === EARLY STOPPING AND BEST MODEL TRACKING ===
from transformers import EarlyStoppingCallback

early_stopping = EarlyStoppingCallback(
    early_stopping_patience=3,  # Stop if no improvement for 3 evaluations
    early_stopping_threshold=0.01  # Minimum change to qualify as improvement
)

# === TRAINER SETUP ===
trainer = Seq2SeqTrainer(
    args=training_args,
    model=model,
    train_dataset=combined_train,  # Use combined dataset
    eval_dataset=validation_set,   # Small validation for monitoring
    data_collator=data_collator,
    compute_metrics=compute_metrics,
    tokenizer=processor.feature_extractor,
    callbacks=[early_stopping],    # Add early stopping
)

# Disable caching during training
model.config.use_cache = False

# === TRAINING ===
print("Starting training...")
print(f"Effective batch size: {BATCH_SIZE * GRADIENT_ACCUMULATION}")

try:
    # Train the model
    trainer.train()
    
    # Save the best model (automatically saved due to load_best_model_at_end=True)
    final_model_path = "./whisper-finetuned-final"
    trainer.save_model(final_model_path)
    processor.save_pretrained(final_model_path)
    
    print(f"Training completed! Model saved to {final_model_path}")
    
    # === COMPREHENSIVE TEST SET EVALUATION ===
    print("=" * 50)
    print("FINAL EVALUATION ON UNSEEN TEST SET")
    print("=" * 50)
    
    # Evaluate on the final test set
    test_results = trainer.evaluate(eval_dataset=final_test_set, metric_key_prefix="test")
    print(f"Final test WER: {test_results['test_wer']:.2f}%")
    
    # === DETAILED EVALUATION WITH EXAMPLES ===
    print("\nRunning detailed evaluation with sample predictions...")
    
    # Get some sample predictions
    sample_size = min(20, len(final_test_set))
    sample_indices = list(range(0, len(final_test_set), len(final_test_set) // sample_size))[:sample_size]
    
    predictions = trainer.predict(final_test_set.select(sample_indices))
    pred_ids = predictions.predictions
    
    if len(pred_ids.shape) == 3:
        pred_ids = pred_ids.argmax(axis=-1)
    
    # Decode sample predictions
    pred_strs = tokenizer.batch_decode(pred_ids, skip_special_tokens=True)
    
    # Get ground truth
    label_ids = predictions.label_ids
    label_ids = np.where(label_ids != -100, label_ids, tokenizer.pad_token_id)
    label_strs = tokenizer.batch_decode(label_ids, skip_special_tokens=True)
    
    # Print sample results
    print(f"\nSample predictions (showing {len(pred_strs)} examples):")
    print("-" * 80)
    for i, (pred, truth) in enumerate(zip(pred_strs, label_strs)):
        print(f"Example {i+1}:")
        print(f"Truth:      {truth.strip()}")
        print(f"Prediction: {pred.strip()}")
        print("-" * 40)
    
    # Save detailed results
    results_file = f"{final_model_path}/evaluation_results.txt"
    with open(results_file, 'w') as f:
        f.write(f"Final Test WER: {test_results['test_wer']:.2f}%\n")
        f.write(f"Total test samples: {len(final_test_set)}\n")
        f.write(f"Training samples used: {len(combined_train)}\n")
        f.write("\nSample Predictions:\n")
        f.write("-" * 80 + "\n")
        for i, (pred, truth) in enumerate(zip(pred_strs, label_strs)):
            f.write(f"Example {i+1}:\n")
            f.write(f"Truth:      {truth.strip()}\n")
            f.write(f"Prediction: {pred.strip()}\n")
            f.write("-" * 40 + "\n")
    
    print(f"Detailed results saved to {results_file}")
    
except KeyboardInterrupt:
    print("Training interrupted by user")
    # Save checkpoint
    trainer.save_model("./whisper-checkpoint-interrupted")
    
except Exception as e:
    print(f"Training failed with error: {e}")
    # Save what we have
    if hasattr(trainer, 'model'):
        trainer.save_model("./whisper-checkpoint-error")

print("Script completed!")