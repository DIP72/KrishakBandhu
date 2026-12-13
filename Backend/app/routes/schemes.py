from pathlib import Path
from typing import List, Optional
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel

from app.routes.auth import get_optional_user

from app.services.gnani import (
    detect_red_flag,
    gnani_evon_answer,
    gnani_tts_audio,
    transcribe_audio,
)
from app.routes.mandi import CACHED_OGD_PRICES, COMMODITY_ALIASES, fetch_ogd_prices

router = APIRouter(prefix="/api", tags=["schemes"])

SCHEMES_DIR = Path(__file__).resolve().parent.parent.parent / "data" / "schemes"


class AskRequest(BaseModel):
    question: str
    language: str = "or-IN"


class TtsRequest(BaseModel):
    text: str
    language: str = "or-IN"


def _extract_documents_required(body: str, source_url: str) -> list[str]:
    """Extract document checklist items strictly from the '## Documents required' section of a scheme .md file."""
    in_docs = False
    raw_items = []
    for line in body.splitlines():
        s = line.strip()
        if s.startswith("## "):
            in_docs = s.lower().startswith("## documents")
            continue
        if in_docs and s:
            if "NOT FOUND ON SOURCE" in s.upper():
                return [f"Confirm required documents on official portal ({source_url})"]
            if s.startswith("- "):
                cleaned = s[2:].replace("UNVERIFIED:", "").strip()
                raw_items.append(cleaned)
    if not raw_items:
        return [f"Confirm required documents on official portal ({source_url})"]
    docs = []
    for item in raw_items:
        if "," in item and len(item) > 55:
            main_part = item.split("(from search snippet")[0].strip().rstrip(".")
            parts = [p.strip().lstrip("or ").strip() for p in main_part.split(",") if p.strip()]
            docs.extend(parts)
        else:
            docs.append(item)
    return docs[:8]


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
    meta["documents_required"] = _extract_documents_required(body, meta["source_url"])
    meta["qualification_note"] = "You may qualify — confirm eligibility and documents on the official portal."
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
    audio_bytes, media_type = gnani_tts_audio(req.text, req.language)
    if audio_bytes is None:
        raise HTTPException(status_code=422, detail="Server TTS unavailable; use browser speech fallback.")
    return Response(content=audio_bytes, media_type=media_type)


@router.post("/voice/stt")
async def speech_to_text(file: UploadFile = File(...), language: str = Form("or-IN")):
    audio_bytes = await file.read()
    transcript = transcribe_audio(audio_bytes, file.filename or "voice.webm", language)
    if not transcript:
        raise HTTPException(status_code=422, detail="Speech-to-text unavailable; please type your question.")
    return {"transcript": transcript, "language": language}


