# KrishakBandhu (HackOdisha 6.0)

Multilingual voice-first agricultural assistant for farmers in Odisha and India — covering verified government schemes (PM-KISAN, CM-KISAN Odisha, PMFBY, Kisan Credit Card, Soil Health Card, PMKSY), live Mandi prices, area weather, and ML-powered leaf disease detection.

## Project Structure

```
HackOdisha6_0/
├── frontend/                  # React + Vite + Tailwind CSS
│   ├── public/
│   └── src/
├── backend/                   # Python + FastAPI
│   ├── app/
│   │   ├── main.py
│   │   ├── routes/            # auth, disease, health, mandi, schemes
│   │   └── services/          # gnani (TTS/STT/LLM), retrieval (ChromaDB)
│   ├── models/                # ONNX ML models (plant_disease, clip_plant)
│   ├── scripts/               # Voice/STT/retrieval feasibility spikes
│   └── requirements.txt
├── data/
│   └── schemes/               # Verified scheme markdown knowledge base
├── scripts/
│   ├── dev.mjs                # Single-command launcher for backend + frontend
│   └── legacy/                # Archived standalone prototypes & evaluation scripts
├── .env.example
├── CONTEXT.md
└── package.json
```

## Quick Start

### 1. Configure Environment
Copy `.env.example` to `backend/.env` and fill in your API keys (never commit `.env`):
```powershell
copy .env.example backend\.env
```

### 2. Install Dependencies (First Time Only)
**Backend:**
```powershell
cd backend
python -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt
cd ..
```

**Frontend:**
```powershell
cd frontend
npm install
cd ..
```

### 3. Run Both Servers Together
From the repository root:
```powershell
npm run dev
```
- **Frontend:** `http://localhost:5173`
- **Backend API:** `http://localhost:8000` (Docs: `http://localhost:8000/docs`)
