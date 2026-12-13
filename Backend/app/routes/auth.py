import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from pathlib import Path
from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel

try:
    from pymongo import MongoClient
except ImportError:
    MongoClient = None

router = APIRouter(prefix="/api/auth", tags=["auth"])

USERS_FILE = (
    Path("/tmp/users.json")
    if os.getenv("VERCEL")
    else Path(__file__).resolve().parent.parent.parent / "data" / "users.json"
)


def get_mongo_db():
    if MongoClient is None:
        return None
    mongo_uri = os.getenv("MONGO_URI", "mongodb://localhost:27017/kisanai")
    try:
        client = MongoClient(mongo_uri, serverSelectionTimeoutMS=2000)
        client.admin.command("ping")
        return client.get_default_database(default="kisanai")
    except Exception:
        return None


def _get_users_collection():
    db = get_mongo_db()
    return db["users"] if db is not None else None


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


def _decode_and_verify_token(token: str) -> dict | None:
    try:
        parts = token.split(".")
        if len(parts) != 3:
            return None
        header_b64, body_b64, sig_b64 = parts
        expected_sig = hmac.new(
            _get_secret(), f"{header_b64}.{body_b64}".encode("utf-8"), hashlib.sha256
        ).digest()
        expected_b64 = base64.urlsafe_b64encode(expected_sig).rstrip(b"=").decode()
        if not hmac.compare_digest(sig_b64, expected_b64):
            return None
        padded = body_b64 + "=" * (-len(body_b64) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded.encode("utf-8")).decode("utf-8"))
        if int(payload.get("exp", 0)) < int(time.time()):
            return None
        return payload
    except Exception:
        return None


def _load_users() -> list[dict]:
    if not USERS_FILE.exists():
        return []
    return json.loads(USERS_FILE.read_text(encoding="utf-8"))


def _save_users(users: list[dict]) -> None:
    USERS_FILE.parent.mkdir(parents=True, exist_ok=True)
    USERS_FILE.write_text(json.dumps(users, indent=2), encoding="utf-8")


def _find_user_by_id(user_id: str) -> dict | None:
    col = _get_users_collection()
    if col is not None:
        return col.find_one({"id": user_id})
    return next((u for u in _load_users() if u.get("id") == user_id), None)


def _public_user(user: dict) -> dict:
    return {
        "id": user["id"],
        "name": user["name"],
        "phone": user["phone"],
        "district": user.get("district", ""),
        "preferred_crop": user.get("preferred_crop", ""),
        "data_consent": bool(user.get("data_consent", False)),
    }


def get_current_user(authorization: str | None = Header(default=None)) -> dict:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required.")
    token = authorization.split(" ", 1)[1].strip()
    payload = _decode_and_verify_token(token)
    if not payload or not payload.get("sub"):
        raise HTTPException(status_code=401, detail="Invalid or expired session token.")
    user = _find_user_by_id(payload["sub"])
    if not user:
        raise HTTPException(status_code=401, detail="User not found.")
    return _public_user(user)


def get_optional_user(authorization: str | None = Header(default=None)) -> dict | None:
    if not authorization or not authorization.startswith("Bearer "):
        return None
    token = authorization.split(" ", 1)[1].strip()
    payload = _decode_and_verify_token(token)
    if not payload or not payload.get("sub"):
        return None
    user = _find_user_by_id(payload["sub"])
    return _public_user(user) if user else None


class SignupRequest(BaseModel):
    name: str
    phone: str
    password: str
    district: str = ""
    preferred_crop: str = ""


class LoginRequest(BaseModel):
    phone: str
    password: str


class ConsentRequest(BaseModel):
    consent: bool


@router.post("/signup")
def signup(req: SignupRequest):
    col = _get_users_collection()
    phone = req.phone.strip()
    user = {
        "id": secrets.token_hex(8),
        "name": req.name.strip(),
        "phone": phone,
        "district": req.district.strip(),
        "preferred_crop": req.preferred_crop.strip(),
        "data_consent": False,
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
    return {"token": token, "user": _public_user(user)}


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
    return {"token": token, "user": _public_user(user)}


@router.get("/me")
def get_me(current_user: dict = Depends(get_current_user)):
    return current_user


@router.post("/consent")
def set_data_consent(req: ConsentRequest, current_user: dict = Depends(get_current_user)):
    col = _get_users_collection()
    if col is not None:
        col.update_one({"id": current_user["id"]}, {"$set": {"data_consent": bool(req.consent)}})
    else:
        users = _load_users()
        for u in users:
            if u.get("id") == current_user["id"]:
                u["data_consent"] = bool(req.consent)
        _save_users(users)
    return {"data_consent": bool(req.consent)}
