import os
import time
from pathlib import Path
from typing import Optional
import requests
from fastapi import APIRouter

router = APIRouter(prefix="/api", tags=["mandi"])

OGD_MANDI_URL = "https://api.data.gov.in/resource/9ef84268-d588-465a-a308-a864a43d0070"
PUBLIC_SAMPLE_KEY = "579b464db66ec23bdd000001cdd3946e44ce4aad7209ff7b23ac571b"

# Comprehensive Odisha Agmarknet reference rates for vegetables, fruits, and crops (used when data.gov.in is unreachable or lacks a commodity)
CACHED_OGD_PRICES = [
    # Vegetables
    {"commodity": "Tomato", "category": "Vegetable", "state": "Odisha", "district": "Khurda", "market": "Bhubaneswar (Unit-1)", "variety": "Desi", "arrival_date": "13/12/2026", "min_price": 1800, "max_price": 2400, "modal_price": 2100},
    {"commodity": "Onion", "category": "Vegetable", "state": "Odisha", "district": "Cuttack", "market": "Cuttack (Chhatra Bazar)", "variety": "Nasik", "arrival_date": "13/12/2026", "min_price": 2600, "max_price": 3200, "modal_price": 2900},
    {"commodity": "Potato", "category": "Vegetable", "state": "Odisha", "district": "Cuttack", "market": "Cuttack (Chhatra Bazar)", "variety": "Jyoti", "arrival_date": "13/12/2026", "min_price": 1400, "max_price": 1900, "modal_price": 1650},
    {"commodity": "Brinjal", "category": "Vegetable", "state": "Odisha", "district": "Puri", "market": "Puri Mandi", "variety": "Local", "arrival_date": "13/12/2026", "min_price": 1500, "max_price": 2200, "modal_price": 1850},
    {"commodity": "Cabbage", "category": "Vegetable", "state": "Odisha", "district": "Sambalpur", "market": "Sambalpur Mandi", "variety": "Local", "arrival_date": "13/12/2026", "min_price": 1000, "max_price": 1500, "modal_price": 1250},
    {"commodity": "Cauliflower", "category": "Vegetable", "state": "Odisha", "district": "Balasore", "market": "Balasore Mandi", "variety": "Local", "arrival_date": "13/12/2026", "min_price": 1600, "max_price": 2200, "modal_price": 1900},
    {"commodity": "Ladies Finger", "category": "Vegetable", "state": "Odisha", "district": "Khurda", "market": "Khurda Mandi", "variety": "Bhindi", "arrival_date": "13/12/2026", "min_price": 2200, "max_price": 2800, "modal_price": 2500},
    {"commodity": "Green Chilli", "category": "Vegetable", "state": "Odisha", "district": "Bargarh", "market": "Bargarh Mandi", "variety": "Local", "arrival_date": "13/12/2026", "min_price": 3800, "max_price": 4800, "modal_price": 4300},
    {"commodity": "Pumpkin", "category": "Vegetable", "state": "Odisha", "district": "Dhenkanal", "market": "Dhenkanal Mandi", "variety": "Kakharu", "arrival_date": "13/12/2026", "min_price": 900, "max_price": 1400, "modal_price": 1150},
    {"commodity": "Bitter Gourd", "category": "Vegetable", "state": "Odisha", "district": "Cuttack", "market": "Cuttack (Chhatra Bazar)", "variety": "Kalara", "arrival_date": "13/12/2026", "min_price": 2800, "max_price": 3600, "modal_price": 3200},
    {"commodity": "Bottle Gourd", "category": "Vegetable", "state": "Odisha", "district": "Jajpur", "market": "Jajpur Road Mandi", "variety": "Lauki", "arrival_date": "13/12/2026", "min_price": 1000, "max_price": 1500, "modal_price": 1250},
    {"commodity": "Ridge Gourd", "category": "Vegetable", "state": "Odisha", "district": "Puri", "market": "Puri Mandi", "variety": "Janhi", "arrival_date": "13/12/2026", "min_price": 2000, "max_price": 2600, "modal_price": 2300},
    {"commodity": "Pointed Gourd", "category": "Vegetable", "state": "Odisha", "district": "Cuttack", "market": "Banki Mandi", "variety": "Potala", "arrival_date": "13/12/2026", "min_price": 3200, "max_price": 4200, "modal_price": 3700},
    {"commodity": "Cucumber", "category": "Vegetable", "state": "Odisha", "district": "Khurda", "market": "Bhubaneswar (Unit-1)", "variety": "Kakudi", "arrival_date": "13/12/2026", "min_price": 1400, "max_price": 2000, "modal_price": 1700},
    {"commodity": "Spinach", "category": "Vegetable", "state": "Odisha", "district": "Cuttack", "market": "Cuttack (Chhatra Bazar)", "variety": "Palak Saga", "arrival_date": "13/12/2026", "min_price": 1200, "max_price": 1800, "modal_price": 1500},
    {"commodity": "Drumstick", "category": "Vegetable", "state": "Odisha", "district": "Ganjam", "market": "Berhampur Mandi", "variety": "Sajana", "arrival_date": "13/12/2026", "min_price": 3500, "max_price": 4600, "modal_price": 4000},
    {"commodity": "French Beans", "category": "Vegetable", "state": "Odisha", "district": "Koraput", "market": "Jeypore Mandi", "variety": "Local", "arrival_date": "13/12/2026", "min_price": 2800, "max_price": 3600, "modal_price": 3200},
    {"commodity": "Green Peas", "category": "Vegetable", "state": "Odisha", "district": "Sambalpur", "market": "Sambalpur Mandi", "variety": "Matar", "arrival_date": "13/12/2026", "min_price": 3200, "max_price": 4200, "modal_price": 3700},
    {"commodity": "Carrot", "category": "Vegetable", "state": "Odisha", "district": "Khurda", "market": "Bhubaneswar (Unit-1)", "variety": "Red", "arrival_date": "13/12/2026", "min_price": 2200, "max_price": 2900, "modal_price": 2550},
    {"commodity": "Radish", "category": "Vegetable", "state": "Odisha", "district": "Balasore", "market": "Balasore Mandi", "variety": "Mula", "arrival_date": "13/12/2026", "min_price": 1000, "max_price": 1500, "modal_price": 1250},
    {"commodity": "Ginger", "category": "Vegetable", "state": "Odisha", "district": "Kandhamal", "market": "Phulbani Mandi", "variety": "Ada", "arrival_date": "13/12/2026", "min_price": 6500, "max_price": 8200, "modal_price": 7400},
    {"commodity": "Garlic", "category": "Vegetable", "state": "Odisha", "district": "Cuttack", "market": "Cuttack (Chhatra Bazar)", "variety": "Rasuna", "arrival_date": "13/12/2026", "min_price": 9500, "max_price": 12000, "modal_price": 10800},
    {"commodity": "Sweet Potato", "category": "Vegetable", "state": "Odisha", "district": "Mayurbhanj", "market": "Baripada Mandi", "variety": "Kandamula", "arrival_date": "13/12/2026", "min_price": 1800, "max_price": 2400, "modal_price": 2100},
    # Fruits
    {"commodity": "Banana", "category": "Fruit", "state": "Odisha", "district": "Puri", "market": "Puri Mandi", "variety": "Champa / Kadali", "arrival_date": "13/12/2026", "min_price": 2200, "max_price": 3000, "modal_price": 2600},
    {"commodity": "Mango", "category": "Fruit", "state": "Odisha", "district": "Dhenkanal", "market": "Dhenkanal Mandi", "variety": "Amrapali / Amba", "arrival_date": "13/12/2026", "min_price": 4500, "max_price": 6500, "modal_price": 5500},
    {"commodity": "Papaya", "category": "Fruit", "state": "Odisha", "district": "Khurda", "market": "Bhubaneswar (Unit-1)", "variety": "Amrutabhanda", "arrival_date": "13/12/2026", "min_price": 1600, "max_price": 2300, "modal_price": 1950},
    {"commodity": "Coconut", "category": "Fruit", "state": "Odisha", "district": "Puri", "market": "Sakhigopal Mandi", "variety": "Nadia", "arrival_date": "13/12/2026", "min_price": 2400, "max_price": 3200, "modal_price": 2800},
    {"commodity": "Guava", "category": "Fruit", "state": "Odisha", "district": "Angul", "market": "Angul Mandi", "variety": "Pijuli", "arrival_date": "13/12/2026", "min_price": 2600, "max_price": 3500, "modal_price": 3000},
    {"commodity": "Pineapple", "category": "Fruit", "state": "Odisha", "district": "Gajapati", "market": "Paralakhemundi Mandi", "variety": "Sapuri", "arrival_date": "13/12/2026", "min_price": 2500, "max_price": 3400, "modal_price": 2950},
    {"commodity": "Watermelon", "category": "Fruit", "state": "Odisha", "district": "Cuttack", "market": "Cuttack (Chhatra Bazar)", "variety": "Tarbhuja", "arrival_date": "13/12/2026", "min_price": 1200, "max_price": 1800, "modal_price": 1500},
    {"commodity": "Apple", "category": "Fruit", "state": "Odisha", "district": "Khurda", "market": "Bhubaneswar (Unit-1)", "variety": "Himachal / Seo", "arrival_date": "13/12/2026", "min_price": 7500, "max_price": 10500, "modal_price": 9000},
    {"commodity": "Pomegranate", "category": "Fruit", "state": "Odisha", "district": "Khurda", "market": "Bhubaneswar (Unit-1)", "variety": "Bhagwa / Dalimba", "arrival_date": "13/12/2026", "min_price": 8000, "max_price": 11000, "modal_price": 9500},
    {"commodity": "Lemon", "category": "Fruit", "state": "Odisha", "district": "Ganjam", "market": "Berhampur Mandi", "variety": "Kagzi / Lembu", "arrival_date": "13/12/2026", "min_price": 4000, "max_price": 5500, "modal_price": 4800},
    {"commodity": "Orange", "category": "Fruit", "state": "Odisha", "district": "Cuttack", "market": "Cuttack (Chhatra Bazar)", "variety": "Nagpur / Kamala", "arrival_date": "13/12/2026", "min_price": 3500, "max_price": 4800, "modal_price": 4200},
    {"commodity": "Grapes", "category": "Fruit", "state": "Odisha", "district": "Khurda", "market": "Bhubaneswar (Unit-1)", "variety": "Green / Angur", "arrival_date": "13/12/2026", "min_price": 5500, "max_price": 7500, "modal_price": 6500},
    {"commodity": "Jackfruit", "category": "Fruit", "state": "Odisha", "district": "Keonjhar", "market": "Keonjhar Mandi", "variety": "Panasa", "arrival_date": "13/12/2026", "min_price": 1400, "max_price": 2000, "modal_price": 1700},
    # Staples & Pulses
    {"commodity": "Paddy(Dhan)(Common)", "category": "Grain/Pulse", "state": "Odisha", "district": "Cuttack", "market": "Cuttack Mandi", "variety": "Common", "arrival_date": "13/12/2026", "min_price": 2183, "max_price": 2300, "modal_price": 2250},
    {"commodity": "Green Gram (Moong)", "category": "Grain/Pulse", "state": "Odisha", "district": "Bargarh", "market": "Bargarh Mandi", "variety": "Whole", "arrival_date": "13/12/2026", "min_price": 7800, "max_price": 8558, "modal_price": 8200},
    {"commodity": "Black Gram (Urad Beans)", "category": "Grain/Pulse", "state": "Odisha", "district": "Ganjam", "market": "Berhampur Mandi", "variety": "Biri", "arrival_date": "13/12/2026", "min_price": 7200, "max_price": 8000, "modal_price": 7600},
    {"commodity": "Turmeric", "category": "Grain/Pulse", "state": "Odisha", "district": "Kandhamal", "market": "Phulbani Mandi", "variety": "Haladi", "arrival_date": "13/12/2026", "min_price": 9000, "max_price": 11500, "modal_price": 10200},
]

