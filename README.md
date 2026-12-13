# 🌾 KrishakBandhu

**KrishakBandhu** is a multilingual, voice-first AI agricultural assistant built for farmers in Odisha and across India (**HackOdisha 6.0 — Gnani.ai "Build for Future Voice" Track**). It helps farmers access verified government agricultural schemes, check wholesale mandi prices, monitor local weather, and screen leaf diseases in their own regional language (**Odia, Bengali, Hindi, Telugu, Marathi, and English**).

---

## Key Features

- **🎙️ Multilingual Voice Assistant (STT + LLM + TTS)**
  - Speak or type in **Odia (`or-IN`), Bengali (`bn-IN`), Hindi (`hi-IN`), Telugu (`te-IN`), Marathi (`mr-IN`), or English (`en-IN`)**.
  - Spoken input populates the text box live so farmers can review or edit before sending.
  - Powered by **Gnani.ai (`Evon`, `Timbre`, `Prisma`)** with resilient fallbacks (**Sarvam AI**, **Gemini**, and **`edge-tts`** neural voices).
- **🏛️ Verified Government Schemes (Zero-Hallucination Policy)**
  - Covers **PM-KISAN**, **CM-KISAN Odisha**, **PMFBY**, **Kisan Credit Card (KCC)**, **Soil Health Card**, and **PMKSY**.
  - Every answer cites its official `source_url` and `last_verified` date. Unverified or missing facts are explicitly flagged rather than guessed.
- **⚠️ Crop-Health Red-Flag Escalation**
  - Detects urgent symptoms (widespread yellowing, sudden wilting, pest swarms) across Odia, Bengali, Hindi, and English and immediately escalates to the **Kisan Call Centre (`1800-180-1551`)**.
- **🌿 ML Leaf Disease Detection**
  - Uses **PlantVillage MobileNetV2 (ONNX)** and **CLIP ViT-B/32** (with non-leaf filtering and multi-pass cropping) to screen uploaded leaf photos and return localized severity, treatment, and prevention guidance.
- **🛒 Live Mandi Prices & 🌦️ Area Weather**
  - Fetches wholesale rates (₹/quintal and ₹/kg) from **data.gov.in (OGD Agmarknet)** with a 5-minute TTL cache and instant client-side search across 40+ fruits, vegetables, and staples using English, Odia, Bengali, and Hindi aliases.
  - Live weather forecasts via **OpenWeatherMap** and **Open-Meteo**, plus curated agriculture news via **NewsData.io**.

---

## Tech Stack

| Layer | Technologies |
| --- | --- |
| **Frontend** | React 19, Vite, Tailwind CSS, Web Speech API, MediaRecorder API |
| **Backend** | Python, FastAPI, Uvicorn, Pydantic |
| **Voice & LLM** | Gnani.ai (`evon-v3.5`, `timbre-v2.5`/`v3.0`, `stt/v3`), Sarvam AI (`saaras:v4`, `bulbul:v3`), `edge-tts`, Gemini |
| **ML & Vector Search** | ONNX Runtime, NumPy, Pillow, Sentence-Transformers (`multilingual-e5-small`), ChromaDB |
| **External APIs & DB** | OpenWeatherMap, Open-Meteo, data.gov.in (Agmarknet), NewsData.io, MongoDB (`pymongo`) / JSON fallback |
| **Deployment** | Vercel (`vercel.json` + `api/index.py`) / Render |

---

## Project Structure

```text
HackOdisha6_0/
├── Frontend/                      # React + Vite + Tailwind web app
│   ├── public/                    # Static assets
│   ├── src/
│   │   ├── App.jsx                # Main multi-tab UI (Assistant, Schemes, Disease, Weather, Mandi, Helplines)
│   │   ├── translations.js        # Multilingual UI & voice formatting helpers
│   │   ├── index.css              # Custom styling & upload dropzone
│   │   └── main.jsx
│   ├── index.html
│   ├── package.json
│   └── vite.config.js
├── Backend/                       # Python FastAPI backend
│   ├── app/
│   │   ├── main.py                # FastAPI entrypoint & CORS configuration
│   │   ├── routes/
│   │   │   ├── auth.py            # Signup/Login with PBKDF2 + HMAC-JWT
│   │   │   ├── disease.py         # ONNX PlantVillage + CLIP leaf disease detection
│   │   │   ├── health.py          # GET /health
│   │   │   ├── mandi.py           # Agmarknet OGD API + 40-item Odisha snapshot & TTL cache
│   │   │   ├── schemes.py         # /api/ask, /api/voice/tts, /api/voice/stt, /api/schemes, /api/weather, /api/news
│   │   │   └── user_data.py       # User profile data routes
│   │   └── services/
│   │       ├── gnani.py           # Gnani Evon/Timbre/Prisma + Sarvam/Gemini/edge-tts pipelines
│   │       └── retrieval.py       # Local ChromaDB + multilingual-e5-small RAG indexer/search
│   ├── models/                    # Local ONNX models (plant_disease/ & clip_plant/)
│   ├── scripts/                   # Feasibility spikes (voice_spike.py, stt_spike.py, retrieval_test.py)
│   └── requirements.txt           # Full local backend dependencies
├── api/
│   └── index.py                   # Vercel serverless FastAPI entrypoint
├── data/
│   └── schemes/                   # Verified Markdown knowledge base for the 6 schemes
├── scripts/
│   ├── dev.mjs                    # Single-command launcher for Frontend + Backend
│   └── legacy/                    # Archived prototypes & evaluation scripts
├── .env.example                   # Environment variable template (placeholders only)
├── .gitignore
├── .vercelignore
├── CONTEXT.md                     # Project scope & hard rules
├── package.json                   # Root scripts (`npm run dev`)
├── requirements.txt               # Lean Vercel serverless Python dependencies
└── vercel.json                    # Vercel build & routing configuration
```

---

## Local Setup & Running

### 1. Configure Environment Variables
Copy `.env.example` to `Backend/.env` and fill in your API keys (never commit `.env` files):
```powershell
copy .env.example Backend\.env
```

### 2. Install Dependencies (First Time Only)
**Backend:**
```powershell
cd Backend
python -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt
cd ..
```

**Frontend:**
```powershell
cd Frontend
npm install
cd ..
```

### 3. Start Both Servers Together
From the repository root:
```powershell
npm run dev
```
- **Frontend:** `http://localhost:5173`
- **Backend API:** `http://localhost:8000` (Swagger Docs: `http://localhost:8000/docs`)

---

## Deployment (Vercel)

1. Push the repository to GitHub (`main`).
2. Import the project in **Vercel** with **Root Directory** set to `./` and **Application Preset** set to `Other` (`vercel.json` builds `Frontend/dist` and routes `/api/*` and `/health` to `api/index.py`).
3. Add your backend API keys (`GNANI_API_KEY`, `SARVAM_API_KEY`, `LLM_API_KEY`, `OPENWEATHER_API_KEY`, `NEWSDATA_API_KEY`, `DATA_GOV_API_KEY`, `JWT_SECRET`) in **Vercel → Settings → Environment Variables**.
4. Leave `VITE_API_BASE` unset for same-origin `/api` routing, or set it to an external backend URL (e.g. Render) if hosting the backend separately.

---

## Disclaimer
KrishakBandhu is a hackathon prototype for farmer awareness. Always verify final scheme eligibility, benefit amounts, deadlines, and pesticide/fertilizer dosages on official government portals or with your local **Krishi Vigyan Kendra (KVK)** / **Kisan Call Centre (`1800-180-1551`)**.
