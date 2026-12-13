"""Smoke tests: no network and no real keys needed.   python smoke_test.py"""
import os, sys, io, json, csv, re, tempfile, subprocess
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
os.chdir(tempfile.mkdtemp())      # demo reports are written to the current folder
for k in ("GNANI_API_KEY", "SUPABASE_URL", "SUPABASE_SERVICE_KEY", "DATA_GOV_API_KEY", "ANTHROPIC_API_KEY"):
    os.environ.pop(k, None)
import app as m
REAL_EVON = m.gnani_chat_json   # keep the real function; some tests replace it
from fastapi.testclient import TestClient
from PIL import Image
c, fails = TestClient(m.app), []
def check(name, ok):
    print(("PASS  " if ok else "FAIL  ") + name)
    if not ok: fails.append(name)
def fresh(): m._rate_buckets.clear()

# --- app and routes ---
paths = {getattr(r, "path", "") for r in m.app.routes}
check("routes registered", {"/", "/health", "/chat", "/field-report/turn", "/voice/tts", "/ws/prisma"} <= paths)
check("home page served", c.get("/").status_code == 200 and "KishanBandhu" in c.get("/").text)
h = c.get("/health").json(); check("health ok", h.get("status") == "ok" and h.get("gnani_configured") is False)
check("schema has field_reports", "create table field_reports" in m.SCHEMA_SQL)
js = re.search(r"<script>(.*?)</script>", m.HTML, re.S).group(1)
open("page.js", "w", encoding="utf-8").write(js)
try:
    ok = subprocess.run(["node", "--check", "page.js"], capture_output=True).returncode == 0
    check("page JavaScript parses", ok)
except FileNotFoundError:
    print("SKIP  page JavaScript parse (node not installed)")

# --- /chat with a fake model ---
class B:
    def __init__(s, t): s.type, s.text = "text", t
class TU:
    type, name, id, input = "tool_use", "get_mandi_prices", "t1", {"commodity": "Tomato"}
class R:
    def __init__(s, stop, content): s.stop_reason, s.content = stop, content
class FakeLLM:
    def __init__(s, script): s.script, s.messages, s.calls = list(script), s, []
    def create(s, **kw): s.calls.append(kw); return s.script.pop(0)
m.retrieve = lambda q, k=5: []
price_calls = []
m.mandi_prices = lambda **kw: price_calls.append(kw) or {"unit": "Rs per quintal", "records": []}
fresh(); llm = FakeLLM([R("tool_use", [TU()]), R("end_turn", [B("Checked prices.")])]); m.get_llm = lambda: llm
r = c.post("/chat", data={"message": "tomato price today"})
check("chat + price tool round trip", r.status_code == 200 and r.json()["answer"] == "Checked prices." and len(price_calls) == 1 and len(llm.calls) == 2)
fresh(); llm = FakeLLM([R("tool_use", [TU()])] * 3 + [R("end_turn", [B("Final safe answer.")])]); m.get_llm = lambda: llm
r = c.post("/chat", data={"message": "prices please"})
check("tool loop exhausted still gives an answer", r.status_code == 200 and r.json()["answer"] == "Final safe answer.")
fresh(); check("empty request rejected", c.post("/chat", data={"message": ""}).status_code == 400)
check("bad history rejected", c.post("/chat", data={"message": "hi", "history": "nope"}).status_code == 400)
check("bad profile rejected", c.post("/chat", data={"message": "hi", "profile": "[1]"}).status_code == 400)
check("too-long question rejected", c.post("/chat", data={"message": "x" * (m.MAX_MESSAGE_CHARS + 1)}).status_code == 413)
buf = io.BytesIO(); Image.new("RGB", (40, 40), "green").save(buf, "PNG"); png = buf.getvalue()
fresh(); m.get_llm = lambda: FakeLLM([R("end_turn", [B("Looks like a leaf.")])])
check("valid image accepted", c.post("/chat", data={"message": "photo"}, files={"image": ("a.png", png, "image/png")}).status_code == 200)
fresh(); check("garbage image rejected", c.post("/chat", data={"message": "p"}, files={"image": ("a.png", b"garbage", "image/png")}).status_code == 400)
fresh(); check("wrong image type rejected", c.post("/chat", data={"message": "p"}, files={"image": ("a.gif", png, "image/gif")}).status_code == 415)
fresh(); old = m.MAX_IMAGE_BYTES; m.MAX_IMAGE_BYTES = 50
check("oversize image rejected", c.post("/chat", data={"message": "p"}, files={"image": ("a.png", png, "image/png")}).status_code == 413); m.MAX_IMAGE_BYTES = old

