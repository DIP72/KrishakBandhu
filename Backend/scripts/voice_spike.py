"""Standalone voice feasibility spike for Odia using gnani-vachana and raw REST API.

Checks:
1.  SDK: Programmatic STT and TTS language support for Odia.
2.  SDK: GnaniTTSClient synthesis of an Odia sentence with language="or".
2b. Raw HTTP: POST /api/v1/tts/inference with language="or" (fallback "or-IN" once).
3.  SDK: GnaniSTTClient transcription of samples/*.wav|*.mp3 with language_code="or".
3b. Raw HTTP: POST /stt/v3 with language_code="or-IN" (fallback "or" once).
4.  SDK: GnaniSTTClient transcription of the same samples with Hindi ("hi-IN").
"""

import os
from pathlib import Path

import requests
from dotenv import load_dotenv
from gnani.stt import GnaniSTTClient
from gnani.tts import SUPPORTED_TTS_LANGUAGES, AudioConfig, GnaniTTSClient

BASE_DIR = Path(__file__).resolve().parent
BACKEND_DIR = BASE_DIR.parent
ENV_PATH = BACKEND_DIR / ".env"
SAMPLES_DIR = BASE_DIR / "samples"
OUT_DIR = BASE_DIR / "out"

GNANI_BASE_URL = "https://api.vachana.ai"
TTS_REST_URL = f"{GNANI_BASE_URL}/api/v1/tts/inference"
STT_REST_URL = f"{GNANI_BASE_URL}/stt/v3"

ODIA_SENTENCE = (
    "ନମସ୍କାର, ମୁଁ କୃଷକବନ୍ଧୁ। ମୁଁ ଆପଣଙ୍କୁ ସରକାରୀ ଯୋଜନା ବିଷୟରେ ସାହାଯ୍ୟ କରିବି।"
)


def _format_error(exc: Exception) -> str:
    """Extract the most detailed error message/body available without leaking keys."""
    parts = [f"{type(exc).__name__}: {exc}"]
    for attr in ("status_code", "code", "body", "response_body"):
        val = getattr(exc, attr, None)
        if val is not None:
            parts.append(f"{attr}={val!r}")
    resp = getattr(exc, "response", None)
    if resp is not None:
        parts.append(f"http_status={getattr(resp, 'status_code', None)}")
        parts.append(f"response_text={getattr(resp, 'text', None)!r}")
    return " | ".join(parts)


def check_language_support() -> tuple[str, str]:
    """Check 1: List STT and TTS supported languages and verify Odia presence."""
    print("\n=== Check 1: Gnani SDK Language Support ===")
    stt_langs = GnaniSTTClient.supported_languages()
    tts_langs = sorted(SUPPORTED_TTS_LANGUAGES)

    odia_in_stt = any(
        k.lower() in {"or", "or-in"} or "odia" in v.lower() or "oriya" in v.lower()
        for k, v in stt_langs.items()
    )
    odia_in_tts = any(lang.lower() in {"or", "or-in"} for lang in tts_langs)

    print(f"STT supported_languages() ({len(stt_langs)}): {stt_langs}")
    print(f"Odia in STT supported languages: {odia_in_stt}")
    print(f"TTS SUPPORTED_TTS_LANGUAGES ({len(tts_langs)}): {tts_langs}")
    print(f"Odia in TTS supported languages: {odia_in_tts}")

    if odia_in_stt and odia_in_tts:
        return "PASS", "Odia present in both STT and TTS"
    return "FAIL", f"odia_in_stt={odia_in_stt}, odia_in_tts={odia_in_tts}"


def check_tts_odia_sdk(api_key: str | None) -> tuple[str, str]:
    """Check 2: SDK TTS synthesis in Odia with language='or'."""
    print("\n=== Check 2: Gnani SDK TTS in Odia ===")
    if not api_key:
        msg = "GNANI_API_KEY not set in backend/.env"
        print(f"Error: {msg}")
        return "FAIL", msg

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out_path = OUT_DIR / "tts_odia.wav"

    client = GnaniTTSClient(api_key=api_key)
    audio_bytes = client.synthesize(
        ODIA_SENTENCE,
        voice="Nalini",
        model="timbre-v2.5",
        language="or",
        audio_config=AudioConfig(
            sample_rate=16000, encoding="linear_pcm", container="wav"
        ),
        output_file=out_path,
    )
    print(f"Saved {len(audio_bytes)} bytes to {out_path}")
    return "PASS", f"Saved {len(audio_bytes)} bytes to {out_path.name}"


def check_tts_odia_raw(api_key: str | None) -> tuple[str, str]:
    """Check 2b: Raw HTTP TTS call with language='or', falling back once to 'or-IN'."""
    print("\n=== Check 2b: Raw HTTP TTS in Odia ===")
    if not api_key:
        msg = "GNANI_API_KEY not set in backend/.env"
        print(f"Error: {msg}")
        return "FAIL", msg

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out_path = OUT_DIR / "tts_odia_raw.wav"
    headers = {
        "X-API-Key-ID": api_key,
        "Content-Type": "application/json",
    }

    errors: list[str] = []
    for lang in ("or", "or-IN"):
        payload = {
            "text": ODIA_SENTENCE,
            "voice": "Nalini",
            "model": "timbre-v2.5",
            "language": lang,
            "speed": 1.0,
            "audio_config": {
                "sample_rate": 16000,
                "encoding": "linear_pcm",
                "container": "wav",
            },
        }
        resp = requests.post(TTS_REST_URL, headers=headers, json=payload, timeout=60)
        if resp.status_code == 200:
            out_path.write_bytes(resp.content)
            print(f"[language={lang}] HTTP 200 -> saved {len(resp.content)} bytes to {out_path}")
            return "PASS", f"language={lang}: saved {len(resp.content)} bytes to {out_path.name}"

        err = f"language={lang} -> HTTP {resp.status_code}: {resp.text}"
        print(f"[language={lang}] FAILED: HTTP {resp.status_code} | body={resp.text}")
        errors.append(err)

    return "FAIL", " ; ".join(errors)