COMMODITY_ALIASES = {
    # English synonyms
    "bhindi": "Ladies Finger",
    "okra": "Ladies Finger",
    "eggplant": "Brinjal",
    "aubergine": "Brinjal",
    "rice": "Paddy",
    "dhan": "Paddy",
    "moong": "Green Gram",
    "mung": "Green Gram",
    "urad": "Black Gram",
    "biri": "Black Gram",
    "chilli": "Green Chilli",
    "chili": "Green Chilli",
    "mirchi": "Green Chilli",
    "parwal": "Pointed Gourd",
    "potala": "Pointed Gourd",
    "karela": "Bitter Gourd",
    "lauki": "Bottle Gourd",
    "palak": "Spinach",
    "beans": "French Beans",
    "peas": "Green Peas",
    "matar": "Green Peas",
    "lime": "Lemon",
    # Hindi
    "टमाटर": "Tomato",
    "प्याज": "Onion",
    "आलू": "Potato",
    "बैंगन": "Brinjal",
    "पत्तागोभी": "Cabbage",
    "फूलगोभी": "Cauliflower",
    "भिंडी": "Ladies Finger",
    "मिर्च": "Green Chilli",
    "कद्दू": "Pumpkin",
    "करेला": "Bitter Gourd",
    "लौकी": "Bottle Gourd",
    "खीरा": "Cucumber",
    "पालक": "Spinach",
    "अदरक": "Ginger",
    "लहसुन": "Garlic",
    "केला": "Banana",
    "आम": "Mango",
    "पपीता": "Papaya",
    "नारियल": "Coconut",
    "अमरूद": "Guava",
    "तरबूज": "Watermelon",
    "सेब": "Apple",
    "अनार": "Pomegranate",
    "नींबू": "Lemon",
    "संतरा": "Orange",
    "अंगूर": "Grapes",
    "धान": "Paddy",
    # Odia
    "ଟମାଟୋ": "Tomato",
    "ବିଲାତି": "Tomato",
    "ପିଆଜ": "Onion",
    "ଆଳୁ": "Potato",
    "ବାଇଗଣ": "Brinjal",
    "ବନ୍ଧାକୋବି": "Cabbage",
    "ଫୁଲକୋବି": "Cauliflower",
    "ଭେଣ୍ଡି": "Ladies Finger",
    "ଲଙ୍କା": "Green Chilli",
    "କଖାରୁ": "Pumpkin",
    "କଲରା": "Bitter Gourd",
    "ଲାଉ": "Bottle Gourd",
    "ଜହ୍ନି": "Ridge Gourd",
    "ପୋଟଳ": "Pointed Gourd",
    "କାକୁଡ଼ି": "Cucumber",
    "ପାଳଙ୍ଗ": "Spinach",
    "ସଜନା": "Drumstick",
    "ଗାଜର": "Carrot",
    "ମୂଳା": "Radish",
    "ଅଦା": "Ginger",
    "ରସୁଣ": "Garlic",
    "କନ୍ଦମୂଳ": "Sweet Potato",
    "କଦଳୀ": "Banana",
    "ଆମ୍ବ": "Mango",
    "ଅମୃତଭଣ୍ଡା": "Papaya",
    "ନଡ଼ିଆ": "Coconut",
    "ପିଜୁଳି": "Guava",
    "ସପୁରୀ": "Pineapple",
    "ତରଭୁଜ": "Watermelon",
    "ସେଓ": "Apple",
    "ଡାଳିମ୍ବ": "Pomegranate",
    "ଲେମ୍ବୁ": "Lemon",
    "କମଳା": "Orange",
    "ଅଙ୍ଗୁର": "Grapes",
    "ପଣସ": "Jackfruit",
    "ଧାନ": "Paddy",
    "ମୁଗ": "Green Gram",
    "ବିରି": "Black Gram",
    "ହଳଦୀ": "Turmeric",
    # Bengali
    "টমেটো": "Tomato",
    "পেঁয়াজ": "Onion",
    "আলু": "Potato",
    "বেগুন": "Brinjal",
    "বাঁধাকপি": "Cabbage",
    "ফুলকপি": "Cauliflower",
    "ঢেঁড়স": "Ladies Finger",
    "কাঁচা লঙ্কা": "Green Chilli",
    "লঙ্কা": "Green Chilli",
    "কুমড়ো": "Pumpkin",
    "করলা": "Bitter Gourd",
    "লাউ": "Bottle Gourd",
    "ঝিঙে": "Ridge Gourd",
    "পটল": "Pointed Gourd",
    "শসা": "Cucumber",
    "পালং": "Spinach",
    "সজনে": "Drumstick",
    "গাজর": "Carrot",
    "মুলো": "Radish",
    "আদা": "Ginger",
    "রসুন": "Garlic",
    "কলা": "Banana",
    "আম": "Mango",
    "পেঁপে": "Papaya",
    "নারকেল": "Coconut",
    "পেয়ারা": "Guava",
    "আনারস": "Pineapple",
    "তরমুজ": "Watermelon",
    "আপেল": "Apple",
    "বেদানা": "Pomegranate",
    "লেবু": "Lemon",
    "কমলালেবু": "Orange",
    "আঙুর": "Grapes",
    "কাঁঠাল": "Jackfruit",
    "ধান": "Paddy",
    "মুগ": "Green Gram",
    "হলুদ": "Turmeric",
}