# --- voice report flow (Evon faked) ---
full = {k: "x" for k in m.REPORT_FIELDS}
fake = lambda act, rep=None: (lambda s, u: json.dumps({"report": rep or full, "action": act, "reply": "ok", "missing_fields": [], "escalation_detected": False, "escalation_reason": None}))
m.gnani_chat_json = fake("save"); fresh()
check("saves after read-back", c.post("/field-report/turn", json={"transcript": "हाँ", "report": full, "last_action": "confirm"}).json()["saved"] is True)
fresh(); check("no save without read-back", c.post("/field-report/turn", json={"transcript": "हाँ", "report": full}).json()["saved"] is False)
fresh(); m.gnani_chat_json = fake("save", dict(full, area_affected="5 acres"))
check("correction turn does not save", c.post("/field-report/turn", json={"transcript": "no, five acres", "report": full, "last_action": "confirm"}).json()["saved"] is False)
fresh(); m.gnani_chat_json = lambda s, u: (_ for _ in ()).throw(RuntimeError("down"))
check("Evon down + red flag still escalates", c.post("/field-report/turn", json={"transcript": "पूरे खेत में पत्तियां पीली हैं", "report": {}}).json().get("escalation") is True)
fresh(); check("Evon down, no red flag -> 502", c.post("/field-report/turn", json={"transcript": "hello", "report": {}}).status_code == 502)
fresh(); check("invalid JSON -> 400", c.post("/field-report/turn", content=b"nope", headers={"content-type": "application/json"}).status_code == 400)
check("JSON list -> 400", c.post("/field-report/turn", json=[1]).status_code == 400)

# --- red-flag test file ---
p = os.path.join(HERE, "redflag_tests.csv")
if os.path.exists(p):
    rows = list(csv.DictReader(open(p, encoding="utf-8")))
    missed = [r["utterance"] for r in rows if r["expect_escalation"] == "yes" and not m.detect_escalation({}, r["utterance"])]
    check(f"red flags caught ({sum(r['expect_escalation']=='yes' for r in rows)-len(missed)}/{sum(r['expect_escalation']=='yes' for r in rows)})", not missed)

# --- speech endpoints and limits ---
fresh(); check("TTS rejects Odia", c.post("/voice/tts", json={"text": "hi", "language": "or-IN"}).status_code == 422)
fresh(); codes = [c.post("/voice/tts", json={"text": "hi", "language": "or-IN"}).status_code for _ in range(m.RATE_LIMIT_COUNT + 1)]
check("TTS rate limit kicks in", codes[-1] == 429 and 429 not in codes[:-1])
try:
    with c.websocket_connect("/ws/prisma", headers={"origin": "https://evil.example"}) as ws: ws.receive_text()
    check("websocket rejects foreign origin", False)
except Exception: check("websocket rejects foreign origin", True)
with c.websocket_connect("/ws/prisma", headers={"origin": "http://testserver"}) as ws:
    check("websocket without key reports an error", ws.receive_json().get("type") == "error")

# --- proxy plumbing against a FAKE Gnani (checks our code paths only, not the real service) ---
import threading, asyncio
from websockets.asyncio.server import serve
st = {"bytes": 0, "headers": {}, "ready": threading.Event()}
async def _handler(ws):
    st["headers"] = {k.lower(): v for k, v in ws.request.headers.items()}
    async for msg in ws:
        if isinstance(msg, bytes): st["bytes"] += len(msg)
        else: await ws.send(json.dumps({"type": "transcript", "text": "पूरा खेत पीला", "is_final": True, "detected_language_code": "hi-IN"}))