def _get_sample_clips() -> list[Path]:
    SAMPLES_DIR.mkdir(parents=True, exist_ok=True)
    return sorted(
        p
        for p in SAMPLES_DIR.iterdir()
        if p.is_file() and p.suffix.lower() in {".wav", ".mp3"}
    )


def _run_stt_sdk_on_samples(
    api_key: str | None, language_code: str, label: str
) -> tuple[str, str]:
    """Run GnaniSTTClient.transcribe on every .wav/.mp3 in backend/scripts/samples/."""
    print(f"\n=== {label} (language_code='{language_code}') ===")
    if not api_key:
        msg = "GNANI_API_KEY not set in backend/.env"
        print(f"Error: {msg}")
        return "FAIL", msg

    clips = _get_sample_clips()
    if not clips:
        msg = f"No .wav/.mp3 files found in {SAMPLES_DIR}"
        print(msg)
        return "FAIL", msg

    client = GnaniSTTClient(api_key=api_key)
    successes = 0
    errors: list[str] = []

    for clip in clips:
        try:
            result = client.transcribe(clip, language_code=language_code)
            print(f"[{clip.name}] Transcript/Result: {result}")
            successes += 1
        except Exception as exc:
            err = _format_error(exc)
            print(f"[{clip.name}] ERROR: {err}")
            errors.append(f"{clip.name}: {err}")

    if successes == len(clips):
        return "PASS", f"Transcribed {successes}/{len(clips)} clip(s)"
    return "FAIL", f"{successes}/{len(clips)} succeeded; {'; '.join(errors)}"


def check_stt_odia_raw(api_key: str | None) -> tuple[str, str]:
    """Check 3b: Raw HTTP STT call with language_code='or-IN', falling back once to 'or'."""
    print("\n=== Check 3b: Raw HTTP STT in Odia ===")
    if not api_key:
        msg = "GNANI_API_KEY not set in backend/.env"
        print(f"Error: {msg}")
        return "FAIL", msg

    clips = _get_sample_clips()
    if not clips:
        msg = f"No .wav/.mp3 files found in {SAMPLES_DIR}"
        print(msg)
        return "FAIL", msg

    headers = {"X-API-Key-ID": api_key}
    successes = 0
    errors: list[str] = []

    for clip in clips:
        clip_ok = False
        clip_errors: list[str] = []
        for lang in ("or-IN", "or"):
            with open(clip, "rb") as f:
                resp = requests.post(
                    STT_REST_URL,
                    headers=headers,
                    files={"audio_file": f},
                    data={"language_code": lang, "format": "verbatim"},
                    timeout=60,
                )
            print(f"[{clip.name} | language_code={lang}] HTTP {resp.status_code} | body={resp.text}")
            if resp.status_code == 200:
                clip_ok = True
                successes += 1
                break
            clip_errors.append(f"language_code={lang} -> HTTP {resp.status_code}: {resp.text}")
        if not clip_ok:
            errors.append(f"{clip.name}: {' ; '.join(clip_errors)}")

    if successes == len(clips):
        return "PASS", f"Transcribed {successes}/{len(clips)} clip(s)"
    return "FAIL", f"{successes}/{len(clips)} succeeded; {'; '.join(errors)}"


def main() -> None:
    load_dotenv(ENV_PATH)
    api_key = os.getenv("GNANI_API_KEY")
    print(f"Loaded env from {ENV_PATH} | GNANI_API_KEY found: {bool(api_key)}")

    results: list[tuple[str, str, str]] = []

    checks = [
        ("1.  SDK language support (Odia)", check_language_support),
        ("2.  SDK TTS Odia (language='or')", lambda: check_tts_odia_sdk(api_key)),
        ("2b. Raw HTTP TTS Odia ('or' / 'or-IN')", lambda: check_tts_odia_raw(api_key)),
        (
            "3.  SDK STT Odia (language_code='or')",
            lambda: _run_stt_sdk_on_samples(api_key, "or", "Check 3: Gnani SDK STT in Odia"),
        ),
        ("3b. Raw HTTP STT Odia ('or-IN' / 'or')", lambda: check_stt_odia_raw(api_key)),
        (
            "4.  SDK STT Hindi fallback ('hi-IN')",
            lambda: _run_stt_sdk_on_samples(
                api_key, "hi-IN", "Check 4: Gnani SDK STT with Hindi"
            ),
        ),
    ]

    for name, fn in checks:
        try:
            status, detail = fn()
        except Exception as exc:
            detail = _format_error(exc)
            print(f"ERROR in {name}: {detail}")
            status = "FAIL"
        results.append((name, status, detail))

    print("\n" + "=" * 88)
    print(f"{'CHECK':<40} | {'STATUS':<6} | DETAILS / RAW ERROR")
    print("-" * 88)
    for name, status, detail in results:
        print(f"{name:<40} | {status:<6} | {detail}")
    print("=" * 88)


if __name__ == "__main__":
    main()
