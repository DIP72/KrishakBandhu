"""Test the REAL OpenWeather API with your key.   python check_weather.py [Place]
The key is read from .env or the environment. It is never printed."""
import os, sys, requests
from app import weather     # importing app also loads .env

if not os.getenv("OPENWEATHER_API_KEY", "").strip():
    sys.exit("OPENWEATHER_API_KEY is not set. Put it in your .env file.")
try:
    out = weather(sys.argv[1] if len(sys.argv) > 1 else "Cuttack")
except requests.HTTPError as e:      # do not print e: its text contains the key
    code = e.response.status_code
    sys.exit(f"HTTP {code}: " + {401: "key rejected (a new key can take a couple of hours to activate)", 429: "rate limited"}.get(code, "request failed"))
except requests.RequestException as e:
    sys.exit("Network problem: " + type(e).__name__)
if "error" in out:
    sys.exit(out["error"])
print(out["place"], out["state"])
for d in out["days"]:
    print(" ", d["date"], f"{d['min_temp_c']}-{d['max_temp_c']} C", f"rain {d['rain_mm']} mm ({d['rain_chance_percent']}%)")
