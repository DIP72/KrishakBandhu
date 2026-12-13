import os
import re
from pathlib import Path
import requests

GNANI_BASE = "https://api.vachana.ai"
GNANI_LLM_MODEL = "evon-v3.5"
GNANI_TTS_MODEL = "timbre-v3.0"
TIMBRE_LANGUAGES = {
    "hi-IN", "en-IN", "bn-IN", "gu-IN", "kn-IN",
    "ml-IN", "mr-IN", "pa-IN", "ta-IN", "te-IN"
}


def get_gnani_key() -> str:
    key = os.getenv("GNANI_API_KEY", "").strip()
    if not key:
        env_path = Path(__file__).resolve().parent.parent.parent / ".env"
        if env_path.exists():
            for line in env_path.read_text(encoding="utf-8").splitlines():
                if line.startswith("GNANI_API_KEY="):
                    key = line.split("=", 1)[1].strip()
                    break
    return key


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
    """Use Gnani Evon (evon-v3.5) strictly grounded in verified scheme documents."""
    key = get_gnani_key()
    if not key:
        return None

    lang_names = {
        "or-IN": "Odia",
        "hi-IN": "Hindi",
        "en-IN": "English",
        "bn-IN": "Bengali",
        "te-IN": "Telugu",
        "mr-IN": "Marathi",
    }
    target_lang = lang_names.get(language, "English")

    system_prompt = (
        "You are KrishakBandhu, a trusted AI assistant for Indian farmers (especially in Odisha). "
        f"Reply in clear, simple {target_lang} (2-4 short sentences). "
        "For government schemes (PM-KISAN, CM-KISAN Odisha, PMFBY, KCC, Soil Health Card, PMKSY), use ONLY the verified scheme context provided below and never invent amounts or eligibility. "
        "For general farming, crop care, weather, or soil questions, give safe, practical agricultural guidance and advise confirming any chemical/pesticide dosage with a local Agriculture Officer or Kisan Call Centre (1800-180-1551)."
    )
    user_prompt = f"Verified Scheme Context:\n{scheme_context}\n\nFarmer Question: {question}"

    try:
        resp = requests.post(
            f"{GNANI_BASE}/v1/chat/completions",
            headers={"X-API-Key-ID": key, "Content-Type": "application/json"},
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
            timeout=25,
        )
        resp.raise_for_status()
        return resp.json()["choices"][0]["message"]["content"].strip()
    except Exception:
        return None


def gnani_tts_wav(text: str, language: str, voice: str = "Shivani") -> bytes | None:
    """Generate speech via Gnani Timbre (timbre-v3.0), or edge-tts fallback."""
    key = get_gnani_key()
    if key and language in TIMBRE_LANGUAGES and text.strip():
        try:
            resp = requests.post(
                f"{GNANI_BASE}/api/v1/tts/inference",
                headers={"X-API-Key-ID": key, "Content-Type": "application/json"},
                json={
                    "text": text[:2000],
                    "voice": voice,
                    "model": GNANI_TTS_MODEL,
                    "language": language,
                    "audio_config": {"sample_rate": 24000, "container": "wav"},
                },
                timeout=20,
            )
            if resp.ok and resp.content[:4] == b"RIFF":
                return resp.content
        except Exception:
            pass

    # Fallback to edge-tts neural voices (supports Odia, Hindi, English, Bengali, Telugu, Marathi)
    edge_voices = {
        "or-IN": "or-IN-SubhasiniNeural",
        "hi-IN": "hi-IN-SwaraNeural",
        "en-IN": "en-IN-NeerjaNeural",
        "bn-IN": "bn-IN-TanishaaNeural",
        "te-IN": "te-IN-ShrutiNeural",
        "mr-IN": "mr-IN-AarohiNeural",
    }
    edge_voice = edge_voices.get(language)
    if edge_voice and text.strip():
        try:
            import asyncio
            import edge_tts

            async def _synth() -> bytes:
                comm = edge_tts.Communicate(text[:2000], edge_voice)
                chunks = []
                async for chunk in comm.stream():
                    if chunk["type"] == "audio":
                        chunks.append(chunk["data"])
                return b"".join(chunks)

            audio_bytes = asyncio.run(_synth())
            if audio_bytes:
                return audio_bytes
        except Exception:
            pass
    return None