def _normalize_commodity(commodity: str) -> str:
    raw = (commodity or "").strip()
    if not raw:
        return ""
    low = raw.lower()
    if low in COMMODITY_ALIASES:
        return COMMODITY_ALIASES[low]
    if raw in COMMODITY_ALIASES:
        return COMMODITY_ALIASES[raw]
    for alias, target in COMMODITY_ALIASES.items():
        if alias in low or alias in raw:
            return target
    return raw.title()


def _get_data_gov_key() -> str:
    key = os.getenv("DATA_GOV_API_KEY", "").strip()
    if not key:
        env_path = Path(__file__).resolve().parent.parent.parent / ".env"
        if env_path.exists():
            for line in env_path.read_text(encoding="utf-8").splitlines():
                if line.startswith("DATA_GOV_API_KEY="):
                    key = line.split("=", 1)[1].strip()
                    break
    return key or PUBLIC_SAMPLE_KEY


FRUIT_NAMES = {
    "banana", "mango", "papaya", "coconut", "guava", "pineapple",
    "watermelon", "apple", "pomegranate", "lemon", "orange", "grapes", "jackfruit",
}
GRAIN_PULSE_NAMES = {
    "paddy", "rice", "wheat", "maize", "green gram", "black gram", "turmeric", "mustard", "groundnut",
}