def _run():
    async def main():
        async with serve(_handler, "127.0.0.1", 0) as srv:
            st["port"] = srv.sockets[0].getsockname()[1]; st["ready"].set(); await asyncio.Future()
    asyncio.run(main())
threading.Thread(target=_run, daemon=True).start(); st["ready"].wait(5)
real_connect = m.websockets.connect
m.websockets.connect = lambda url, **kw: real_connect(f"ws://127.0.0.1:{st['port']}/", **kw)
os.environ["GNANI_API_KEY"] = "test-key"
with c.websocket_connect("/ws/prisma", headers={"origin": "http://testserver"}) as ws:
    ws.send_bytes(b"\x01" * 1024); ws.send_text(json.dumps({"type": "commit"})); got = ws.receive_json()
m.websockets.connect = real_connect
h = st["headers"]
check("proxy relays audio bytes upstream", st["bytes"] == 1024)
check("proxy relays transcript to browser", got.get("text") == "पूरा खेत पीला" and got.get("is_final") is True)
check("proxy sends key, model, language and 16 kHz headers", h.get("x-api-key-id") == "test-key" and h.get("model") == m.GNANI_STT_MODEL and h.get("language_code") == "indic-auto" and h.get("x-sample-rate") == "16000")

class FR:   # fake requests.Response
    def __init__(s, js=None, content=b"", ok=True): s.js, s.content, s.ok, s.status_code = js, content, ok, 200 if ok else 500
    def json(s): return s.js
    def raise_for_status(s): pass
sent = []
def fake_post(url, **kw):
    sent.append((url, kw))
    if "chat/completions" in url:
        body = {"report": dict(full), "action": "confirm", "reply": "ok", "missing_fields": [], "escalation_detected": False, "escalation_reason": None}
        return FR({"choices": [{"message": {"content": "```json\n" + json.dumps(body) + "\n```"}}]})
    return FR(content=b"RIFF....WAVEfmt ")
real_post = m.requests.post; m.requests.post = fake_post
m.gnani_chat_json = REAL_EVON
fresh(); r = c.post("/field-report/turn", json={"transcript": "yes", "report": full})
evon = [k for k in sent if "chat/completions" in k[0]]
check("Evon request shape + fenced JSON reply parsed", r.status_code == 200 and evon and evon[0][1]["json"]["model"] == m.GNANI_LLM_MODEL and evon[0][1]["headers"].get("X-API-Key-ID") == "test-key" and r.json()["action"] == "confirm")
fresh(); r = c.post("/voice/tts", json={"text": "नमस्ते", "language": "hi-IN"})
tts = [k for k in sent if "tts" in k[0]]
check("TTS request shape + audio/wav response", r.status_code == 200 and r.headers["content-type"] == "audio/wav" and tts and tts[0][1]["json"]["model"] == m.GNANI_TTS_MODEL and tts[0][1]["json"]["language"] == "hi-IN")
m.requests.post = real_post

# --- Supabase save: the row we insert must match the field_reports table in the SQL ---
os.environ["SUPABASE_URL"], os.environ["SUPABASE_SERVICE_KEY"] = "https://x.supabase.co", "k"
rows = []
class _T:
    def __init__(s, n): s.n = n
    def insert(s, rec): rows.append((s.n, rec)); return s
    def execute(s): return s
class _DB:
    def table(s, n): return _T(n)
m.get_db = lambda: _DB()
m.gnani_chat_json = fake("save"); fresh()
r = c.post("/field-report/turn", json={"transcript": "yes", "report": full, "last_action": "confirm"}).json()
cols = set(re.findall(r"(?:^|,)\s*(\w+)\s+(?:bigserial|text|boolean|timestamptz)", re.search(r"create table field_reports \((.*?)\n\);", m.SCHEMA_SQL, re.S).group(1)))
check("Supabase insert matches field_reports columns", r["saved"] and rows and rows[0][0] == "field_reports" and set(rows[0][1]) <= cols and {"report_code", "farmer_label"} <= set(rows[0][1]))
check("saved record is marked synthetic", rows and rows[0][1]["farmer_label"] == "SYNTHETIC FARMER")
print("\nALL PASSED" if not fails else f"\n{len(fails)} FAILED: {fails}"); sys.exit(1 if fails else 0)
