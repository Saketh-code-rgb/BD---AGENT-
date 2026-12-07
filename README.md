# Human Archive BD Agent

**BD Intern Assessment · Repair and Servicing · Delhi NCR** · by Saketh

| | |
|---|---|
| ▶ **Demo video (1:55)** | [Watch on Google Drive](https://drive.google.com/file/d/1vuvqx_evVaMNMKPvChR8X2mARF1H99vE/view?usp=sharing): the agent running live, then sending the first email and LinkedIn DM (test mode) |
| 🌐 **Try it in the browser** | [bd-agent.netlify.app](https://bd-agent.netlify.app): the web app with this run's real output (read-only) |
| 📊 **Google Sheet (50 leads)** | [Open the sheet](https://docs.google.com/spreadsheets/d/1uw6OS5UXNWdbhKV6ALGOji94dCnTUvpy0WyEZ2KgOPM/edit?usp=sharing): 15 columns, ranked, verified |
| 📄 **Write-up (2 pages)** | [Read the PDF](https://drive.google.com/file/d/1Fvr_UWzHEA1V8S2Kt6BPuScaA_J0fRhZ/view?usp=sharing): how it works, how it was checked, outreach, numbers, what's left |
| 🛠 **Setup guide** | [docs/Human_Archive_BD_Agent_Setup_Guide.pdf](docs/Human_Archive_BD_Agent_Setup_Guide.pdf) |

**This run:** 1,768 places found → 79 checked → 65 verified → **top 50 ranked** · 11 named decision-makers (39 "ask for owner", never guessed) · 34 min · **$2.92** ($0.06 per lead) · 10 rows spot-checked by hand, all correct.

---

One command gives you a ranked list of **real** businesses, with contacts, drafts for a first email and a LinkedIn DM, and follow-ups. Pick any industry and any city:

```bash
python run.py --industry "Repair and Servicing" --city "Delhi NCR" --count 50
```

The output is a 15-column CSV (optionally a Google Sheet), a verification report with a pass/fail line for every check on every row, and a run log with time and cost.

> **Test mode is the default.** Every email goes to `TEST_EMAIL` and every DM to `TEST_LINKEDIN_URL`. The real business is never contacted unless all three of these hold:
> 1. `--live` is passed;
> 2. `LIVE_SENDING_ENABLED=true` is set in `.env`;
> 3. you type `SEND` at the prompt.

---

## 1. Setup (about 10 minutes)

```bash
python -m venv .venv
.venv\Scripts\activate            # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python -m playwright install chromium     # only needed for LinkedIn DMs
copy .env.example .env            # macOS/Linux: cp .env.example .env
```

Then fill in `.env`:

| Key | Needed? | Where to get it | Cost |
|---|---|---|---|
| `GEMINI_API_KEY` | **yes** | aistudio.google.com/apikey | free tier; paid ≈ $0.10 / $0.40 per M tokens |
| `SMTP_USER`, `SMTP_PASS` | to send email | Gmail: turn on 2-Step Verification, then create an App Password | free |
| `TEST_EMAIL`, `TEST_LINKEDIN_URL` | to send | your own inbox, plus a **connected friend's** LinkedIn profile (LinkedIn has no Message button on your own profile) | free |
| `HUNTER_API_KEY` | recommended | hunter.io | 25 free searches a month |
| `GOOGLE_MAPS_API_KEY` | optional, best data | Google Cloud → Places API (New) | ≈ $0.032 per Text Search call; monthly free credit |
| `SERPER_API_KEY` | optional | serper.dev | 2,500 free searches |
| `GOOGLE_SERVICE_ACCOUNT_FILE`, `GOOGLE_SHEET_ID` | optional | Put your own service-account JSON at `keys/google-service-account.json` (git-ignored, relative to the project so it works on any machine) and share the Sheet with its email as Editor | free |

Check everything (this sends nothing):

```bash
python run.py check
```

## 2. Commands

| Command | What it does |
|---|---|
| `python run.py --industry "Repair and Servicing" --city "Delhi NCR" --count 50` | Runs the full pipeline (no sending) |
| `python run.py --city "Hyderabad" --count 5` | Quick 5-lead demo |
| `python run.py --city "Pune, Mumbai" --industry "Scientific Labs"` | Any city or cities, any industry in the YAML |
| `python run.py ... --sheets` | Also uploads to Google Sheets |
| `python run.py send --city "Delhi NCR" --limit 3` | Emails the top 3 drafts **to TEST_EMAIL** |
| `python run.py linkedin --city "Delhi NCR" --limit 1` | Opens Chrome, types the DM to **TEST_LINKEDIN_URL**; you click Send |
| `python run.py followups` | Sends follow-ups that are due (day 3, then day 7) in the same thread; stops on a reply or bounce, or after 2 follow-ups |
| `python run.py list-industries` | Lists industries and markets |
| `start_app.bat` (or `python server.py`) | Web UI at http://127.0.0.1:8000 — pick city + count, watch the live run, explore leads, send test email/DM |

The first `linkedin` run opens a browser window. Log in by hand once; the session is kept in `.li_session/` (git-ignored).

**Daily follow-ups (Windows):** `schtasks /create /tn "HA followups" /tr "<full path>\followups.bat" /sc daily /st 10:00`

## 2b. The web UI

`start_app.bat` opens a local dashboard (FastAPI + plain HTML/JS, bound to 127.0.0.1 only):

- **Search:** city (a market or one city) + how many leads → live progress bar, a feed of businesses being assessed, and the agent log.
- **Results:** KPI cards (places scanned, verified, ranked, decision-makers, run time, cost), funnel, priority/channel mix.
- **Lead table:** search, priority filter, sortable columns, pagination; click a row for the detail drawer.
- **Lead map:** every lead plotted from its verified coordinates (colour = priority, size = score, top 3 labelled); hover for details, click to open.
- **Ask the agent (Ctrl K):** plain-English questions over the loaded leads, e.g. *"high priority leather shops with a named owner"*, *"top 10"*, *"chains with 3+ sites in Gurugram"*, *"who still needs an owner name?"*, *"summarise this list"*. It filters the table and map and answers in one line. It runs in the browser on data already verified, so it costs nothing and cannot invent leads.
- **Drawer:** Overview (why, tasks, workers + method, score breakdown) · Verification (each check PASS/FAIL) · Contact (person, title, source link, confidence, backup) · Outreach (edit email/DM, *Send test email*, *Send test DM*).
- **Checked by me** toggle and automatic *Edited by hand* tracking feed the sheet's last two columns.
- Downloads: 15-column sheet, verification report, run report. **Follow-ups** button checks replies/bounces and sends due follow-ups.

The UI only sends in test mode. (The older Streamlit UI is still available: `start_streamlit.bat`.)

## 3. Adding a new industry or city

Edit `industries.yaml`. No code changes are needed.

```yaml
markets:
  pune: {label: Pune, cities: [Pune, Pimpri-Chinchwad]}

my_industry:
  label: Commercial Kitchens
  targets: cloud kitchens, catering units, restaurant chains
  tasks_hint: knife work, dough prep, plating
  osm_tags: [amenity=restaurant, craft=caterer]      # OpenStreetMap tags
  search_terms: [cloud kitchen, catering company]    # Google Places / web search
  scoring:                                           # optional overrides
    weights: {per_location: 3}
```

## 4. Pipeline

Each step is its own module in `ha_agent/`.

```
industries.yaml ─► discovery ─► verification ─► enrichment ─► contacts ─► ranking ─► outreach ─► sheets
                   (OSM, Places,  (website, Maps,  (LLM: type,    (Hunter,     (score +    (email,      (15-col CSV,
                    web search)    phone match)     workers,       website,     why, rank,  DM, 2        verification
                                                    tasks, fit)    LinkedIn)    priority)   follow-ups)  report, Sheet)
                                       ▼
                     sending (Gmail SMTP) · linkedin (Playwright) · followups (IMAP) — human-triggered
```

| Module | Job | Rule it enforces |
|---|---|---|
| `discovery.py` | OpenStreetMap Overpass (free), Google Places, web search | Every record keeps a `source_url`. Duplicates (same ID, same name within 150 m, same domain) are merged. Branches are kept and counted. |
| `verification.py` | 7 checks per row: source record, website loads, name on site, phone on site, Maps listing live, Maps phone match, contact channel | Unverifiable rows are **dropped** and the reason is recorded. Missing fields are flagged and never filled in. |
| `enrichment.py` | Reads the website (home/about/contact/team), then the LLM gives sub-type, sites, worker estimate **with method**, 2-3 tasks, a fit score on the rubric, and a "why" | The LLM sees only real evidence. People are kept only if their name appears verbatim on the site. |
| `contacts.py` | Hunter.io, then names on the company website, then LinkedIn via web search | Every person has a source URL. If no one is found, the field stays blank and is flagged for manual research. |
| `ranking.py` | Score = sum of named parts (rubric fit, sites, decision speed, website, email, phone, named contact); weights live in YAML | The breakdown is shown in the "Why this company" column. High = top 30%, Medium = next 40%, Low = the rest. |
| `outreach.py` | About 5-line email + subject, about 5-line DM, 2 follow-ups; explains the offer and asks for a 15-minute call | No links and no invented facts. |
| `sending.py` | Gmail SMTP, plain text, unsubscribe line | Test mode, daily cap, never emails the same lead twice, random delays. |
| `linkedin.py` | Your browser and your session; types the DM | A human clicks Send by default, 20 a day, 60-180 s gaps. |
| `followups.py` | IMAP reply and bounce detection, then a same-thread follow-up | Stops on a reply or bounce, or after 2 follow-ups. |
| `costs.py` | Time per stage, API calls, tokens, USD | Written to `run_log.json` and `data/runs_history.csv`. |

## 5. Outputs (`data/runs/<industry>__<city>/`)

- `sheet.csv`: the 15 required columns (Rank … Edited by hand). Open it in Excel or import it to Google Sheets.
- `verification_report.csv`: one row per checked business, with PASS/FAIL/N/A for each check, KEPT or DROPPED, and the reason.
- `tracker_full.csv`: every detail, plus email and LinkedIn status.
- `report.md`: the funnel, verification results, channels, time and cost, top 10, and errors.
- `run_log.json`: machine-readable stats and errors.
- `raw_discovery.csv` and `candidates.csv`: what was found, before and after de-duplication.
- `companies.json`: the final leads (used by `send`, `linkedin` and the UI).

**Checked by you / Edited by hand.** Tick "Checked" in the UI after opening the website or Maps link and calling or reviewing the lead. Edits to a draft in the UI set "Edited by hand = Yes - …" automatically.

## 6. Verification policy

- `standard` (default) keeps a row when either:
  - the website or a live Google Maps listing confirms it; or
  - it is a mapped OpenStreetMap place with a phone number. These rows are marked **"Listed on OpenStreetMap - confirm by call"** and get Low confidence.
- `strict` keeps only website- or Maps-confirmed businesses. Use it together with `GOOGLE_MAPS_API_KEY` for the best quality.

## 7. Cost (per 50 leads)

| Item | Free setup (OSM + Gemini free tier) | Best setup (adds Places + Serper + Hunter) |
|---|---|---|
| Gemini, about 150-200 calls | $0 (free tier), or about $0.05 paid | about $0.05 |
| Google Places, about 10 searches per city plus a verification lookup per lead | — | about $3-6 (covered by the monthly free credit) |
| Hunter | free 25 a month | $49 a month for 500 |
| Gmail / LinkedIn / OSM | free | free |
| **Time** | about 30-45 min (rate limits) | about 30-45 min |

The real numbers for each run are in `run_log.json`.

## 8. Deliverability and safety

- Send 20-30 emails a day from a warmed-up address, in plain text, with no links in the first email, and with an unsubscribe line in every email.
- For a custom domain, set up **SPF** (`v=spf1 include:_spf.google.com ~all`), **DKIM** (Google Admin → Apps → Gmail → Authenticate email) and **DMARC** (`v=DMARC1; p=none; rua=mailto:you@domain`). Warm up over 2-3 weeks.
- LinkedIn has no messaging API for individuals, and automated messaging breaks its User Agreement. This agent therefore drives your own visible browser, a human clicks Send, and it stays at ≤20 DMs a day with random gaps.
- **IndiaMART is not used:** it has no public API and its terms forbid scraping. Google Places, OSM and web search cover the same businesses.
- Keys live only in `.env` (git-ignored). The agent never prints secrets.

## 9. Troubleshooting

- **"Overpass retry / servers busy":** the public OSM servers are overloaded. The agent rotates through 3 servers and retries; the categories that were skipped are logged in `logs/errors.log`.
- **"DLL load failed … Application Control" (web search):** Windows Smart App Control blocks the `ddgs` library. Add `SERPER_API_KEY`, or run without web search; the agent says which.
- **Gemini 429:** raise `LLM_PAUSE`. **Gemini 404:** run `python run.py check` to see the available models.
- **`sheet.csv` open in Excel:** the agent saves `sheet_HHMMSS.csv` instead.
- **Gmail auth error:** use an App Password, not your normal password.
