import asyncio
import base64
import os
import re
from pathlib import Path
import requests

GNANI_BASE = "https://api.vachana.ai"
GNANI_LLM_MODEL = "evon-v3.5"
GNANI_TTS_MODEL = "timbre-v3.0"
TIMBRE_LANGUAGES = {
    "hi-IN", "en-IN", "bn-IN", "gu-IN", "kn-IN",
    "ml-IN", "mr-IN", "pa-IN", "ta-IN", "te-IN",
}

EDGE_TTS_VOICES = {
    "or-IN": "or-IN-SubhasiniNeural",
    "hi-IN": "hi-IN-SwaraNeural",
    "en-IN": "en-IN-NeerjaNeural",
    "bn-IN": "bn-IN-TanishaaNeural",
    "te-IN": "te-IN-ShrutiNeural",
    "mr-IN": "mr-IN-AarohiNeural",
}

SARVAM_LANG_MAP = {
    "or-IN": "od-IN",
    "hi-IN": "hi-IN",
    "en-IN": "en-IN",
    "bn-IN": "bn-IN",
    "te-IN": "te-IN",
    "mr-IN": "mr-IN",
}


def get_env_key(name: str) -> str:
    key = os.getenv(name, "").strip()
    if not key:
        env_path = Path(__file__).resolve().parent.parent.parent / ".env"
        if env_path.exists():
            for line in env_path.read_text(encoding="utf-8").splitlines():
                if line.startswith(f"{name}="):
                    key = line.split("=", 1)[1].strip()
                    break
    return key


def get_gnani_key() -> str:
    return get_env_key("GNANI_API_KEY")


def detect_red_flag(text: str) -> list[str]:
    """Detect PS1 red flags across English, Hindi, Odia, and Bengali."""
    t = (text or "").lower()

    def has(en_pat: str, indic: list[str]) -> bool:
        return bool(re.search(r"\b(?:" + en_pat + r")\b", t)) or any(w in t for w in indic)

    wide = has(
        "whole|entire|all|every|everywhere|across|spreading|poora|pura|poore|saara|saare|sara|sab|sabhi|har jagah",
        ["पूरे", "सारे", "सारा", "सभी", "हर जगह", "ସମସ୍ତ", "ସବୁ", "ସାରା", "ପୂରା", "পুরো", "সব", "সমস্ত"],
    )
    sudden = has("sudden|suddenly|overnight|achanak|achaanak", ["अचानक", "ହଠାତ୍", "হঠাৎ"])
    yellow = has("yellow|yellowing|peela|peeli|peele|pila|pili|pile", ["पील", "ହଳଦ", "হলুদ"])
    wilt = has("wilt|wilted|wilting|drooping|murjha\\w*|sookh\\w*|sukh\\w*", ["मुरझा", "सूख", "ଝାଉଁଳ", "ଶୁଖି", "শুকিয়ে", "ঝিমিয়ে"])
    pest = has("pest|pests|insect|insects|worm|worms|caterpillar|locust|locusts|keede|keeda|kide|kida|illi", ["कीड़", "कीट", "इल्ली", "ପୋକ", "পোকা"])
    swarm = has("swarm|swarms|thousands|infestation|jhund", ["झुंड", "झुण्ड", "ଦଳ", "ଝାଁକ", "ঝাঁক"])

    reasons = []
    if yellow and wide:
        reasons.append("widespread yellowing")
    if wilt and (wide or sudden):
        reasons.append("sudden or widespread wilting")
    if swarm or (pest and wide):
        reasons.append("pest swarm or severe pest spread")
    return reasons


def gnani_evon_answer(question: str, language: str, scheme_context: str) -> str | None:
    """Answer farmer queries in their chosen local language using Gnani Evon, Sarvam, or Gemini."""
    lang_names = {
        "or-IN": "Odia (ଓଡ଼ିଆ script only)",
        "hi-IN": "Hindi (हिन्दी script)",
        "en-IN": "English",
        "bn-IN": "Bengali (বাংলা script)",
        "te-IN": "Telugu (తెలుగు script)",
        "mr-IN": "Marathi (मराठी script)",
    }
    target_lang = lang_names.get(language, "Odia (ଓଡ଼ିଆ script only)")

    system_prompt = (
        "You are KrishakBandhu, a trusted AI assistant for Indian farmers (especially in Odisha). "
        f"You MUST write your entire reply in {target_lang} using 2-4 simple, clear sentences a farmer can understand. "
        "For government schemes (PM-KISAN, CM-KISAN Odisha, PMFBY, KCC, Soil Health Card, PMKSY), use ONLY the verified context provided below and never invent amounts or eligibility. "
        "For general farming, crop care, weather, or mandi prices, give practical guidance from the context."
    )
    user_prompt = f"Verified Context:\n{scheme_context}\n\nFarmer Question: {question}"

    # 1. Try Gnani Evon
    gnani_key = get_gnani_key()
    if gnani_key:
        try:
            resp = requests.post(
                f"{GNANI_BASE}/v1/chat/completions",
                headers={"X-API-Key-ID": gnani_key, "Content-Type": "application/json"},
                json={
                    "model": GNANI_LLM_MODEL,
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                    "temperature": 0.1,
                    "max_tokens": 350,
                    "reasoning_effort": "none",
                },
                timeout=20,
            )
            if resp.ok:
                return resp.json()["choices"][0]["message"]["content"].strip()
        except Exception:
            pass

    # 2. Try Sarvam LLM (sarvam-105b)
    sarvam_key = get_env_key("SARVAM_API_KEY")
    if sarvam_key:
        try:
            resp = requests.post(
                "https://api.sarvam.ai/v1/chat/completions",
                headers={"Authorization": f"Bearer {sarvam_key}", "Content-Type": "application/json"},
                json={
                    "model": "sarvam-105b",
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                    "temperature": 0.1,
                    "max_tokens": 350,
                },
                timeout=20,
            )
            if resp.ok:
                return resp.json()["choices"][0]["message"]["content"].strip()
        except Exception:
            pass

    # 3. Try Gemini (LLM_API_KEY)
    llm_key = get_env_key("LLM_API_KEY")
    if llm_key:
        try:
            resp = requests.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={llm_key}",
                json={
                    "contents": [{"parts": [{"text": f"{system_prompt}\n\n{user_prompt}"}]}],
                    "generationConfig": {"temperature": 0.1, "maxOutputTokens": 350},
                },
                timeout=20,
            )
            if resp.ok:
                candidates = resp.json().get("candidates") or []
                if candidates:
                    return candidates[0]["content"]["parts"][0]["text"].strip()
        except Exception:
            pass

    return None


