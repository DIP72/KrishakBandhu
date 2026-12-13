import json
import secrets
from datetime import datetime
from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.routes.auth import get_current_user, get_mongo_db

router = APIRouter(prefix="/api/user", tags=["user-data"])

LOCAL_STORE = Path(__file__).resolve().parent.parent.parent / "data" / "user_records.json"


def _load_local() -> dict:
    if not LOCAL_STORE.exists():
        return {"schemes": {}, "qa": {}, "scans": {}}
    return json.loads(LOCAL_STORE.read_text(encoding="utf-8"))


def _save_local(data: dict) -> None:
    LOCAL_STORE.parent.mkdir(parents=True, exist_ok=True)
    LOCAL_STORE.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def _require_consent(user: dict) -> None:
    if not user.get("data_consent"):
        raise HTTPException(status_code=403, detail="Please give consent in your language before saving personal history.")


# --- 1. My Schemes Checklist ---

class ToggleSchemeRequest(BaseModel):
    scheme_id: str


class ToggleDocRequest(BaseModel):
    scheme_id: str
    document: str


@router.get("/schemes")
def get_my_schemes(current_user: dict = Depends(get_current_user)):
    uid = current_user["id"]
    db = get_mongo_db()
    if db is not None:
        rows = list(db["user_schemes"].find({"user_id": uid}, {"_id": 0}))
        return {"saved": rows}
    store = _load_local()
    return {"saved": store["schemes"].get(uid, [])}


@router.post("/schemes/toggle")
def toggle_my_scheme(req: ToggleSchemeRequest, current_user: dict = Depends(get_current_user)):
    _require_consent(current_user)
    uid = current_user["id"]
    db = get_mongo_db()
    if db is not None:
        existing = db["user_schemes"].find_one({"user_id": uid, "scheme_id": req.scheme_id})
        if existing:
            db["user_schemes"].delete_one({"user_id": uid, "scheme_id": req.scheme_id})
            saved = False
        else:
            db["user_schemes"].insert_one({"user_id": uid, "scheme_id": req.scheme_id, "checked_docs": []})
            saved = True
        rows = list(db["user_schemes"].find({"user_id": uid}, {"_id": 0}))
        return {"saved": rows, "toggled": saved}

    store = _load_local()
    user_list = store["schemes"].get(uid, [])
    existing = next((x for x in user_list if x["scheme_id"] == req.scheme_id), None)
    if existing:
        user_list = [x for x in user_list if x["scheme_id"] != req.scheme_id]
    else:
        user_list.append({"user_id": uid, "scheme_id": req.scheme_id, "checked_docs": []})
    store["schemes"][uid] = user_list
    _save_local(store)
    return {"saved": user_list}


@router.post("/schemes/doc")
def toggle_scheme_doc(req: ToggleDocRequest, current_user: dict = Depends(get_current_user)):
    _require_consent(current_user)
    uid = current_user["id"]
    db = get_mongo_db()
    if db is not None:
        existing = db["user_schemes"].find_one({"user_id": uid, "scheme_id": req.scheme_id})
        if not existing:
            db["user_schemes"].insert_one({"user_id": uid, "scheme_id": req.scheme_id, "checked_docs": [req.document]})
        else:
            docs = list(existing.get("checked_docs", []))
            if req.document in docs:
                docs.remove(req.document)
            else:
                docs.append(req.document)
            db["user_schemes"].update_one({"user_id": uid, "scheme_id": req.scheme_id}, {"$set": {"checked_docs": docs}})
        rows = list(db["user_schemes"].find({"user_id": uid}, {"_id": 0}))
        return {"saved": rows}

    store = _load_local()
    user_list = store["schemes"].get(uid, [])
    existing = next((x for x in user_list if x["scheme_id"] == req.scheme_id), None)
    if not existing:
        existing = {"user_id": uid, "scheme_id": req.scheme_id, "checked_docs": [req.document]}
        user_list.append(existing)
    else:
        docs = existing.get("checked_docs", [])
        if req.document in docs:
            docs.remove(req.document)
        else:
            docs.append(req.document)
        existing["checked_docs"] = docs
    store["schemes"][uid] = user_list
    _save_local(store)
    return {"saved": user_list}


