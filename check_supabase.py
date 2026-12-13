"""LIVE Supabase check with the keys in .env.     python check_supabase.py
Reads schemes/chunks, calls match_chunks, and does a write-read-delete test on field_reports."""
import sys, uuid
try:
    from dotenv import load_dotenv; load_dotenv()
except ImportError:
    pass
from app import get_db
ok_all = True
def step(name, fn):
    global ok_all
    try: detail = fn(); print("PASS  " + name + (" - " + str(detail) if detail else ""))
    except Exception as e: ok_all = False; print("FAIL  " + name + " - " + type(e).__name__ + ": " + str(e)[:200])
try:
    db = get_db()
except KeyError as e:
    sys.exit("Missing " + str(e) + " in .env (need SUPABASE_URL and SUPABASE_SERVICE_KEY).")
except ImportError:
    sys.exit("Run: pip install -r requirements.txt")
def schemes():
    rows = db.table("schemes").select("id,status").execute().data or []
    s = {}; [s.__setitem__(r["status"], s.get(r["status"], 0) + 1) for r in rows]
    if not rows: raise RuntimeError("no scheme rows yet - add them from official sources")
    return f"{len(rows)} schemes {s}"
def chunks():
    rows = db.table("chunks").select("id,kind").execute().data or []
    if not rows: raise RuntimeError("no chunks - run: python app.py --ingest")
    return f"{len(rows)} chunks"
def rpc():
    db.rpc("match_chunks", {"q": [0.01] * 384, "k": 1}).execute()
def roundtrip():
    code = "KB-SELFTEST-" + uuid.uuid4().hex[:6].upper()
    db.table("field_reports").insert({"report_code": code, "farmer_label": "SYNTHETIC FARMER", "crop": "test", "escalation": False, "escalation_reasons": [], "transcript": "self-test"}).execute()
    back = db.table("field_reports").select("report_code").eq("report_code", code).execute().data
    db.table("field_reports").delete().eq("report_code", code).execute()
    gone = db.table("field_reports").select("report_code").eq("report_code", code).execute().data
    if not back or gone: raise RuntimeError("insert/read/delete did not behave as expected")
    return "wrote, read and deleted " + code
step("schemes table readable", schemes); step("chunks table has indexed rows", chunks)
step("match_chunks function works", rpc); step("field_reports write/read/delete", roundtrip)
sys.exit(0 if ok_all else 1)
