<p align="center">
	<img width="1600" height="800" alt="Quickserve" src="https://github.com/user-attachments/assets/d8057a1b-5ede-47aa-9d25-797aa9e32156" />
</p>

<p align="center">
	Voice-first restaurant ordering platform with real-time audio streaming, multilingual NLU, LLM responses, persistent MongoDB sessions, and payment handoff.
</p>

<p align="center">
  <img src="https://skillicons.dev/icons?i=python,fastapi,nextjs,react,typescript,mongodb&theme=dark" />
	<img width="48" height="48" src="https://img.icons8.com/color/48/chatgpt.png" alt="chatgpt"/>
	<img width="50" height="50" src="https://github.com/user-attachments/assets/562c410e-6e86-4a42-aa47-830a2b1b02d5" alt="artificial-intelligence"/>
	<img width="70" height="70" alt="rasa" src="https://github.com/user-attachments/assets/ca0e9ba7-7118-48ae-830c-0d8e0a671849" />

</p>

## Table of Contents

- [Project Overview](#project-overview)
- [Core Features](#core-features)
- [System Diagram](#system-diagram)
- [Tech Stack](#tech-stack)
- [Project Metrics](#project-metrics)
- [Architecture Flow](#architecture-flow)
- [Repository Structure](#repository-structure)
- [API and WebSocket Snapshot](#api-and-websocket-snapshot)
- [Installation and Setup Guide](#installation-and-setup-guide)
- [Environment Variables](#environment-variables)
- [Optional Rasa Server Setup](#optional-rasa-server-setup)
- [Verification Checklist](#verification-checklist)
- [Documentation Index](#documentation-index)

## Project Overview

QuickServe is an AI-powered, voice-first ordering system for restaurant workflows.
It combines speech recognition, NLU intent/entity parsing, response generation, cart/session persistence, and payment flow support in one stack.

The current active implementation includes:

- Real-time voice loop via `WS /ws/audio-stream`
- Whisper transcription for speech-to-text
- Rasa NLU parsing (`parse_message_multi`) with fallback behavior
- OpenRouter-powered conversational response generation
- MongoDB-backed menu, promotions, sessions, and order state
- Frontend voice dashboard in Next.js with payment popup handling

Primary runtime entrypoint: `backend/main_demo.py`

---

## Core Features

### Voice and Conversation

- Real-time audio streaming with WebSocket protocol
- VAD-based buffer processing and silence-triggered transcription
- Whisper transcription + language-aware processing
- Conversational order flow over voice and text
- Echo-prevention lifecycle for TTS playback (`tts_start` and `tts_end`)

### NLU and AI

- Rasa NLU integration for intents and entities
- Multi-intent support and actionable fallback strategy
- OpenRouter LLM for natural assistant responses
- Context-aware response generation based on authoritative cart/session state

### Data and Order Management

- MongoDB-backed persistent sessions
- Menu caching with deterministic item resolution
- Promotions and admin CRUD endpoints
- Order mutation support (add/remove/modify/clear)
- Session cleanup task for expired sessions

### Payment Flow

- Session-coupled payment creation and reuse
- Mock-safe payment mode by default
- Live provider abstraction (Razorpay and Stripe)
- Payment event propagation to frontend voice dashboard

### Frontend UX

- Next.js app with dedicated `/order` experience
- Live transcript, order, and response rendering
- Payment popup with mock confirmation support
- Responsive and animation-rich UI components

## System Diagram

<p align="center">
	<img width="5783" height="2660" alt="Quickserve_System_diagram" src="https://github.com/user-attachments/assets/b73758b1-15cc-4529-8e7a-d8136514036c" />
</p>

## Results & Metrics Summary

### ASR Performance Comparison

| Model                      | Word Error Rate (WER ↓) | Improvement |
|---------------------------|------------------------|-------------|
| Whisper Base              | 25.34%                 | —           |
| Whisper Large-v2          | 15.84%                 | ↑ 37.5%     |
| LoRA Fine-tuned Model     | **12.39%**             | ↑ 52.9% vs Base<br>↑ 21.8% vs Large-v2 |

### System Performance Metrics

| Metric                              | Value        |
|-------------------------------------|-------------|
| Avg Response Time                   | < 2.5s      |
| Order Understanding Accuracy        | > 93%       |
| Task Completion Rate (Fulfillment)  | > 90%       |

## Repository Structure

```text
QuickServe/
|-- backend/
|   |-- api/routes/              # HTTP and WebSocket route handlers
|   |-- services/                # Conversation, menu, payment, ASR, TTS services
|   |-- db/                      # MongoDB connection and indexes
|   |-- scripts/                 # Migration and utility scripts
|   |-- training/                # Training scripts and artifacts
|   |-- main_demo.py             # Primary runtime entrypoint
|   `-- main.py                  # Alternate entrypoint
|
|-- frontend/
|   |-- src/app/                 # Next.js app routes
|   |-- src/components/          # UI and voice components
|   |-- src/hooks/               # Audio and recorder hooks
|   `-- src/services/            # WebSocket audio client
|
|-- rasa/                        # Rasa NLU project (config/data/actions)
|-- documentation/               # Architecture, migration, and integration docs
|-- tools/                       # Utility scripts
`-- readme.md                    # Project README
```

---

## API and WebSocket Snapshot

### Core HTTP Endpoints (`backend/main_demo.py`)

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/` | Root service metadata |
| GET | `/api/health` | Health summary |
| GET | `/api/whisper-status` | Whisper status |
| GET | `/api/nlu/health` | Rasa adapter health |
| POST | `/api/nlu/parse` | Direct NLU parse endpoint |
| GET | `/api/menu` | Menu and offers |
| POST | `/api/process-voice-order` | Voice upload flow |
| POST | `/api/chat` | Chat flow |
| POST | `/api/text-to-speech` | Text to speech |
| GET | `/api/session/{session_id}` | Session fetch |
| DELETE | `/api/session/{session_id}` | Session delete |

### Router-Mounted Endpoints

| Group | Prefix | Notes |
|---|---|---|
| Admin routes | `/admin` | Menu CRUD and promotions toggle |
| Payment routes | `/api/payment/*` | Payment session, create, mock confirm |
| Streaming routes | `/ws/audio-stream` | Realtime voice ordering loop |

### WebSocket Events (Primary Stream)

- `listening`
- `processing`
- `vad`
- `transcript`
- `order_update`
- `ai_response`
- `payment_required`
- `tts_start`
- `tts_audio_chunk`
- `tts_audio`
- `tts_audio_end`
- `stream_stopped`

---

## Installation and Setup Guide

### 1) Prerequisites

- Python 3.10+
- Node.js 20+
- MongoDB (local or Atlas)
- FFmpeg available in PATH (recommended)

### 2) Clone Repository

```bash
git clone https://github.com/anishvkalbhor/QuickServe.git
cd QuickServe
```

### 3) Backend Setup

```bash
cd backend
conda create -n quickserve python=3.11
conda activate quickserve
pip install -r requirements.txt
```

### 4) Configure Backend Environment

Create `backend/.env` and add values:

```env
MONGODB_URL=mongodb://localhost:27017
OPENROUTER_API_KEY=your_openrouter_key

RASA_NLU_ENABLED=true
RASA_NLU_URL=http://127.0.0.1:5005
RASA_NLU_TIMEOUT_SECONDS=4
RASA_NLU_MIN_CONFIDENCE=0.6

PAYMENT_GATEWAY_MODE=mock
PAYMENT_PROVIDER=razorpay
PAYMENT_CURRENCY=INR
PAYMENT_MOCK_USE_UPI=false
UPI_VPA=quickserve@upi

RAZORPAY_KEY_ID=
RAZORPAY_KEY_SECRET=
STRIPE_SECRET_KEY=

MENU_IMAGE_BASE_URL=/menu-images
HUGGINGFACE_CACHE_DIR=
```

### 5) Seed Menu Data in MongoDB

```bash
python scripts/migrate_menu_to_mongodb.py
```

Or run helper:

```bash
python setup_mongodb.py
```

### 6) Start Backend

Recommended:

```bash
uvicorn main_demo:app --host 0.0.0.0 --port 8000 --reload
```

Alternative:

```bash
python main_demo.py
```

### 7) Frontend Setup

```bash
cd ../frontend
npm install
```

Create `frontend/.env.local`:

```env
NEXT_PUBLIC_API_BASE_URL=http://localhost:8000
NEXT_PUBLIC_WS_BASE_URL=ws://localhost:8000
```

Start frontend:

```bash
npm run dev
```

## Environment Variables

### Backend Core

| Variable | Required | Purpose |
|---|---|---|
| `MONGODB_URL` | Yes | MongoDB connection string |
| `OPENROUTER_API_KEY` | Yes | LLM API access |
| `DEEPGRAM_API_KEY` | Optional | Deepgram features |
| `MENU_IMAGE_BASE_URL` | Optional | Menu image URL base |
| `HUGGINGFACE_CACHE_DIR` | Optional | Model cache path |

### Rasa Adapter

| Variable | Required | Purpose |
|---|---|---|
| `RASA_NLU_ENABLED` | Optional | Toggle Rasa usage |
| `RASA_NLU_URL` | Optional | Rasa server URL |
| `RASA_NLU_TIMEOUT_SECONDS` | Optional | Parse timeout |
| `RASA_NLU_MIN_CONFIDENCE` | Optional | Confidence threshold |

### Payment

| Variable | Required | Purpose |
|---|---|---|
| `PAYMENT_GATEWAY_MODE` | Optional | `mock` or `live` |
| `PAYMENT_PROVIDER` | Optional | Provider default |
| `PAYMENT_CURRENCY` | Optional | Currency code |
| `PAYMENT_MOCK_USE_UPI` | Optional | Mock UPI behavior toggle |
| `UPI_VPA` | Optional | Receiver VPA |
| `RAZORPAY_KEY_ID` | Live only | Razorpay key |
| `RAZORPAY_KEY_SECRET` | Live only | Razorpay secret |
| `STRIPE_SECRET_KEY` | Live only | Stripe secret |

### Frontend

| Variable | Required | Purpose |
|---|---|---|
| `NEXT_PUBLIC_API_BASE_URL` | Yes | Backend HTTP base URL |
| `NEXT_PUBLIC_WS_BASE_URL` | Yes | Backend WebSocket base URL |

---

## Optional Rasa Server Setup

If you want local Rasa training/inference:

```bash
cd rasa
rasa train
rasa run --enable-api --cors "*" --port 5005
```

Then keep `RASA_NLU_ENABLED=true` in backend environment.

---

## Verification Checklist

After setup, verify:

- Frontend opens at `http://localhost:3000`
- Backend docs open at `http://localhost:8000/docs`
- Health endpoint returns healthy status
- Menu endpoint returns menu payload
- Voice streaming connects on `/ws/audio-stream`

Quick checks:

```bash
curl http://localhost:8000/api/health
curl http://localhost:8000/api/menu
curl -X POST http://localhost:8000/api/chat -F "message=Add one zinger burger"
```

Validation notes:

- Frontend does not define a separate lint script; use `npm run build` for a practical frontend validation pass.
- You can run backend syntax checks with `python -m py_compile` on changed backend modules.

---
<!--
## Documentation Index

- `documentation/PROJECT_SUMMARY.md`
- `documentation/QUICKSERVE_DETAILED_SYSTEM_DOCUMENT.md`
- `documentation/MIGRATION_GUIDE.md`
- `documentation/MIGRATION_COMPLETION_SUMMARY.md`
- `documentation/MONGODB_MIGRATION.md`
- `documentation/NLU_INTEGRATION.md`
- `documentation/MULTI_INTENT_README.md`
- `documentation/PAYMENT_INTEGRATION.md`
- `documentation/PHASE3_COMPLETION_REPORT.md`
- `documentation/FIXES.md`
