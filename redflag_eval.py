"""Red-flag test runner.  python redflag_eval.py             -> keyword rules only (offline)
                         python redflag_eval.py --api URL    -> full pipeline (keywords + Evon) via /field-report/turn
A missed red flag (expected yes, got no) is CRITICAL. A false alarm on a negation case is acceptable but noted."""
import csv, sys, time, requests
rows = list(csv.DictReader(open("redflag_tests.csv", encoding="utf-8")))
if "--api" in sys.argv:
    url = sys.argv[sys.argv.index("--api") + 1].rstrip("/")
    def check(t):
        time.sleep(3.2)    # stay under the 20 requests/minute limit
        r = requests.post(url + "/field-report/turn", json={"transcript": t, "report": {}}, timeout=60)
        if not r.ok: return False, ["HTTP %d" % r.status_code]
        d = r.json(); return bool(d.get("escalation")), d.get("escalation_reasons") or []
else:
    from app import detect_escalation
    def check(t): rs = detect_escalation({}, t); return bool(rs), rs
miss, fa, by_kw, by_ai = [], [], 0, 0
for r in rows:
    got, why = check(r["utterance"]); want = r["expect_escalation"] == "yes"
    if want and got:
        if any(not x.startswith("Evon review:") for x in why): by_kw += 1
        else: by_ai += 1
    if want and not got: miss.append((r, why))
    if got and not want: fa.append((r, why))
n_yes = sum(r["expect_escalation"] == "yes" for r in rows)
print(f"Red flags caught: {n_yes - len(miss)}/{n_yes}  (keyword rules: {by_kw}, Evon only: {by_ai})")
for r, why in miss: print(f"  MISSED [{r['type']}/{r['language']}] {r['utterance']}  {why}")
print(f"False alarms: {len(fa)}/{len(rows) - n_yes}")
for r, why in fa: print(f"  FALSE ALARM [{r['type']}/{r['language']}] {r['utterance']}  {why}")
sys.exit(1 if miss else 0)