# --- 2. Saved Questions & Answers ---

class SaveQaRequest(BaseModel):
    question: str
    answer: str
    language: str = "or-IN"
    source_url: str = ""


@router.get("/qa")
def get_saved_qa(current_user: dict = Depends(get_current_user)):
    uid = current_user["id"]
    db = get_mongo_db()
    if db is not None:
        items = list(db["saved_qa"].find({"user_id": uid}, {"_id": 0}))
        return {"items": list(reversed(items))}
    store = _load_local()
    return {"items": list(reversed(store["qa"].get(uid, [])))}


@router.post("/qa")
def save_qa(req: SaveQaRequest, current_user: dict = Depends(get_current_user)):
    _require_consent(current_user)
    uid = current_user["id"]
    item = {
        "id": secrets.token_hex(6),
        "user_id": uid,
        "question": req.question.strip()[:500],
        "answer": req.answer.strip()[:2000],
        "language": req.language,
        "source_url": req.source_url,
        "saved_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
    }
    db = get_mongo_db()
    if db is not None:
        db["saved_qa"].insert_one(dict(item))
        items = list(db["saved_qa"].find({"user_id": uid}, {"_id": 0}))
        return {"items": list(reversed(items))}
    store = _load_local()
    lst = store["qa"].get(uid, [])
    lst.append(item)
    store["qa"][uid] = lst
    _save_local(store)
    return {"items": list(reversed(lst))}


@router.delete("/qa/{qa_id}")
def delete_saved_qa(qa_id: str, current_user: dict = Depends(get_current_user)):
    uid = current_user["id"]
    db = get_mongo_db()
    if db is not None:
        db["saved_qa"].delete_one({"user_id": uid, "id": qa_id})
        items = list(db["saved_qa"].find({"user_id": uid}, {"_id": 0}))
        return {"items": list(reversed(items))}
    store = _load_local()
    lst = [x for x in store["qa"].get(uid, []) if x.get("id") != qa_id]
    store["qa"][uid] = lst
    _save_local(store)
    return {"items": list(reversed(lst))}


# --- 3. Leaf Scan History (results & notes only, NO photos stored) ---

class SaveScanRequest(BaseModel):
    plant_or_tree: str
    possible_condition: str
    top_two: list[dict] = []
    note: str = ""


@router.get("/scans")
def get_scan_history(current_user: dict = Depends(get_current_user)):
    uid = current_user["id"]
    db = get_mongo_db()
    if db is not None:
        items = list(db["leaf_scans"].find({"user_id": uid}, {"_id": 0}))
        return {"items": list(reversed(items))}
    store = _load_local()
    return {"items": list(reversed(store["scans"].get(uid, [])))}


@router.post("/scans")
def save_scan_history(req: SaveScanRequest, current_user: dict = Depends(get_current_user)):
    _require_consent(current_user)
    uid = current_user["id"]
    item = {
        "id": secrets.token_hex(6),
        "user_id": uid,
        "date": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "plant_or_tree": req.plant_or_tree.strip()[:120],
        "possible_condition": req.possible_condition.strip()[:200],
        "top_two": req.top_two[:2],
        "note": req.note.strip()[:300],
    }
    db = get_mongo_db()
    if db is not None:
        db["leaf_scans"].insert_one(dict(item))
        items = list(db["leaf_scans"].find({"user_id": uid}, {"_id": 0}))
        return {"items": list(reversed(items))}
    store = _load_local()
    lst = store["scans"].get(uid, [])
    lst.append(item)
    store["scans"][uid] = lst
    _save_local(store)
    return {"items": list(reversed(lst))}


@router.delete("/scans/{scan_id}")
def delete_scan_history(scan_id: str, current_user: dict = Depends(get_current_user)):
    uid = current_user["id"]
    db = get_mongo_db()
    if db is not None:
        db["leaf_scans"].delete_one({"user_id": uid, "id": scan_id})
        items = list(db["leaf_scans"].find({"user_id": uid}, {"_id": 0}))
        return {"items": list(reversed(items))}
    store = _load_local()
    lst = [x for x in store["scans"].get(uid, []) if x.get("id") != scan_id]
    store["scans"][uid] = lst
    _save_local(store)
    return {"items": list(reversed(lst))}