async def _edge_tts_mp3(text: str, language: str) -> bytes | None:
    """Synthesize speech using Microsoft Edge Neural TTS (supports Odia or-IN)."""
    try:
        import edge_tts

        voice = EDGE_TTS_VOICES.get(language, "or-IN-SubhasiniNeural")
        comm = edge_tts.Communicate(text[:1500], voice)
        chunks: list[bytes] = []
        async for chunk in comm.stream():
            if chunk.get("type") == "audio":
                chunks.append(chunk["data"])
        audio = b"".join(chunks)
        return audio if audio else None
    except Exception:
        return None


def gnani_tts_wav(text: str, language: str, voice: str = "Shivani") -> bytes | None:
    """Backward-compatible helper returning WAV bytes from Gnani Timbre when available."""
    audio, media_type = gnani_tts_audio(text, language, voice=voice)
    return audio if media_type == "audio/wav" else None


def gnani_tts_audio(text: str, language: str, voice: str = "Shivani") -> tuple[bytes | None, str]:
    """Generate speech audio (WAV or MP3) for Odia and other Indian languages."""
    clean_text = (text or "").strip()
    if not clean_text:
        return None, ""

    # 1. Try Gnani Timbre (timbre-v2.5 supports language='or', timbre-v3.0 supports 10 Indic languages)
    gnani_key = get_gnani_key()
    if gnani_key:
        try:
            is_odia = language.startswith("or")
            payload = {
                "text": clean_text[:2000],
                "voice": "Nalini" if is_odia else voice,
                "model": "timbre-v2.5" if is_odia else GNANI_TTS_MODEL,
                "language": "or" if is_odia else language,
                "audio_config": {"sample_rate": 16000 if is_odia else 24000, "container": "wav"},
            }
            if is_odia or language in TIMBRE_LANGUAGES:
                resp = requests.post(
                    f"{GNANI_BASE}/api/v1/tts/inference",
                    headers={"X-API-Key-ID": gnani_key, "Content-Type": "application/json"},
                    json=payload,
                    timeout=20,
                )
                if resp.ok and resp.content[:4] == b"RIFF":
                    return resp.content, "audio/wav"
        except Exception:
            pass

    # 2. Try Sarvam Bulbul v3 TTS (supports od-IN)
    sarvam_key = get_env_key("SARVAM_API_KEY")
    if sarvam_key:
        try:
            resp = requests.post(
                "https://api.sarvam.ai/text-to-speech",
                headers={"api-subscription-key": sarvam_key, "Content-Type": "application/json"},
                json={
                    "text": clean_text[:1500],
                    "target_language_code": SARVAM_LANG_MAP.get(language, "od-IN"),
                    "model": "bulbul:v3",
                    "speaker": "shubh",
                },
                timeout=20,
            )
            if resp.ok:
                audios = resp.json().get("audios") or []
                if audios:
                    return base64.b64decode(audios[0]), "audio/wav"
        except Exception:
            pass

    # 3. Free neural fallback via edge-tts (native Odia or-IN-SubhasiniNeural + Indic voices)
    try:
        mp3_bytes = asyncio.run(_edge_tts_mp3(clean_text, language))
        if mp3_bytes:
            return mp3_bytes, "audio/mpeg"
    except RuntimeError:
        # If already inside an event loop, run in a worker thread
        import concurrent.futures

        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            mp3_bytes = pool.submit(asyncio.run, _edge_tts_mp3(clean_text, language)).result(timeout=20)
            if mp3_bytes:
                return mp3_bytes, "audio/mpeg"
    except Exception:
        pass

    return None, ""


def transcribe_audio(audio_bytes: bytes, filename: str, language: str) -> str | None:
    """Transcribe Odia/Indic audio via Sarvam saaras:v4 (od-IN) or Gnani STT."""
    sarvam_key = get_env_key("SARVAM_API_KEY")
    if sarvam_key:
        try:
            resp = requests.post(
                "https://api.sarvam.ai/speech-to-text",
                headers={"api-subscription-key": sarvam_key},
                files={"file": (filename or "voice.webm", audio_bytes, "audio/webm")},
                data={
                    "model": "saaras:v4",
                    "language_code": SARVAM_LANG_MAP.get(language, "od-IN"),
                    "mode": "transcribe",
                },
                timeout=30,
            )
            if resp.ok:
                return (resp.json().get("transcript") or "").strip() or None
        except Exception:
            pass

    gnani_key = get_gnani_key()
    if gnani_key and not language.startswith("or"):
        try:
            resp = requests.post(
                f"{GNANI_BASE}/stt/v3",
                headers={"X-API-Key-ID": gnani_key},
                files={"audio_file": (filename or "voice.wav", audio_bytes)},
                data={"language_code": language, "format": "verbatim"},
                timeout=30,
            )
            if resp.ok:
                return (resp.json().get("transcript") or "").strip() or None
        except Exception:
            pass

    return None
