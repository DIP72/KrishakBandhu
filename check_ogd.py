"""Test the REAL data.gov.in mandi API with your own key, on your own computer.
    python check_ogd.py [Commodity] [State]        e.g.  python check_ogd.py Onion Odisha
The key is read from .env or the environment. It is never printed."""
import os, sys
from datetime import datetime
try:
    from dotenv import load_dotenv; load_dotenv()
except ImportError:
    pass
if not os.getenv("DATA_GOV_API_KEY", "").strip():
    sys.exit("DATA_GOV_API_KEY is not set. Put it in your .env file.")
import requests
from app import mandi_prices
commodity = sys.argv[1] if len(sys.argv) > 1 else "Tomato"
state = sys.argv[2] if len(sys.argv) > 2 else "Odisha"
try:
    out = mandi_prices(commodity, state)
except requests.HTTPError as e:      # do not print e itself: its text contains the URL and the key
    code = e.response.status_code
    sys.exit(f"HTTP {code}: " + {401: "key rejected", 403: "key rejected or not allowed", 404: "resource not found (the dataset may have moved)", 429: "rate limited, wait and retry"}.get(code, "request failed"))
except requests.RequestException as e:
    sys.exit("Network problem: " + type(e).__name__)
recs = out["records"]
print(f"{len(recs)} record(s) for {commodity} in {state}; {out['saved_to_history']} saved to history" + (" (partial)" if out["partial"] else ""))
if not recs:
    sys.exit("No data returned. Try Tomato, Onion or Potato, and check the state spelling.")
need = {"market", "district", "arrival_date", "min_price", "max_price", "modal_price"}
print("fields present:", "all expected" if all(all(r.get(k) not in (None, "") for k in need) for r in recs) else "SOME EMPTY - check the output below")
def when(r):
    try: return datetime.strptime(r["arrival_date"], "%d/%m/%Y")
    except Exception: return None
ds = [d for d in map(when, recs) if d]
if ds:
    age = (datetime.now() - max(ds)).days
    print("newest arrival date:", max(ds).date(), f"({age} day(s) old)" + ("  <- STALE, say so in the demo" if age > 7 else ""))
for r in recs[:3]: print(" ", r["market"], "|", r["arrival_date"], "| min", r["min_price"], "max", r["max_price"], "modal", r["modal_price"], "(Rs/quintal)")
