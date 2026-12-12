"""Standalone STT feasibility spike for Odia using Sarvam AI (plus Gnani hi-IN side check).

Checks:
1. Measure duration (seconds) of each .wav in backend/scripts/samples/ and warn if > 30s.
2. Send each .wav to Sarvam STT (POST https://api.sarvam.ai/speech-to-text) with language_code="od-IN".
3. Side check: send the same .wav clips to Gnani STT SDK with language_code="hi-IN" (60s timeout).
"""

import contextlib
import os
import wave
from pathlib import Path

import requests
from dotenv import load_dotenv
from gnani.stt import GnaniSTTClient

BASE_DIR = Path(__file__).resolve().parent
BACKEND_DIR = BASE_DIR.parent
ENV_PATH = BACKEND_DIR / ".env"
SAMPLES_DIR = BASE_DIR / "samples"

SARVAM_STT_URL = "https://api.sarvam.ai/speech-to-text"
SARVAM_ODIA_CODE = "od-IN"
SARVAM_MODEL = "saaras:v4"
SARVAM_MODE = "transcribe"


def _get_wav_clips() -> list[Path]:
    SAMPLES_DIR.mkdir(parents=True, exist_ok=True)
    return sorted(
        p for p in SAMPLES_DIR.iterdir() if p.is_file() and p.suffix.lower() == ".wav"
    )


def _wav_duration_seconds(path: Path) -> float:
    with contextlib.closing(wave.open(str(path), "rb")) as wf:
        frames = wf.getnframes()
        rate = wf.getframerate()
        return frames / float(rate) if rate else 0.0


def check_clip_durations(clips: list[Path]) -> tuple[str, str]:
    """Check 2: Print duration of each .wav clip and warn if any clip is > 30 seconds."""
    print("\n=== Check: Clip Durations (.wav) ===")
    if not clips:
        msg = f"No .wav files found in {SAMPLES_DIR}"
        print(msg)
        return "FAIL", msg

    over_30: list[str] = []
    for clip in clips:
        dur = _wav_duration_seconds(clip)
        warn = " [WARNING: > 30s!]" if dur > 30.0 else ""
        print(f"[{clip.name}] duration = {dur:.2f}s{warn}")
        if dur > 30.0:
            over_30.append(f"{clip.name} ({dur:.2f}s)")

    if over_30:
        return "PASS", f"{len(clips)} clip(s) checked; >30s warning: {', '.join(over_30)}"
    return "PASS", f"{len(clips)} clip(s) checked, all <= 30s"


def check_sarvam_stt(api_key: str | None, clips: list[Path]) -> tuple[str, str]:
    """Check 1: Send each .wav to Sarvam STT with language_code='od-IN'."""
    print(f"\n=== Check: Sarvam STT (language_code='{SARVAM_ODIA_CODE}', model='{SARVAM_MODEL}') ===")
    if not api_key:
        msg = "SARVAM_API_KEY not set in backend/.env"
        print(f"Error: {msg}")
        return "FAIL", msg
    if not clips:
        msg = f"No .wav files found in {SAMPLES_DIR}"
        print(msg)
        return "FAIL", msg

    headers = {"api-subscription-key": api_key}
    successes = 0
    errors: list[str] = []

    for clip in clips:
        with open(clip, "rb") as f:
            resp = requests.post(
                SARVAM_STT_URL,
                headers=headers,
                files={"file": (clip.name, f, "audio/wav")},
                data={
                    "model": SARVAM_MODEL,
                    "language_code": SARVAM_ODIA_CODE,
                    "mode": SARVAM_MODE,
                },
                timeout=60,
            )
        if resp.status_code == 200:
            body = resp.json()
            transcript = body.get("transcript", body)
            print(f"[{clip.name}] HTTP {resp.status_code} | transcript={transcript!r}")
            successes += 1
        else:
            err = f"HTTP {resp.status_code}: {resp.text}"
            print(f"[{clip.name}] FAILED | {err}")
            errors.append(f"{clip.name}: {err}")

    if successes == len(clips):
        return "PASS", f"Transcribed {successes}/{len(clips)} clip(s)"
    return "FAIL", f"{successes}/{len(clips)} succeeded; {'; '.join(errors)}"


def check_gnani_hi_in_side(api_key: str | None, clips: list[Path]) -> tuple[str, str]:
    """Check 3 (side check): Send the same .wav clips to Gnani STT SDK with hi-IN (60s timeout)."""
    print("\n=== Side Check: Gnani STT SDK (language_code='hi-IN', timeout=60s) ===")
    if not api_key:
        msg = "GNANI_API_KEY not set in backend/.env"
        print(f"Error: {msg}")
        return "FAIL", msg
    if not clips:
        msg = f"No .wav files found in {SAMPLES_DIR}"
        print(msg)
        return "FAIL", msg

    client = GnaniSTTClient(api_key=api_key, timeout=60)
    successes = 0
    errors: list[str] = []

    for clip in clips:
        try:
            result = client.transcribe(clip, language_code="hi-IN")
            print(f"[{clip.name}] Result: {result}")
            successes += 1
        except (requests.exceptions.Timeout, TimeoutError) as exc:
            err = f"Timed out after 60s: {exc}"
            print(f"[{clip.name}] TIMEOUT: {err}")
            errors.append(f"{clip.name}: {err}")
        except Exception as exc:
            err = f"{type(exc).__name__}: {exc}"
            print(f"[{clip.name}] ERROR: {err}")
            errors.append(f"{clip.name}: {err}")

    if successes == len(clips):
        return "PASS", f"Transcribed {successes}/{len(clips)} clip(s)"
    return "FAIL", f"{successes}/{len(clips)} succeeded; {'; '.join(errors)}"


def main() -> None:
    load_dotenv(ENV_PATH)
    sarvam_key = os.getenv("SARVAM_API_KEY")
    gnani_key = os.getenv("GNANI_API_KEY")
    print(
        f"Loaded env from {ENV_PATH} | "
        f"SARVAM_API_KEY found: {bool(sarvam_key)} | "
        f"GNANI_API_KEY found: {bool(gnani_key)}"
    )

    clips = _get_wav_clips()
    results: list[tuple[str, str, str]] = []

    checks = [
        ("1. Clip durations (.wav)", lambda: check_clip_durations(clips)),
        ("2. Sarvam STT (od-IN)", lambda: check_sarvam_stt(sarvam_key, clips)),
        ("3. Gnani STT side check (hi-IN)", lambda: check_gnani_hi_in_side(gnani_key, clips)),
    ]

    for name, fn in checks:
        try:
            status, detail = fn()
        except Exception as exc:
            detail = f"{type(exc).__name__}: {exc}"
            print(f"ERROR in {name}: {detail}")
            status = "FAIL"
        results.append((name, status, detail))

    print("\n" + "=" * 88)
    print(f"{'CHECK':<35} | {'STATUS':<6} | DETAILS / RAW ERROR")
    print("-" * 88)
    for name, status, detail in results:
        print(f"{name:<35} | {status:<6} | {detail}")
    print("=" * 88)


if __name__ == "__main__":
    main()