@router.post("/ask")
def ask_scheme_question(req: AskRequest, current_user: dict | None = Depends(get_optional_user)):
    q = req.question.lower().strip()
    schemes = load_all_schemes()
    profile_ctx = ""
    if current_user and (current_user.get("district") or current_user.get("preferred_crop")):
        profile_ctx = (
            f"\nFarmer Profile Context: District={current_user.get('district', 'Odisha')}, "
            f"Crop={current_user.get('preferred_crop', 'General')}."
        )

    # Check PS1 crop health red flags first
    red_flags = detect_red_flag(req.question)
    if red_flags:
        if req.language.startswith("or"):
            ans = (
                f"⚠️ ଫସଲରେ ଗୁରୁତର ଲକ୍ଷଣ ଦେଖାଯାଇଛି ({', '.join(red_flags)})। "
                "ଦୟାକରି ତୁରନ୍ତ ନିକଟସ୍ଥ କୃଷି ଅଧିକାରୀ କିମ୍ବା କିଷାନ କଲ୍ ସେଣ୍ଟର (1800-180-1551) ସହ ଯୋଗାଯୋଗ କରନ୍ତୁ।"
            )
        elif req.language.startswith("hi"):
            ans = (
                f"⚠️ फसल में गंभीर लक्षण पाए गए हैं ({', '.join(red_flags)})। "
                "कृपया तुरंत अपने नजदीकी कृषि अधिकारी या किसान कॉल सेंटर (1800-180-1551) से संपर्क करें।"
            )
        elif req.language.startswith("bn"):
            ans = (
                f"⚠️ ফসলে গুরুতর লক্ষণ দেখা গেছে ({', '.join(red_flags)})। "
                "অনুগ্রহ করে অবিলম্বে আপনার নিকটস্থ কৃষি আধিকারিক বা কিষাণ কল সেন্টার (1800-180-1551)-এ যোগাযোগ করুন।"
            )
        else:
            ans = (
                f"⚠️ Serious crop symptom detected ({', '.join(red_flags)}). "
                "Please contact your local Agriculture Officer / Village Agricultural Worker or Kisan Call Centre (1800-180-1551) immediately."
            )
        return {
            "answer": ans,
            "scheme": "Emergency Crop Advisory",
            "source_url": "https://agricoop.nic.in",
            "last_verified": "2026-12-13",
            "unsure": True,
            "red_flag": True,
        }

    # Check if the farmer is explicitly asking about any fruit / vegetable / crop mandi price
    import re
    price_intent = bool(
        re.search(r"\b(price|prices|mandi|cost|rate|rates|quintal|bhav|daam)\b", q)
        or any(kw in q for kw in ("भाव", "दाम", "मंडी", "ମଣ୍ଡି", "ଦର", "ମୂଲ୍ୟ", "କେତେ", "মান্ডি", "দাম", "দর", "কত"))
    )
    commodity = ""
    for alias, target in COMMODITY_ALIASES.items():
        if (alias.isascii() and re.search(r"\b" + re.escape(alias) + r"\b", q)) or (not alias.isascii() and alias in req.question):
            commodity = target
            break
    if not commodity:
        for row in CACHED_OGD_PRICES:
            base_name = row["commodity"].split("(")[0].strip().lower()
            if re.search(r"\b" + re.escape(base_name) + r"\b", q):
                commodity = row["commodity"].split("(")[0].strip()
                break

    if price_intent:
        if not commodity and current_user and current_user.get("preferred_crop"):
            commodity = current_user["preferred_crop"]
        category = "Fruit" if ("fruit" in q or "फल" in q or "ଫଳ" in q) and not commodity else "All"
        ogd = fetch_ogd_prices(commodity=commodity, state="Odisha", category=category)
        records = ogd.get("records", [])[:3]
        if records:
            lines = [
                f"{r['commodity']} at {r['market']} ({r['district']}): Modal Rs {r['modal_price']}/quintal (~Rs {round(float(r['modal_price']) / 100, 1)}/kg), range Rs {r['min_price']}-{r['max_price']}/qtl, arrival date {r['arrival_date']}."
                for r in records
            ]
            price_context = f"Verified OGD Mandi Prices ({ogd['source']}):\n" + "\n".join(lines)
            evon_price = gnani_evon_answer(req.question, req.language, price_context)
            top = records[0]
            per_kg = round(float(top["modal_price"]) / 100, 1)
            localized_price = {
                "or-IN": f"{top['market']} ରେ {top['commodity']} ର ମଣ୍ଡି ଦର କ୍ୱିଣ୍ଟାଲ ପିଛା ₹{top['modal_price']} (କିଲୋ ପିଛା ପ୍ରାୟ ₹{per_kg}) ଅଟେ।",
                "hi-IN": f"{top['market']} में {top['commodity']} का मंडी भाव ₹{top['modal_price']} प्रति क्विंटल (लगभग ₹{per_kg} प्रति किलो) है।",
                "bn-IN": f"{top['market']}-এ {top['commodity']}-এর মান্ডি দর কুইন্টাল প্রতি ₹{top['modal_price']} (কেজি প্রতি প্রায় ₹{per_kg})।",
                "te-IN": f"{top['market']} లో {top['commodity']} మండి ధర క్వింటాల్‌కు ₹{top['modal_price']} (కిలోకు సుమారు ₹{per_kg}).",
                "mr-IN": f"{top['market']} येथे {top['commodity']} चा मंडी भाव ₹{top['modal_price']} प्रति क्विंटल (सुमारे ₹{per_kg} प्रति किलो) आहे.",
            }.get(req.language, price_context)
            return {
                "answer": evon_price or localized_price,
                "scheme": ogd["source"],
                "source_url": "https://agmarknet.gov.in",
                "last_verified": top.get("arrival_date", "2026-12-13"),
                "unsure": False,
            }

    # Check if the farmer is asking about weather in Voice Q&A
    weather_keywords = ("weather", "temperature", "rain", "forecast", "humidity", "मौसम", "बारिश", "ପାଣିପାଗ", "ବର୍ଷା", "আবহাওয়া")
    if any(kw in q for kw in weather_keywords):
        city_match = re.search(r"(?:in|at|for|of)\s+([a-zA-Z\s]{2,25})", req.question, re.I)
        area = city_match.group(1).strip() if city_match else (current_user.get("district") if current_user and current_user.get("district") else "odisha")
        wx = get_weather(area=area)
        wx_context = (
            f"Live Weather Report for {wx['area']}: Temperature {wx['temp']}, "
            f"Condition: {wx['condition']}, Humidity: {wx['humidity']}, Wind: {wx['wind']}. "
            f"Advisory: {wx['advisory']}"
        )
        evon_wx = gnani_evon_answer(req.question, req.language, wx_context)
        localized_wx = {
            "or-IN": f"{wx['area']} ରେ ପାଣିପାଗ: ତାପମାତ୍ରା {wx['temp']}, ଆର୍ଦ୍ରତା {wx['humidity']}, ପବନ {wx['wind']}। {wx['advisory']}",
            "hi-IN": f"{wx['area']} का मौसम: तापमान {wx['temp']}, नमी {wx['humidity']}, हवा {wx['wind']}। {wx['advisory']}",
            "bn-IN": f"{wx['area']}-এর আবহাওয়া: তাপমাত্রা {wx['temp']}, আর্দ্রতা {wx['humidity']}, বাতাস {wx['wind']}।",
            "te-IN": f"{wx['area']} వాతావరణం: ఉష్ణోగ్రత {wx['temp']}, తేమ {wx['humidity']}, గాలి {wx['wind']}.",
            "mr-IN": f"{wx['area']} चे हवामान: तापमान {wx['temp']}, आर्द्रता {wx['humidity']}, वारा {wx['wind']}.",
        }.get(req.language, wx_context)
        return {
            "answer": evon_wx or localized_wx,
            "scheme": f"Weather ({wx['area']})",
            "source_url": "https://openweathermap.org",
            "last_verified": wx["last_verified"],
            "unsure": False,
        }

    # Domain knowledge base for Greetings, Schemes Overview, Soil, Crops, Fertilizer, Irrigation/Drought, Disease, and Helplines
    AGRI_TOPICS = [
        (
            ("hello", "hi", "namaskar", "help", "what can you do", "ନମସ୍କାର", "ଜୁହାର", "ସାହାଯ୍ୟ", "କଣ କରିପାରିବ", "নমস্কার", "হ্যালো", "সাহায্য", "কি করতে পারো", "नमस्ते", "मदद"),
            {
                "en-IN": "Namaskar! I am KrishakBandhu. Ask me about government schemes (PM-KISAN, CM-KISAN, PMFBY, KCC, Soil Health Card, PMKSY), live mandi prices for vegetables & fruits, weather, or crop care.",
                "or-IN": "ନମସ୍କାର! ମୁଁ କୃଷକବନ୍ଧୁ। ଆପଣ ମୋତେ ସରକାରୀ ଯୋଜନା (PM-KISAN, CM-KISAN, PMFBY, KCC, Soil Health Card, PMKSY), ପରିବା ଓ ଫଳ ମଣ୍ଡି ଦର, ପାଣିପାଗ ଏବଂ ଫସଲ ଯତ୍ନ ବିଷୟରେ ପଚାରିପାରିବେ।",
                "bn-IN": "নমস্কার! আমি কৃষকবন্ধু। আপনি আমাকে সরকারি প্রকল্প (PM-KISAN, CM-KISAN, PMFBY, KCC, Soil Health Card, PMKSY), সবজি ও ফলের মান্ডির দাম, আবহাওয়া এবং ফসলের যত্ন সম্পর্কে জিজ্ঞাসা করতে পারেন।",
                "hi-IN": "नमस्ते! मैं कृषकबंधु हूँ। आप मुझसे सरकारी योजनाओं (PM-KISAN, CM-KISAN, PMFBY, KCC, Soil Health Card, PMKSY), मंडी भाव, मौसम और फसल देखभाल के बारे में पूछ सकते हैं।",
            },
            "KrishakBandhu Assistant",
            "https://agricoop.nic.in",
        ),
        (
            ("helpline", "call", "phone", "number", "contact", "officer", "kvk", "ହେଲ୍ପଲାଇନ", "ନମ୍ବର", "ଫୋନ", "କଲ୍ ସେଣ୍ଟର", "হেল্পলাইন", "নম্বর", "ফোন", "কল সেন্টার", "हेल्पलाइन", "नंबर"),
            {
                "en-IN": "Farmer Helplines: Kisan Call Centre 1800-180-1551 (toll-free), Odisha Krushi Samrudhi 155333, PMFBY Crop Insurance 14447, and Disaster Emergency 1070.",
                "or-IN": "ଚାଷୀ ହେଲ୍ପଲାଇନ: କିଷାନ କଲ୍ ସେଣ୍ଟର 1800-180-1551 (ନିଃଶୁଳ୍କ), ଓଡ଼ିଶା କୃଷି ସମୃଦ୍ଧି 155333, PMFBY ଫସଲ ବୀମା 14447 ଏବଂ ବିପର୍ଯ୍ୟୟ ସହାୟତା 1070।",
                "bn-IN": "কৃষক হেল্পলাইন: কিষাণ কল সেন্টার 1800-180-1551 (টোল-ফ্রি), ওড়িশা কৃষি সমৃদ্ধি 155333, PMFBY ফসল বীমা 14447 এবং দুর্যোগ জরুরি নম্বর 1070।",
                "hi-IN": "किसान हेल्पलाइन: किसान कॉल सेंटर 1800-180-1551 (टोल-फ्री), ओडिशा कृषि समृद्धि 155333, PMFBY फसल बीमा 14447 और आपदा हेल्पलाइन 1070।",
            },
            "24x7 Farmer Helplines",
            "https://agricoop.nic.in",
        ),
        (
            ("soil", "clay", "loam", "loamy", "alluvial", "laterite", "sandy", "black soil", "red soil", "ph", "मिट्टी", "ମାଟି", "ଜମି", "মাটি", "জমি"),
            {
                "en-IN": "Soil Guide (ICAR / Odisha Agri): Alluvial & clay-loam soil is best for Paddy, Sugarcane, and Vegetables; Red & Laterite soil suits Pulses (Moong/Arhar), Groundnut, Millets, and Mango; Black soil holds moisture for Cotton & Soybean. Get free NPK & pH testing via the Soil Health Card scheme.",
                "or-IN": "ମାଟି ସୂଚନା (ICAR): ଦୋରସା ଓ ପଟୁ ମାଟି ଧାନ, ଆଖୁ ଓ ପନିପରିବା ପାଇଁ ଉତ୍ତମ। ଲାଲ୍ ଓ ମାଙ୍କଡ଼ା ପଥର ମାଟି ଡାଲି ଜାତୀୟ ଫସଲ (ମୁଗ, ହରଡ଼), ଚିନାବାଦାମ, ମାଣ୍ଡିଆ ଓ ଆମ୍ବ ପାଇଁ ଭଲ। ମାଗଣା ମାଟି ପରୀକ୍ଷା ପାଇଁ Soil Health Card ଯୋଜନା ବ୍ୟବହାର କରନ୍ତୁ।",
                "hi-IN": "मिट्टी सलाह (ICAR): दोमट और जलोढ़ मिट्टी धान, गन्ना और सब्जियों के लिए सर्वोत्तम है; लाल व लैटेराइट मिट्टी दालों, मूंगफली और बाजरा के लिए उपयुक्त है। मुफ्त मिट्टी व pH जांच के लिए मृदा स्वास्थ्य कार्ड (Soil Health Card) का उपयोग करें।",
                "bn-IN": "মাটির তথ্য (ICAR): পলি ও দোআঁশ মাটি ধান, আখ ও সবজির জন্য সেরা; লাল মাটি ডাল (মুগ/অড়হর), চিনাবাদাম ও আমের জন্য উপযুক্ত। বিনামূল্যে মাটি পরীক্ষার জন্য Soil Health Card ব্যবহার করুন।",
                "te-IN": "నేల సలహా (ICAR): ఒండ్రు మరియు లోమ్ నేలలు వరి, కూరగాయలకు శ్రేష్ఠం; ఎర్ర నేలలు పప్పుధాన్యాలు, వేరుశనగకు అనుకూలం. ఉచిత మట్టి పరీక్ష కోసం Soil Health Card ఉపయోగించండి.",
                "mr-IN": "माती सल्ला (ICAR): गाळाची व दोमट माती भात व भाज्यांसाठी उत्तम; काळी माती कापूस व सोयाबीनसाठी, तर लाल माती कडधान्य व भुईमुगासाठी योग्य आहे. मोफत चाचणीसाठी Soil Health Card वापरा.",
            },
            "Soil Health & Agronomy (ICAR)",
            "https://soilhealth.dac.gov.in/",
        ),
        (
            ("fertilizer", "manure", "compost", "urea", "dap", "npk", "nutrient", "खाद", "उर्वरक", "ସାର", "ୟୁରିଆ", "ଖତ", "সার", "ইউরিয়া", "ডিএপি", "জৈব সার"),
            {
                "en-IN": "Fertilizer Guidance: Apply balanced NPK based on your Soil Health Card report. Mix well-decomposed farmyard manure or vermicompost before sowing, and avoid excess Urea to reduce Rice Blast and pest attacks.",
                "or-IN": "ସାର ପରାମର୍ଶ: Soil Health Card ଅନୁଯାୟୀ ସନ୍ତୁଳିତ NPK ବ୍ୟବହାର କରନ୍ତୁ। ବୁଣିବା ପୂର୍ବରୁ ଗୋବର ଖତ କିମ୍ବା ଜିଆ ଖତ ଦିଅନ୍ତୁ ଏବଂ ଅଧିକ ୟୁରିଆ ବ୍ୟବହାର କମାନ୍ତୁ।",
                "bn-IN": "সার পরামর্শ: আপনার Soil Health Card রিপোর্ট অনুযায়ী সুষম NPK সার ব্যবহার করুন। বপনের আগে পচা গোবর সার বা কেঁচো সার মেশান এবং অতিরিক্ত ইউরিয়া এড়িয়ে চলুন।",
                "hi-IN": "उर्वरक सलाह: अपनी Soil Health Card रिपोर्ट के अनुसार संतुलित NPK डालें। बुवाई से पहले गोबर की खाद या वर्मीकम्पोस्ट मिलाएं और अधिक यूरिया से बचें।",
            },
            "Nutrient Management (ICAR)",
            "https://soilhealth.dac.gov.in/",
        ),
        (
            ("irrigation", "water", "drip", "sprinkler", "drought", "dry", "सिंचाई", "सूखा", "ଜଳସେଚନ", "ମରୁଡ଼ି", "ପାଣି", "ଜଳ", "সেচ", "জলসেচ", "জল", "খরা", "ড্রিপ"),
            {
                "en-IN": "Irrigation & Drought Guide: Use drip or sprinkler irrigation (eligible for PMKSY subsidy) to save up to 50% water. Apply organic straw mulching to retain soil moisture, and grow drought-tolerant crops like Ragi, Bajra, Jowar, or Arhar in dry areas.",
                "or-IN": "ଜଳସେଚନ ଓ ମରୁଡ଼ି ସୂଚନା: ପାଣି ସଞ୍ଚୟ ପାଇଁ ଡ୍ରିପ୍ କିମ୍ବା ସ୍ପ୍ରିଙ୍କଲର (PMKSY ସବସିଡି) ବ୍ୟବହାର କରନ୍ତୁ। ମାଟିରେ ନଡ଼ା ମଲଚିଂ କରନ୍ତୁ ଏବଂ ମରୁଡ଼ି ସହନଶୀଳ ମାଣ୍ଡିଆ, ବାଜରା କିମ୍ବା ହରଡ଼ ଚାଷ କରନ୍ତୁ।",
                "bn-IN": "সেচ ও খরা পরামর্শ: জল বাঁচাতে ড্রিপ বা স্প্রিংকলার সেচ (PMKSY ভর্তুকি) ব্যবহার করুন। মাটির আর্দ্রতা ধরে রাখতে খড়ের মালচিং করুন এবং খরা-সহনশীল রাগি, বাজরা বা অড়হর চাষ করুন।",
                "hi-IN": "सिंचाई और सूखा सलाह: 50% तक पानी बचाने के लिए ड्रिप या स्प्रिंकलर सिंचाई (PMKSY सब्सिडी) अपनाएं। नमी बनाए रखने के लिए मल्चिंग करें और सूखा-सहिष्णु बाजरा, रागी या अरहर उगाएं।",
            },
            "Irrigation & Drought (PMKSY / ICAR)",
            "https://pmksy.gov.in/",
        ),
        (
            ("crop", "grow", "sow", "kharif", "rabi", "zaid", "cultivate", "seed", "seeds", "फसल", "बुवाई", "ଚାଷ", "ଫସଲ", "ଧାନ", "ବିହନ", "ফসল", "চাষ", "ধান", "বীজ", "বপন"),
            {
                "en-IN": "Seasonal Crop Guide: Kharif (monsoon) suits Paddy, Maize, Arhar, Groundnut, and Cotton; Rabi (winter) suits Moong, Biri, Mustard, Potato, and Wheat; Zaid (summer) suits Summer Moong, Watermelon, and Vegetables.",
                "or-IN": "ଋତୁକାଳୀନ ଫସଲ ସୂଚନା: ଖରିଫ୍ ଋତୁରେ ଧାନ, ମକା, ହରଡ଼ ଓ ଚିନାବାଦାମ; ରବି ଋତୁରେ ମୁଗ, ବିରି, ସୋରିଷ, ଆଳୁ ଓ ଗହମ; ଏବଂ ଗ୍ରୀଷ୍ମ ଋତୁରେ ତରଭୁଜ ଓ ପନିପରିବା ଚାଷ ଭଲ ହୁଏ।",
                "bn-IN": "মৌসুমী ফসল নির্দেশিকা: খরিফ (বর্ষা) মরসুমে ধান, ভুট্টা, অড়হর ও চিনাবাদাম; রবি (শীত) মরসুমে মুগ, কলাই, সরিষা, আলু ও গম; এবং গ্রীষ্মকালে তরমুজ ও সবজি চাষ উপযুক্ত।",
                "hi-IN": "फसल सलाह: खरीफ में धान, मक्का, अरहर और मूंगफली; रबी में गेहूं, सरसों, चना और आलू; और जायद (गर्मी) में मूंग, तरबूज व सब्जियां उगाएं।",
            },
            "Seasonal Crop Guide (ICAR)",
            "https://agricoop.nic.in",
        ),
        (
            ("disease", "blight", "rust", "spot", "mildew", "curl", "pest", "insect", "leaf", "रोग", "कीट", "ରୋଗ", "ପୋକ", "କୀଟ", "ପତ୍ର", "রোগ", "পোকা", "পাতা", "কীট"),
            {
                "en-IN": "Crop Disease & Pest Help: Upload a clear photo in the 'Leaf Disease Detection (ML)' tab for instant screening. Before spraying any pesticide, confirm exact dosage with your local KVK or call Kisan Call Centre (1800-180-1551).",
                "or-IN": "ଫସଲ ରୋଗ ଓ ପୋକ ସହାୟତା: ତୁରନ୍ତ ଯାଞ୍ଚ ପାଇଁ 'Leaf Disease Detection' ଟ୍ୟାବ୍‌ରେ ପତ୍ରର ଫଟୋ ଅପଲୋଡ୍ କରନ୍ତୁ। କୌଣସି କୀଟନାଶକ ସିଞ୍ଚନ ପୂର୍ବରୁ KVK କିମ୍ବା 1800-180-1551 ରେ ପରାମର୍ଶ ନିଅନ୍ତୁ।",
                "bn-IN": "ফসলের রোগ ও পোকা সহায়তা: দ্রুত পরীক্ষার জন্য 'Leaf Disease Detection' ট্যাবে পাতার ছবি আপলোড করুন। কোনো কীটনাশক স্প্রে করার আগে স্থানীয় KVK বা 1800-180-1551 নম্বরে পরামর্শ নিন।",
                "hi-IN": "रोग और कीट सहायता: पत्ती की जांच के लिए 'Leaf Disease Detection (ML)' टैब में फोटो अपलोड करें। किसी भी दवा का छिड़काव करने से पहले KVK या किसान कॉल सेंटर (1800-180-1551) से पुष्टि करें।",
            },
            "Plant Health Advisory (ICAR / KVK)",
            "https://agricoop.nic.in",
        ),
        (
            ("scheme", "schemes", "yojana", "government", "subsidy", "benefit", "ଯୋଜନା", "ସରକାରୀ", "ସବସିଡି", "ସହାୟତା", "প্রকল্প", "যোজনা", "সরকারি", "ভর্তুকি", "সহায়তা", "योजना", "सरकारी"),
            {
                "en-IN": "Key Farmer Schemes: PM-KISAN (Rs 6,000/year), CM-KISAN Odisha (support for small/marginal & landless farmers), PMFBY (crop insurance), Kisan Credit Card (low-interest farm loans), Soil Health Card (soil testing), and PMKSY (drip/sprinkler irrigation). Ask about any scheme by name!",
                "or-IN": "ପ୍ରମୁଖ ଚାଷୀ ଯୋଜନା: PM-KISAN (ବର୍ଷକୁ ୬,୦୦୦ ଟଙ୍କା), CM-KISAN ଓଡ଼ିଶା, PMFBY (ଫସଲ ବୀମା), Kisan Credit Card (କମ୍ ସୁଧରେ ଋଣ), Soil Health Card (ମାଟି ପରୀକ୍ଷା) ଏବଂ PMKSY (ଜଳସେଚନ)। ଯେକୌଣସି ଯୋଜନାର ନାମ ପଚାରନ୍ତୁ!",
                "bn-IN": "প্রধান কৃষক প্রকল্পসমূহ: PM-KISAN (বছরে ৬,০০০ টাকা), CM-KISAN ওড়িশা, PMFBY (ফসল বীমা), Kisan Credit Card (কম সুদে কৃষি ঋণ), Soil Health Card (মাটি পরীক্ষা) এবং PMKSY (সেচ সহায়তা)। যেকোনো প্রকল্পের নাম লিখে জিজ্ঞাসা করুন!",
                "hi-IN": "प्रमुख किसान योजनाएं: PM-KISAN (₹6,000/वर्ष), CM-KISAN ओडिशा, PMFBY (फसल बीमा), किसान क्रेडिट कार्ड (कम ब्याज ऋण), मृदा स्वास्थ्य कार्ड और PMKSY (सिंचाई)। किसी भी योजना का नाम पूछें!",
            },
            "Government Agricultural Schemes",
            "https://agricoop.nic.in",
        ),
    ]

    for kws, lang_answers, topic_title, topic_url in AGRI_TOPICS:
        if any(re.search(r"\b" + re.escape(k) + r"\b", q) or (not k.isascii() and k in q) for k in kws):
            base_ans = lang_answers.get(req.language, lang_answers["en-IN"])
            evon_ans = gnani_evon_answer(req.question, req.language, base_ans)
            return {
                "answer": evon_ans or base_ans,
                "scheme": topic_title,
                "source_url": topic_url,
                "last_verified": "2026-12-13",
                "unsure": False,
            }

    # Match against scheme id, name, Odia keywords, or content
    odia_scheme_hints = {
        "pm-kisan": ("ପିଏମ-କିଷାନ", "ପିଏମ୍-କିଷାନ", "ପିଏମ କିଷାନ", "pm kisan", "pm-kisan", "6000", "୬୦୦୦", "পিএম-কিষাণ", "পিএম কিষাণ"),
        "cm-kisan-odisha": ("ସିଏମ-କିଷାନ", "ସିଏମ୍-କିଷାନ", "cm kisan", "cm-kisan", "4000", "୪୦୦୦", "সিএম-কিষাণ"),
        "pmfby": ("ଫସଲ ବୀମା", "ବୀମା", "fasal bima", "insurance", "pmfby", "ফসল বীমা", "বীমা"),
        "kisan-credit-card": ("କ୍ରେଡିଟ କାର୍ଡ", "ଋଣ", "kcc", "credit card", "loan", "ক্রেডিট কার্ড", "ঋণ"),
        "soil-health-card": ("ମୃତ୍ତିକା", "ମାଟି ପରୀକ୍ଷା", "soil health", "soil", "মৃত্তিকা", "মাটি পরীক্ষা"),
        "pmksy": ("ସିଞ୍ଚାଇ", "ଜଳସେଚନ", "irrigation", "drip", "pmksy", "সেচ", "জলসেচ"),
    }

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
        for hint in odia_scheme_hints.get(s["id"], ()):
            if hint in q or hint in req.question:
                score += 6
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

    evon_reply = gnani_evon_answer(req.question, req.language, context + profile_ctx)
    if evon_reply:
        return {
            "answer": evon_reply,
            "scheme": scheme_name,
            "source_url": source_url,
            "last_verified": last_verified,
            "unsure": False,
        }

    if best_match and best_score > 0:
        if req.language.startswith("or") and "## Odia summary" in best_match["content"]:
            part = best_match["content"].split("## Odia summary", 1)[1]
            if "\n## " in part:
                part = part.split("\n## ", 1)[0]
            odia_lines = [ln.strip() for ln in part.splitlines() if ln.strip() and not ln.strip().startswith("(")]
            if odia_lines:
                return {
                    "answer": " ".join(odia_lines),
                    "scheme": scheme_name,
                    "source_url": source_url,
                    "last_verified": last_verified,
                    "unsure": False,
                }
        bengali_summaries = {
            "pm-kisan": "পিএম-কিষাণ (PM-KISAN) প্রকল্পের অধীনে যোগ্য কৃষক পরিবার বছরে ৬,০০০ টাকা আর্থিক সহায়তা পায়, যা তিনটি সমান কিস্তিতে সরাসরি ব্যাঙ্ক অ্যাকাউন্টে জমা হয়। আবেদনের জন্য আধার ই-কেওয়াইসি বাধ্যতামূলক।",
            "cm-kisan-odisha": "সিএম-কিষাণ ওড়িশা প্রকল্প রাজ্যের ক্ষুদ্র ও প্রান্তিক কৃষকদের বছরে ৪,০০০ টাকা এবং ভূমিহীন কৃষি পরিবারকে ১২,৫০০ টাকা সহায়তা প্রদান করে (সরকারি পোর্টাল থেকে যাচাইযোগ্য)।",
            "pmfby": "প্রধানমন্ত্রী ফসল বীমা যোজনা (PMFBY) প্রাকৃতিক দুর্যোগ ও রোগপোকায় ফসলের ক্ষতির জন্য কৃষকদের বীমা সুরক্ষা দেয়।",
            "kisan-credit-card": "কিষাণ ক্রেডিট কার্ড (KCC) কৃষকদের চাষাবাদ ও আনুষঙ্গিক কাজের জন্য কম সুদে স্বল্পমেয়াদী কৃষি ঋণ প্রদান করে।",
            "soil-health-card": "মৃত্তিকা স্বাস্থ্য কার্ড (Soil Health Card) প্রকল্পে জমির মাটি পরীক্ষা করে ১২টি পুষ্টি উপাদানের রিপোর্ট এবং সঠিক সার ব্যবহারের পরামর্শ দেওয়া হয়।",
            "pmksy": "প্রধানমন্ত্রী কৃষি সিঞ্চাই যোজনা (PMKSY) প্রতিটি খেতে সেচ পৌঁছানো এবং ড্রিপ ও স্প্রিংকলার সেচের মাধ্যমে কম জলে বেশি ফসল উৎপাদনে সহায়তা করে।",
        }
        if req.language.startswith("bn") and best_match["id"] in bengali_summaries:
            return {
                "answer": bengali_summaries[best_match["id"]],
                "scheme": scheme_name,
                "source_url": source_url,
                "last_verified": last_verified,
                "unsure": False,
            }
        lines = [ln.strip() for ln in best_match["content"].splitlines() if ln.strip() and not ln.startswith("#")]
        en_summary = " ".join(lines[:3])
        localized_scheme = {
            "or-IN": f"{best_match['scheme']} ବିଷୟରେ: {en_summary}",
            "hi-IN": f"{best_match['scheme']} के बारे में: {en_summary}",
            "bn-IN": f"{best_match['scheme']} সম্পর্কে: {en_summary}",
            "te-IN": f"{best_match['scheme']} గురించి: {en_summary}",
            "mr-IN": f"{best_match['scheme']} बद्दल: {en_summary}",
        }.get(req.language, en_summary)
        return {
            "answer": localized_scheme,
            "scheme": scheme_name,
            "source_url": source_url,
            "last_verified": last_verified,
            "unsure": False,
        }

    # Hard Rule #1: Never invent scheme benefits/eligibility; say so and point to official portal
    if req.language.startswith("or"):
        msg = "ମୋ ପାଖରେ ଥିବା ସରକାରୀ ଯୋଜନା ତଥ୍ୟରେ ଏହି ପ୍ରଶ୍ନର ସଠିକ୍ ଉତ୍ତର ମିଳିଲା ନାହିଁ। ଦୟାକରି ସରକାରୀ ପୋର୍ଟାଲ୍ କିମ୍ବା କିଷାନ କଲ୍ ସେଣ୍ଟର (1800-180-1551) ସହ ଯୋଗାଯୋଗ କରନ୍ତୁ।"
    elif req.language.startswith("bn"):
        msg = "আমার কাছে থাকা যাচাইকৃত সরকারি প্রকল্পের তথ্যে এই প্রশ্নের উত্তর পাওয়া যায়নি। অনুগ্রহ করে সরকারি পোর্টাল দেখুন অথবা কিষাণ কল সেন্টার (1800-180-1551)-এ যোগাযোগ করুন।"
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
