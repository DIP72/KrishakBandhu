from pathlib import Path
from typing import List, Optional
from fastapi import APIRouter
from pydantic import BaseModel

router = APIRouter(prefix="/api", tags=["schemes"])

SCHEMES_DIR = Path(__file__).resolve().parent.parent.parent / "data" / "schemes"


class AskRequest(BaseModel):
    question: str
    language: str = "or-IN"


def _parse_scheme_file(path: Path) -> dict:
    text = path.read_text(encoding="utf-8")
    meta = {
        "id": path.stem,
        "scheme": path.stem,
        "level": "central",
        "source_url": "",
        "last_verified": "",
        "verification_status": "",
    }
    body = text
    if text.startswith("---"):
        parts = text.split("---", 2)
        if len(parts) == 3:
            frontmatter, body = parts[1], parts[2].strip()
            for line in frontmatter.strip().splitlines():
                if ":" in line:
                    k, v = line.split(":", 1)
                    meta[k.strip()] = v.strip()
    meta["content"] = body
    return meta


def load_all_schemes() -> List[dict]:
    if not SCHEMES_DIR.exists():
        return []
    return [
        _parse_scheme_file(p)
        for p in sorted(SCHEMES_DIR.glob("*.md"))
    ]


@router.get("/schemes")
def get_schemes():
    return load_all_schemes()


@router.post("/ask")
def ask_scheme_question(req: AskRequest):
    q = req.question.lower().strip()
    schemes = load_all_schemes()

    # Match against scheme id, name, or keywords in content
    best_match: Optional[dict] = None
    best_score = 0

    for s in schemes:
        score = 0
        haystack = f"{s['id']} {s['scheme']} {s['content']}".lower()
        for word in q.replace("-", " ").split():
            if len(word) > 2 and word in haystack:
                score += 1
        # Boost direct scheme name/id mentions
        if s["id"].replace("-", " ") in q or s["id"] in q:
            score += 5
        if score > best_score:
            best_score = score
            best_match = s

    if best_match and best_score > 0:
        # Extract first meaningful paragraph/section from verified markdown
        lines = [ln.strip() for ln in best_match["content"].splitlines() if ln.strip() and not ln.startswith("#")]
        summary = " ".join(lines[:3])
        return {
            "answer": summary,
            "scheme": best_match["scheme"],
            "source_url": best_match["source_url"],
            "last_verified": best_match["last_verified"],
            "unsure": False,
        }

    # Hard Rule #1: Never invent scheme benefits/eligibility; say so and point to official portal
    if req.language.startswith("or"):
        msg = "ମୋ ପାଖରେ ଥିବା ସରକାରୀ ଯୋଜନା ତଥ୍ୟରେ ଏହି ପ୍ରଶ୍ନର ସଠିକ୍ ଉତ୍ତର ମିଳିଲା ନାହିଁ। ଦୟାକରି ସରକାରୀ ପୋର୍ଟାଲ୍ କିମ୍ବା କିଷାନ କଲ୍ ସେଣ୍ଟର (1800-180-1551) ସହ ଯୋଗାଯୋଗ କରନ୍ତୁ।"
    elif req.language.startswith("hi"):
        msg = "मेरे पास उपलब्ध सत्यापित योजना जानकारी में इस प्रश्न का उत्तर नहीं मिला। कृपया आधिकारिक पोर्टल देखें या किसान कॉल सेंटर (1800-180-1551) पर संपर्क करें।"
    else:
        msg = "I could not find a verified answer for this in the available scheme documents. Please check the official portal or call the Kisan Call Centre (1800-180-1551)."

    return {
        "answer": msg,
        "scheme": "Official Portal / KCC",
        "source_url": "https://agricoop.nic.in",
        "last_verified": "2026-12-13",
        "unsure": True,
    }