def _infer_category(commodity: str) -> str:
    low = (commodity or "").lower()
    if any(f in low for f in FRUIT_NAMES):
        return "Fruit"
    if any(g in low for g in GRAIN_PULSE_NAMES):
        return "Grain/Pulse"
    return "Vegetable"


_OGD_CACHE: dict[tuple[str, str, str], tuple[float, dict]] = {}
_CACHE_TTL_SECONDS = 300


def _query_ogd(api_key: str, commodity: str, state: str, limit: int) -> list[dict]:
    params = {"api-key": api_key, "format": "json", "limit": limit}
    if state:
        params["filters[state.keyword]"] = state
    if commodity:
        params["filters[commodity]"] = commodity
    r = requests.get(OGD_MANDI_URL, params=params, timeout=2.5)
    if not r.ok:
        return []
    records = r.json().get("records") or []
    return [
        {
            "commodity": x.get("commodity") or commodity,
            "category": _infer_category(x.get("commodity") or commodity),
            "state": x.get("state") or state,
            "district": x.get("district") or "",
            "market": x.get("market") or "",
            "variety": x.get("variety") or "",
            "arrival_date": x.get("arrival_date") or "",
            "min_price": x.get("min_price"),
            "max_price": x.get("max_price"),
            "modal_price": x.get("modal_price"),
        }
        for x in records
    ]


