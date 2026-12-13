"""Integration tests: real HTTP against local stand-in data.gov.in and OpenWeather servers.
    python integration_test.py"""
import os, sys, json, time, tempfile, threading, subprocess
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
os.chdir(tempfile.mkdtemp())
import app as m
from fastapi.testclient import TestClient

os.environ.update(DATA_GOV_API_KEY="SECRET-MANDI", OPENWEATHER_API_KEY="SECRET-OWM", MANDI_DB="t.db")
for k in ("SUPABASE_URL", "ANTHROPIC_API_KEY"): os.environ.pop(k, None)
fails, seen, mode = [], [], {"fail_after": None, "weather_status": 200}
def check(name, ok):
    print(("PASS  " if ok else "FAIL  ") + name)
    if not ok: fails.append(name)

ROWS = [{"state": "Odisha", "district": "Cuttack", "market": f"M{i}", "commodity": "Tomato", "variety": "Local",
         "grade": "FAQ", "arrival_date": m.today_ist().strftime("%d/%m/%Y"), "min_price": "900",
         "max_price": "1100", "modal_price": str(1000 + i)} for i in range(25)]

class Fake(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def send(self, code, body):
        self.send_response(code); self.end_headers(); self.wfile.write(json.dumps(body).encode())
    def do_GET(self):
        u = urlparse(self.path); q = {k: v[0] for k, v in parse_qs(u.query).items()}; seen.append((u.path, q))
        if u.path == "/mandi":
            off = int(q["offset"])
            if mode["fail_after"] is not None and off >= mode["fail_after"]: return self.send(429, {})
            return self.send(200, {"total": len(ROWS), "records": ROWS[off:off + min(int(q["limit"]), 10)]})  # sample-key cap
        if mode["weather_status"] != 200: return self.send(mode["weather_status"], {})
        if u.path == "/geo/1.0/direct": return self.send(200, [{"name": "Cuttack", "state": "Odisha", "lat": 20.4, "lon": 85.8}])
        if u.path == "/data/2.5/weather": return self.send(200, {"dt": int(time.time()), "main": {"temp": 27, "humidity": 70}, "wind": {"speed": 2}, "weather": [{"description": "haze"}]})
        item = {"dt": int(time.time()), "main": {"temp_min": 20, "temp_max": 30}, "pop": 0.6, "rain": {"3h": 2.5},
                "wind": {"speed": 5}, "weather": [{"description": "light rain"}]}
        self.send(200, {"list": [item, dict(item, dt=item["dt"] + 86400)]})

srv = ThreadingHTTPServer(("127.0.0.1", 0), Fake); threading.Thread(target=srv.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{srv.server_port}"; m.MANDI, m.OWM = base + "/mandi", base
c = TestClient(m.app)

out = m.mandi_prices("Tomato", district="Cuttack", market="M1", variety="Local", grade="FAQ")
q = seen[0][1]
check("parameter names match the API screenshot", {"api-key", "format", "offset", "limit", "filters[state.keyword]",
      "filters[district]", "filters[market]", "filters[commodity]", "filters[variety]", "filters[grade]"} == set(q))
check("old filters[state] is gone", "filters[state]" not in q)
check("pagination past the 10-record cap", len(out["records"]) == 25 and [int(x[1]["offset"]) for x in seen] == [0, 10, 20])
check("history stored", out["saved_to_history"] == 25)
m.mandi_prices("Tomato")
s = c.get("/mandi/history", params={"commodity": "tomato"}).json()["series"]
check("repeat fetch does not duplicate; median per day", len(s) == 1 and s[0]["records"] == 25 and s[0]["modal_price"] == 1012)
mode["fail_after"] = 10; out = m.mandi_prices("Tomato"); mode["fail_after"] = None
check("later page failing returns partial data", out["partial"] and len(out["records"]) == 10)
check("forecast refuses too little data", m.price_forecast("Tomato")["status"] == "insufficient_data")

def history(name, price, n=60, end=0):
    m.save_history({"commodity": name, "state": "Odisha", "market": "A", "modal_price": price(i),
                    "arrival_date": (m.today_ist() - timedelta(days=end + n - 1 - i)).isoformat()} for i in range(n))
history("Wave", lambda i: 1000 + 200 * (i % 2))
f = c.get("/mandi/forecast", params={"commodity": "Wave", "days": 3}).json()
check("ML model used when it beats the baseline", f["method"] == "ridge_regression" and f["backtest_mae"] < f["baseline_mae"] and len(f["forecast"]) == 3)
history("Flat", lambda i: 500)
check("baseline used when ML is no better", m.price_forecast("Flat")["method"] == "last_price")
history("Old", lambda i: 500, end=30)
check("stale history is not forecast", m.price_forecast("Old")["status"] == "stale_data")
real = m.has_sklearn; m.has_sklearn = lambda: False
check("works without scikit-learn", m.price_forecast("Wave")["method"] == "last_price"); m.has_sklearn = real

open("p.csv", "w").write("State,District,Market,Commodity,Arrival_Date,Modal_x0020_Price\nOdisha,Puri,B,Okra,01/11/2026,\"1,500\"\nOdisha,Puri,B,Okra,bad,x\n")
check("CSV import skips bad rows", m.import_csv("p.csv") == 1 and m.price_series("Okra")[0]["modal_price"] == 1500)

w = c.get("/weather", params={"place": "Cuttack"}).json()
check("weather summarised per day", w["place"] == "Cuttack" and len(w["days"]) == 2 and w["days"][0]["rain_mm"] == 2.5 and w["days"][0]["max_wind_kmh"] == 18)
check("current weather included", w["current"]["temp_c"] == 27 and w["current"]["humidity_percent"] == 70)
for q, ref in [("PM-KISAN documents?", "pmkisan"), ("ଫସଲ ବୀମା", "pmfby"), ("ड्रिप पर सब्सिडी", "pdmc"), ("soil test", "soilhealth"), ("KALIA money", "cmkisan")]:
    check(f"scheme found: {ref}", ref in [h["ref"] for h in m.builtin_schemes(q)])
check("unrelated question gets no scheme", m.builtin_schemes("tomato leaves have spots") == [])
check("/schemes lists all, unverified", len(c.get("/schemes").json()["schemes"]) == 6)
h = c.get("/health")
check("health diagnostics without secrets", h.json()["services"]["weather"]["ready"] and h.json()["price_history"]["records"] > 0 and "SECRET" not in h.text)
m._weather_cache.clear(); mode["weather_status"] = 401
r = c.get("/weather", params={"place": "Cuttack"})
check("weather error hides the key", r.status_code == 502 and "SECRET" not in r.text); mode["weather_status"] = 200

class B:
    def __init__(s, **kw): s.__dict__.update(kw)
calls = []
script = [B(stop_reason="tool_use", content=[B(type="tool_use", id=str(i), name=n, input=a) for i, (n, a) in enumerate(
    [("get_weather", {"place": "Cuttack"}), ("get_mandi_prices", {"commodity": "Tomato"}), ("get_price_forecast", {"commodity": "Wave"})])]),
    B(stop_reason="end_turn", content=[B(type="text", text="done")])]
llm = B(create=lambda **kw: calls.append(kw) or script.pop(0)); llm.messages = llm; m.get_llm = lambda: llm
r = c.post("/chat", data={"message": "weather and price"})
results = [json.loads(x["content"]) for x in calls[1]["messages"][-1]["content"]]
check("chat runs all three tools", r.json()["answer"] == "done" and not any("error" in x for x in results))

# start the app with every optional package blocked
code = """import sys
for n in ('anthropic','websockets','PIL','dotenv','sklearn','supabase','sentence_transformers'): sys.modules[n] = None
sys.path.insert(0, %r)
import app
from fastapi.testclient import TestClient
c = TestClient(app.app)
h = c.get('/health').json()['features']
assert not (h['chat'] or h['photo'] or h['live_voice'] or h['ml_forecast'])
assert c.post('/chat', data={'message': 'hi'}).status_code == 503
assert c.post('/chat', data={'message': 'p'}, files={'image': ('a.png', b'x', 'image/png')}).status_code == 503
""" % HERE
p = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
check("starts without optional packages", p.returncode == 0)
if p.returncode: print(p.stderr[-1500:])
srv.shutdown()
print("\nALL PASSED" if not fails else f"\n{len(fails)} FAILED: {fails}"); sys.exit(1 if fails else 0)
