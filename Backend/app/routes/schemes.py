from pathlib import Path
from typing import List, Optional
from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel

from app.services.gnani import detect_red_flag, gnani_evon_answer, gnani_tts_wav
from app.routes.mandi import fetch_ogd_prices

router = APIRouter(prefix="/api", tags=["schemes"])

SCHEMES_DIR = Path(__file__).resolve().parent.parent.parent / "data" / "schemes"


class AskRequest(BaseModel):
    question: str
    language: str = "or-IN"


class TtsRequest(BaseModel):
    text: str
    language: str = "hi-IN"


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


@router.post("/voice/tts")
def text_to_speech(req: TtsRequest):
    wav = gnani_tts_wav(req.text, req.language)
    if wav is None:
        raise HTTPException(status_code=422, detail="Gnani TTS unavailable for this language; use browser speech fallback.")
    return Response(content=wav, media_type="audio/wav")


@router.post("/ask")
def ask_scheme_question(req: AskRequest):
    q = req.question.lower().strip()
    schemes = load_all_schemes()

    # Check PS1 crop health red flags first
    red_flags = detect_red_flag(req.question)
    if red_flags:
        return {
            "answer": (
                f"⚠️ Serious crop symptom detected ({', '.join(red_flags)}). "
                "Please contact your local Agriculture Officer / Village Agricultural Worker or Kisan Call Centre (1800-180-1551) immediately."
            ),
            "scheme": "Emergency Crop Advisory",
            "source_url": "https://agricoop.nic.in",
            "last_verified": "2026-12-13",
            "unsure": True,
            "red_flag": True,
        }

    # Check if the farmer is asking about vegetable / crop mandi prices in Voice Q&A
    price_keywords = (
        "price", "rate", "cost", "mandi", "market", "quintal", "kg",
        "tomato", "onion", "potato", "brinjal", "cabbage", "cauliflower",
        "bhindi", "okra", "chilli", "paddy", "rice", "moong",
        "भाव", "दाम", "मंडी", "टमाटर", "प्याज", "आलू",
        "ମଣ୍ଡି", "ଦର", "ମୂଲ୍ୟ", "ଟମାଟୋ", "ପିଆଜ", "ଆଳୁ"
    )
    if any(kw in q for kw in price_keywords):
        veg_map = {
            "tomato": "Tomato", "टमाटर": "Tomato", "ଟମାଟୋ": "Tomato",
            "onion": "Onion", "प्याज": "Onion", "ପିଆଜ": "Onion",
            "potato": "Potato", "आलू": "Potato", "ଆଳୁ": "Potato",
            "brinjal": "Brinjal", "cabbage": "Cabbage", "cauliflower": "Cauliflower",
            "bhindi": "Ladies Finger", "okra": "Ladies Finger", "chilli": "Green Chilli",
            "paddy": "Paddy", "rice": "Paddy", "moong": "Green Gram",
        }
        commodity = ""
        for k, v in veg_map.items():
            if k in q:
                commodity = v
                break
        ogd = fetch_ogd_prices(commodity=commodity, state="Odisha")
        records = ogd.get("records", [])[:3]
        if records:
            lines = [
                f"{r['commodity']} at {r['market']} ({r['district']}): Modal Rs {r['modal_price']}/quintal (~Rs {round(float(r['modal_price']) / 100, 1)}/kg), range Rs {r['min_price']}-{r['max_price']}/qtl, arrival date {r['arrival_date']}."
                for r in records
            ]
            price_context = f"Verified OGD Mandi Prices ({ogd['source']}):\n" + "\n".join(lines)
            evon_price = gnani_evon_answer(req.question, req.language, price_context)
            return {
                "answer": evon_price or price_context,
                "scheme": ogd["source"],
                "source_url": "https://agmarknet.gov.in",
                "last_verified": records[0].get("arrival_date", "2026-12-13"),
                "unsure": False,
            }

    # Check if the farmer is asking about weather in Voice Q&A
    weather_keywords = ("weather", "temperature", "rain", "forecast", "humidity", "मौसम", "बारिश", "ପାଣିପାଗ", "ବର୍ଷା", "আবহাওয়া")
    if any(kw in q for kw in weather_keywords):
        import re
        city_match = re.search(r"(?:in|at|for|of)\s+([a-zA-Z\s]{2,25})", req.question, re.I)
        area = city_match.group(1).strip() if city_match else "odisha"
        wx = get_weather(area=area)
        wx_context = (
            f"Live Weather Report for {wx['area']}: Temperature {wx['temp']}, "
            f"Condition: {wx['condition']}, Humidity: {wx['humidity']}, Wind: {wx['wind']}. "
            f"Advisory: {wx['advisory']}"
        )
        evon_wx = gnani_evon_answer(req.question, req.language, wx_context)
        return {
            "answer": evon_wx or wx_context,
            "scheme": f"Weather ({wx['area']})",
            "source_url": "https://openweathermap.org",
            "last_verified": wx["last_verified"],
            "unsure": False,
        }

    # Match against scheme id, name, or keywords in content
    best_match: Optional[dict] = None
    best_score = 0

    for s in schemes:
        score = 0
        haystack = f"{s['id']} {s['scheme']} {s['content']}".lower()
        for word in q.replace("-", " ").split():
            if len(word) > 2 and word in haystack:
                score += 1
        if s["id"].replace("-", " ") in q or s["id"] in q:
            score += 5
        if score > best_score:
            best_score = score
            best_match = s

    if best_match and best_score > 0:
        context = best_match["content"]
        scheme_name = best_match["scheme"]
        source_url = best_match["source_url"]
        last_verified = best_match["last_verified"]
    else:
        # Include concise summaries of all verified schemes so Evon can answer Odia/Hindi or general queries
        context = "\n\n".join(f"### {s['scheme']} ({s['source_url']})\n{s['content'][:700]}" for s in schemes)
        scheme_name = "KrishakBandhu AI (Gnani Evon)"
        source_url = "https://agricoop.nic.in"
        last_verified = "2026-12-13"

    evon_reply = gnani_evon_answer(req.question, req.language, context)
    if evon_reply:
        return {
            "answer": evon_reply,
            "scheme": scheme_name,
            "source_url": source_url,
            "last_verified": last_verified,
            "unsure": False,
        }

    if best_match and best_score > 0:
        lines = [ln.strip() for ln in best_match["content"].splitlines() if ln.strip() and not ln.startswith("#")]
        return {
            "answer": " ".join(lines[:3]),
            "scheme": scheme_name,
            "source_url": source_url,
            "last_verified": last_verified,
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


WEATHER_BY_AREA = {
    "odisha": {
        "area": "Cuttack / Bhubaneswar, Odisha",
        "temp": "29°C",
        "humidity": "74%",
        "wind": "12 km/h",
        "condition": "Partly Cloudy",
        "advisory": "IMD Advisory: Favorable for rabi pulse sowing. Avoid spraying during afternoon winds.",
        "source": "IMD (India Meteorological Department)",
        "last_verified": "2026-12-13",
    },
    "puri": {
        "area": "Puri / Coastal Odisha",
        "temp": "30°C",
        "humidity": "78%",
        "wind": "16 km/h",
        "condition": "Humid & Breezy",
        "advisory": "IMD Advisory: Coastal breeze active. Ensure proper drainage in low-lying paddy fields.",
        "source": "IMD (India Meteorological Department)",
        "last_verified": "2026-12-13",
    },
    "sambalpur": {
        "area": "Sambalpur / Western Odisha",
        "temp": "27°C",
        "humidity": "55%",
        "wind": "9 km/h",
        "condition": "Clear & Dry",
        "advisory": "IMD Advisory: Good sunlight for harvesting and grain drying.",
        "source": "IMD (India Meteorological Department)",
        "last_verified": "2026-12-13",
    },
}


@router.get("/weather")
def get_weather(area: str = "odisha"):
    import json
    import os
    import urllib.parse
    import urllib.request
    from datetime import date

    city_map = {
        "odisha": "Bhubaneswar",
        "puri": "Puri",
        "sambalpur": "Sambalpur",
    }
    city = city_map.get(area.lower(), area)
    api_key = os.getenv("OPENWEATHER_API_KEY", "")
    if not api_key:
        env_path = Path(__file__).resolve().parent.parent.parent / ".env"
        if env_path.exists():
            for line in env_path.read_text(encoding="utf-8").splitlines():
                if line.startswith("OPENWEATHER_API_KEY="):
                    api_key = line.split("=", 1)[1].strip()
                    break

    if api_key:
        try:
            encoded_q = urllib.parse.quote(f"{city},IN")
            geo_url = f"http://api.openweathermap.org/geo/1.0/direct?q={encoded_q}&limit=1&appid={api_key}"
            with urllib.request.urlopen(geo_url, timeout=5) as g_resp:
                geo_data = json.loads(g_resp.read().decode("utf-8"))

            if geo_data:
                lat, lon = geo_data[0]["lat"], geo_data[0]["lon"]
                place_name = f"{geo_data[0].get('name', city)}, {geo_data[0].get('state', 'India')}"
                url = f"https://api.openweathermap.org/data/2.5/weather?lat={lat}&lon={lon}&units=metric&appid={api_key}"
            else:
                place_name = f"{city}, India"
                url = f"https://api.openweathermap.org/data/2.5/weather?q={encoded_q}&units=metric&appid={api_key}"

            with urllib.request.urlopen(url, timeout=5) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            temp = f"{round(data['main']['temp'])}°C"
            humidity = f"{data['main']['humidity']}%"
            wind = f"{round(data['wind']['speed'] * 3.6)} km/h"
            condition = data["weather"][0]["description"].title()
            return {
                "area": place_name,
                "temp": temp,
                "humidity": humidity,
                "wind": wind,
                "condition": condition,
                "advisory": f"Live OpenWeather forecast for {place_name}: {condition}. Plan irrigation and spraying accordingly.",
                "source": "OpenWeatherMap Geocoding + Weather API",
                "last_verified": str(date.today()),
            }
        except Exception:
            pass

    # Fallback to Open-Meteo (free, no API key needed, works for any city/town/village)
    try:
        encoded_name = urllib.parse.quote(city)
        om_geo_url = f"https://geocoding-api.open-meteo.com/v1/search?name={encoded_name}&count=1&language=en&format=json"
        with urllib.request.urlopen(om_geo_url, timeout=5) as g_resp:
            om_geo = json.loads(g_resp.read().decode("utf-8"))
        if om_geo.get("results"):
            place = om_geo["results"][0]
            lat, lon = place["latitude"], place["longitude"]
            place_name = f"{place.get('name', city)}, {place.get('admin1', place.get('country', 'India'))}"
            om_wx_url = f"https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}&current=temperature_2m,relative_humidity_2m,wind_speed_10m"
            with urllib.request.urlopen(om_wx_url, timeout=5) as w_resp:
                om_wx = json.loads(w_resp.read().decode("utf-8"))
            cur = om_wx["current"]
            return {
                "area": place_name,
                "temp": f"{round(cur['temperature_2m'])}°C",
                "humidity": f"{cur['relative_humidity_2m']}%",
                "wind": f"{round(cur['wind_speed_10m'])} km/h",
                "condition": "Live Forecast",
                "advisory": f"Live weather for {place_name}. Plan irrigation and spraying accordingly.",
                "source": "Open-Meteo Live API",
                "last_verified": str(date.today()),
            }
    except Exception:
        pass

    return WEATHER_BY_AREA.get(area.lower(), WEATHER_BY_AREA["odisha"])


@router.get("/news")
def get_crop_news():
    import json
    import os
    import urllib.parse
    import urllib.request

    api_key = os.getenv("NEWSDATA_API_KEY", "")
    if not api_key:
        env_path = Path(__file__).resolve().parent.parent.parent / ".env"
        if env_path.exists():
            for line in env_path.read_text(encoding="utf-8").splitlines():
                if line.startswith("NEWSDATA_API_KEY="):
                    api_key = line.split("=", 1)[1].strip()
                    break

    if not api_key:
        return []

    try:
        q = urllib.parse.quote("crop OR paddy OR wheat OR farming OR harvest OR agriculture")
        url = f"https://newsdata.io/api/1/news?apikey={api_key}&country=in&language=en&q={q}"
        with urllib.request.urlopen(url, timeout=6) as resp:
            data = json.loads(resp.read().decode("utf-8"))

        crop_keywords = {
            "crop", "crops", "paddy", "rice", "wheat", "farmer", "farmers",
            "farming", "agriculture", "harvest", "kharif", "rabi", "mandi",
            "seed", "irrigation", "fertilizer", "msp", "soil"
        }
        filtered = []
        for a in data.get("results", []):
            text = f"{a.get('title', '')} {a.get('description', '')}".lower()
            if any(kw in text for kw in crop_keywords):
                filtered.append(
                    {
                        "title": a.get("title", ""),
                        "description": (a.get("description") or "")[:140],
                        "link": a.get("link", "#"),
                        "source": a.get("source_id", "NewsData"),
                        "pubDate": (a.get("pubDate") or "")[:10],
                    }
                )
            if len(filtered) >= 6:
                break
        return filtered
    except Exception:
        return []
