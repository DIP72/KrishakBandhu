# KrishakBandhu — Project Context

KrishakBandhu is an Odia-first voice assistant that helps farmers in Odisha understand government agricultural schemes (PM-KISAN, CM-KISAN Odisha, PMFBY, Kisan Credit Card, Soil Health Card, PMKSY). This is a 36-hour hackathon project, so keep everything simple and working over perfect.

## Scope (MVP only)
- Farmer speaks or types a question in Odia
- Backend retrieves relevant scheme info (RAG) and an LLM answers using ONLY that info
- Answer is shown as text and played as Odia speech
- Every answer shows its source link and last-verified date

Out of scope for now: weather, crop disease images, farmer profiles, maps, auth.

## Tech Stack
- **Frontend**: React + Vite + Tailwind CSS
- **Backend**: Python + FastAPI
- **Vector Search**: ChromaDB or FAISS for local vector search (no external DB)
- **Speech (STT & TTS)**: Gnani.ai for Odia speech-to-text and text-to-speech

## Hard Rules
1. Never invent scheme benefits, eligibility, or amounts. If the retrieved context doesn't contain the answer, say so and point to the official portal.
2. API keys live only in backend `.env`, never in frontend code. Provide `.env.example`.
3. Keep code small, readable, and commented where non-obvious. No over-engineering.
4. After each task, explain how to run and test it.