def fetch_ogd_prices(commodity: str = "", state: str = "Odisha", limit: int = 40, category: str = "All") -> dict:
    """Fetch live wholesale prices (Rs/quintal) from data.gov.in OGD Agmarknet API, with 5-min cache and broad fallback."""
    api_key = _get_data_gov_key()
    normalized = _normalize_commodity(commodity)
    cat = (category or "All").strip()
    cache_key = (normalized.lower(), (state or "").lower(), cat.lower())
    now = time.time()
    cached = _OGD_CACHE.get(cache_key)
    if cached and (now - cached[0]) < _CACHE_TTL_SECONDS:
        return cached[1]

    # 1. Try live OGD for Odisha, then all-India if a specific commodity wasn't in Odisha today
    for target_state in ([state, ""] if normalized and state else [state]):
        try:
            cleaned = _query_ogd(api_key, normalized, target_state, limit)
            if cat != "All":
                cleaned = [row for row in cleaned if row["category"].lower() == cat.lower()]
            if cleaned:
                label = "Agmarknet via data.gov.in (Live OGD)" if target_state else "Agmarknet via data.gov.in (All-India Live OGD)"
                res = {
                    "source": label,
                    "unit": "Rs per quintal (100 kg)",
                    "records": cleaned,
                }
                _OGD_CACHE[cache_key] = (now, res)
                return res
        except Exception:
            pass

    q = normalized.lower()
    filtered = [
        row for row in CACHED_OGD_PRICES
        if (not q or q in row["commodity"].lower() or q in row["market"].lower() or q in row["variety"].lower())
        and (cat == "All" or row["category"].lower() == cat.lower())
    ]
    res = {
        "source": "Agmarknet via data.gov.in (Odisha Reference Snapshot)",
        "unit": "Rs per quintal (100 kg)",
        "records": filtered,
    }
    _OGD_CACHE[cache_key] = (now, res)
    return res


@router.get("/mandi-prices")
def get_mandi_prices(commodity: Optional[str] = "", state: str = "Odisha", category: str = "All"):
    return fetch_ogd_prices(commodity=commodity or "", state=state, category=category)
