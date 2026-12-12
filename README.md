# KrishakBandhu
<<<<<<< HEAD

An Odia-first voice assistant helping farmers in Odisha understand government agricultural schemes (PM-KISAN, CM-KISAN Odisha, PMFBY, Kisan Credit Card, Soil Health Card, PMKSY).

## Project Structure

```
HackOdisha6_0/
├── frontend/          # React + Vite + Tailwind CSS
├── backend/           # FastAPI backend
│   └── app/
│       ├── main.py
│       ├── routes/
│       └── services/
├── data/schemes/      # Local scheme documents
├── .env.example
└── CONTEXT.md
```

## Running the Backend

```bash
cd backend
python -m venv venv
# Windows PowerShell:
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

## Running the Frontend

```bash
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173` in your browser.
=======
Build for Rural development
>>>>>>> f446e1ebd452b46a45d773624d24c66d702d25b6
