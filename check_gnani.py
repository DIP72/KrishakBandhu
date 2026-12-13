"""LIVE end-to-end Gnani check through your running app. No microphone needed.
    1) start the app:  python app.py        2) in another terminal:  python check_gnani.py [http://localhost:8000]
Steps: Timbre speaks a Hindi red-flag sentence -> that audio is streamed into Prisma via /ws/prisma
-> the transcript goes to Evon via /field-report/turn. Needs GNANI_API_KEY in the app's .env."""
import sys, io, json, wave, asyncio, array
import requests, websockets
BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000").rstrip("/")
SENTENCE = "मेरा पूरा खेत पीला हो गया है"      # widespread yellowing = a red flag
def step(name, ok, detail=""): print(("PASS  " if ok else "FAIL  ") + name + (" - " + detail if detail else "")); return ok
def resample(x, src, dst):
    out = array.array("h")
    for i in range(int(len(x) * dst / src)):
        pos = i * src / dst; j = int(pos); f = pos - j
        out.append(int(x[j] + (x[min(j + 1, len(x) - 1)] - x[j]) * f))
    return out
async def stream(pcm):
    texts = []
    async with websockets.connect(BASE.replace("http", "ws", 1) + "/ws/prisma", additional_headers={"Origin": BASE}) as ws:
        async def send():
            for i in range(0, len(pcm) - 511, 512):
                await ws.send(pcm[i:i + 512].tobytes()); await asyncio.sleep(0.032)    # real-time pace
            await ws.send(json.dumps({"type": "commit"}))
        sender, end, loop = asyncio.create_task(send()), None, asyncio.get_event_loop()
        while True:
            if sender.done() and end is None: end = loop.time() + 6
            if end and loop.time() > end: break
            try: raw = await asyncio.wait_for(ws.recv(), 1)
            except asyncio.TimeoutError: continue
            except websockets.ConnectionClosed: break
            try: msg = json.loads(raw)
            except Exception: continue
            print("   prisma:", json.dumps(msg, ensure_ascii=False)[:200])
            if msg.get("type") == "transcript" and msg.get("is_final"): texts.append(msg.get("text", ""))
    return " ".join(texts).strip()
try:
    h = requests.get(BASE + "/health", timeout=10).json()
except requests.RequestException:
    sys.exit("Cannot reach the app at " + BASE + ". Start it first: python app.py")
if not step("app reachable and GNANI_API_KEY configured", h.get("gnani_configured") is True): sys.exit("Start the app and set GNANI_API_KEY in .env")
r = requests.post(BASE + "/voice/tts", json={"text": SENTENCE, "language": "hi-IN"}, timeout=90)
if not step("Timbre TTS returned a WAV", r.ok and r.content[:4] == b"RIFF", f"HTTP {r.status_code}, {len(r.content)} bytes"): sys.exit(1)
open("tts_test.wav", "wb").write(r.content); print("   saved tts_test.wav - play it: is it clear and understandable?")
w = wave.open(io.BytesIO(r.content)); ch, width, rate = w.getnchannels(), w.getsampwidth(), w.getframerate()
if not step("WAV is 16-bit PCM", width == 2, f"{ch} ch, {rate} Hz"): sys.exit(1)
samples = array.array("h", w.readframes(w.getnframes()))[::ch]
text = asyncio.run(stream(resample(samples, rate, 16000)))
step("Prisma returned a final transcript", bool(text), repr(text))
r = requests.post(BASE + "/field-report/turn", json={"transcript": text or SENTENCE, "report": {}}, timeout=90)
if step("Evon turn processed", r.ok, f"HTTP {r.status_code}"):
    d = r.json(); print("   report:", json.dumps(d["report"], ensure_ascii=False)); print("   reply :", d["reply"])
    step("red flag raised for widespread yellowing", d["escalation"] is True, "; ".join(d["escalation_reasons"]))
print("\nThe microphone and browser audio path still need a real phone test (see README).")
