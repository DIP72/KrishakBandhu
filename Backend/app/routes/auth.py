import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from pathlib import Path
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

try:
    from pymongo import MongoClient
except ImportError:
    MongoClient = None

router = APIRouter(prefix="/api/auth", tags=["auth"])

USERS_FILE = Path(__file__).resolve().parent.parent.parent / "data" / "users.json"


def _get_users_collection():
    if MongoClient is None:
        return None
    mongo_uri = os.getenv("MONGO_URI", "mongodb://localhost:27017/kisanai")
    try:
        client = MongoClient(mongo_uri, serverSelectionTimeoutMS=2000)
        client.admin.command("ping")
        db = client.get_default_database(default="kisanai")
        return db["users"]
    except Exception:
        return None


def _get_secret() -> bytes:
    secret = os.getenv("JWT_SECRET", "")
    if not secret:
        env_path = Path(__file__).resolve().parent.parent.parent / ".env"
        if env_path.exists():
            for line in env_path.read_text(encoding="utf-8").splitlines():
                if line.startswith("JWT_SECRET="):
                    secret = line.split("=", 1)[1].strip()
                    break
    return (secret or "dev-fallback-secret").encode("utf-8")


def _hash_password(password: str, salt: str | None = None) -> str:
    salt = salt or secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 100_000)
    return f"{salt}${dk.hex()}"


def _verify_password(password: str, stored: str) -> bool:
    salt, expected_hex = stored.split("$", 1)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 100_000)
    return hmac.compare_digest(dk.hex(), expected_hex)


def _create_token(payload: dict) -> str:
    header = base64.urlsafe_b64encode(json.dumps({"alg": "HS256", "typ": "JWT"}).encode()).rstrip(b"=").decode()
    body_dict = {**payload, "iat": int(time.time()), "exp": int(time.time()) + 86400 * 7}
    body = base64.urlsafe_b64encode(json.dumps(body_dict).encode()).rstrip(b"=").decode()
    sig = hmac.new(_get_secret(), f"{header}.{body}".encode("utf-8"), hashlib.sha256).digest()
    sig_b64 = base64.urlsafe_b64encode(sig).rstrip(b"=").decode()
    return f"{header}.{body}.{sig_b64}"


def _load_users() -> list[dict]:
    if not USERS_FILE.exists():
        return []
    return json.loads(USERS_FILE.read_text(encoding="utf-8"))


def _save_users(users: list[dict]) -> None:
    USERS_FILE.parent.mkdir(parents=True, exist_ok=True)
    USERS_FILE.write_text(json.dumps(users, indent=2), encoding="utf-8")


class SignupRequest(BaseModel):
    name: str
    phone: str
    password: str
    state: str = "Odisha"
    district: str = ""
    village: str = ""
    preferred_crop: str = ""
    land_size: str = ""


class LoginRequest(BaseModel):
    phone: str
    password: str


@router.post("/signup")
def signup(req: SignupRequest):
    col = _get_users_collection()
    phone = req.phone.strip()
    user = {
        "id": secrets.token_hex(8),
        "name": req.name.strip(),
        "phone": phone,
        "state": req.state.strip(),
        "district": req.district.strip(),
        "village": req.village.strip(),
        "preferred_crop": req.preferred_crop.strip(),
        "land_size": req.land_size.strip(),
        "password_hash": _hash_password(req.password),
    }

    if col is not None:
        if col.find_one({"phone": phone}):
            raise HTTPException(status_code=400, detail="Phone number already registered.")
        col.insert_one(dict(user))
    else:
        users = _load_users()
        if any(u["phone"] == phone for u in users):
            raise HTTPException(status_code=400, detail="Phone number already registered.")
        users.append(user)
        _save_users(users)

    token = _create_token({"sub": user["id"], "phone": user["phone"], "name": user["name"]})
    return {
        "token": token,
        "user": {
            "id": user["id"],
            "name": user["name"],
            "phone": user["phone"],
            "state": user.get("state", "Odisha"),
            "district": user.get("district", ""),
            "village": user.get("village", ""),
            "preferred_crop": user.get("preferred_crop", ""),
            "land_size": user.get("land_size", ""),
        },
    }


@router.post("/login")
def login(req: LoginRequest):
    col = _get_users_collection()
    phone = req.phone.strip()
    if col is not None:
        user = col.find_one({"phone": phone})
    else:
        users = _load_users()
        user = next((u for u in users if u["phone"] == phone), None)

    if not user or not _verify_password(req.password, user["password_hash"]):
        raise HTTPException(status_code=401, detail="Invalid phone number or password.")

    token = _create_token({"sub": user["id"], "phone": user["phone"], "name": user["name"]})
    return {
        "token": token,
        "user": {
            "id": user["id"],
            "name": user["name"],
            "phone": user["phone"],
            "state": user.get("state", "Odisha"),
            "district": user.get("district", ""),
            "village": user.get("village", ""),
            "preferred_crop": user.get("preferred_crop", ""),
            "land_size": user.get("land_size", ""),
        },
    }
