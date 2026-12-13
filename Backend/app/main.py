import os
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.routes.health import router as health_router
from app.routes.schemes import router as schemes_router
from app.routes.disease import router as disease_router
from app.routes.auth import router as auth_router
from app.routes.mandi import router as mandi_router
from app.routes.user_data import router as user_data_router

app = FastAPI(title="KrishakBandhu API")

allowed_origins = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
]
if os.getenv("FRONTEND_URL"):
    allowed_origins.append(os.getenv("FRONTEND_URL").strip())

# Allow requests from the Vite frontend dev server and configured production origin
app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health_router)
app.include_router(schemes_router)
app.include_router(disease_router)
app.include_router(auth_router)
app.include_router(mandi_router)
app.include_router(user_data_router)
