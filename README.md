# KishanBandhu (HackOdisha 6.0, Gnani PS1: voice crop-health report)

One-file app: website + AI backend + database SQL + tests. Not a real government submission: reports are synthetic demo records.

## Setup
    python -m venv .venv
    # Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
    pip install -r requirements.txt
    cp .env.example .env        # add your keys; never commit .env
    python smoke_test.py        # offline checks, should print ALL PASSED
    python app.py --schema      # paste the output into the Supabase SQL editor
    python app.py --ingest      # after adding scheme rows from official sources
    python app.py               # open http://localhost:8000
    python check_ogd.py Tomato  # live: real market-price API with your key
    python check_supabase.py    # live: Supabase tables, search function, save/read/delete test
    python check_gnani.py       # live (app running): Timbre -> Prisma -> Evon, no microphone needed
    python redflag_eval.py --api http://localhost:8000   # live: full red-flag test incl. Evon

## Mandi history, forecast and weather
    python check_ogd.py Tomato             # live mandi test
    python check_weather.py Cuttack        # live weather test
    python app.py --collect Tomato Onion Potato   # run once a day (cron / Task Scheduler)
    python app.py --import-csv prices.csv  # load older prices so forecasting can start sooner
    python integration_test.py             # offline, uses local stand-in API servers

- Endpoints: `/mandi/history?commodity=Tomato`, `/mandi/forecast?commodity=Tomato`, `/weather?place=Cuttack`. Chat uses the same data.
- A forecast needs at least 30 price dates, the newest no more than 7 days old. Ridge regression is used only if it beats "price stays the same" in a backtest.
- History is a local file, `mandi_history.db`. Hosts with temporary disks lose it on redeploy.
- The data.gov.in sample key returns 10 records per request. Generate your own key in "My Account" on data.gov.in.
- Only `requirements-core.txt` is needed to start; missing optional packages turn off just their feature (see `/health`).

## Government schemes
- Built in: PM-KISAN, CM-KISAN, PMFBY, Kisan Credit Card, Per Drop More Crop, Soil Health Card (`/schemes`). Chat uses them when Supabase has no match.
- All are marked `needs_verification`. PM-KISAN and CM-KISAN figures were checked only on non-government pages.
- To use Supabase: `python app.py --seed-schemes`, then `python app.py --ingest`.

## Limits (be honest in the demo)
- Gnani Prisma/Timbre list ten languages and not Odia. Use Hindi, Bengali or English for live voice. Odia works as text chat.
- `smoke_test.py` uses fake Gnani and Supabase servers, so it proves our code paths only. The four `check_*` / `redflag_eval --api` commands are the live tests. A real phone test (microphone, speaker, mobile network, background noise) is still required.
- Keyword red-flag rules are conservative triggers for human assessment, not diagnoses. No pesticide names or doses are given in the report flow.
- Scheme facts come only from rows you add from official sources; unverified rows are marked so in answers.
- No authentication. Demo only; use synthetic farmer details.

## Escalation references
- https://www.epestodisha.nic.in/faq
- https://www.epestodisha.nic.in/home
- https://agri.odisha.gov.in/sites/default/files/2025-03/Activity%20Report%202024-25%20%28English%29.pdf
