<div align="center">

# 👁 HollowEye

**An AI security analyst for a patrolling drone** — it watches the video feed, remembers what it has seen, raises alerts with a recommended action, and answers questions about the night in plain English.

`Python · FastAPI · SQLite (Postgres-ready) · React + TypeScript · OpenCV · pytest`

**Live demo → https://hollow-eye.onrender.com** *(free tier: the first load after idle can take about a minute)*

</div>

---

## 1 · What it does

A drone sits in a dock and patrols one property. HollowEye turns its **telemetry + video frames** into something an owner can act on:

- **Logs** every detection in plain English: `Blue Ford F150 spotted at garage, 12:00.`
- **Remembers** across frames: the same truck is the same *track*, so it can say "entered 4 times today" or "has stood here for 7 minutes".
- **Alerts** with reasoning and a recommended action: `Person loitering at main gate, 00:04.` → *"Review the feed; send a guard."*
- **Indexes** every frame by time, object, colour and meaning ("show all truck events").
- **Answers follow-up questions** ("What objects were in the video?") with frame citations, and says *not found* instead of guessing.
- **Lets the owner write rules in English**, backtests them on past footage, then activates them with no redeploy.

### Where each part of the brief lives

| Brief | In the app |
|---|---|
| Simulated telemetry + frames | **Live Analysis** (text-sim patrols and an uploadable video clip) |
| Objects/events logged with context | **Logs** |
| Alerts from rules, with recommendations | **Alerts** (8 rules + anomaly layer) |
| Frame-by-frame index, queryable by time / object | **Indexed Frames** |
| One-sentence video summary | **Briefing** (top of the page) |
| Follow-up questions | **Ask the Agent** |
| Context across the whole video; scale | tracker + **Briefing → Under the hood** |

| Briefing | Logs |
|---|---|
| ![Briefing](docs/screenshots/01-overview.png) | ![Logs](docs/screenshots/04a-logs.png) |
| **Alerts (grouped, with reasoning)** | **Indexed frames** |
| ![Alerts](docs/screenshots/04-alerts.png) | ![Frames](docs/screenshots/05-search-truck-events.png) |
| **Live analysis** | **Ask the Agent** |
| ![Live](docs/screenshots/02-live-replay.png) | ![Chat](docs/screenshots/07-chat.png) |

More: [video-clip path](docs/screenshots/03-live-video-frames.png) · [rule: English → backtest → activate](docs/screenshots/06-rules-backtest.png) · full write-up: [`docs/report`](docs/report/HollowEye_Report.pdf) · video script: [`docs/video`](docs/video/VIDEO_SCRIPT.md)

---

## 2 · How it works

```
 video ─► sample 1 fps ─► pHash dedup ─► describe (VLM) ─┐
 telemetry (time · zone · alt) ──────────────────────────┤
                                                         ▼
        extractor ─► TRACKER (memory) ─► RULE ENGINE (indexed) ─► ANOMALY ─► ESCALATION ─► alerts
                                                         │
                          SQLite: frames · events · alerts · rules · baseline  ◄── typed queries ◄── chat agent
```

**Design decisions worth a look**

- **Indexed rule matching, not a loop over all rules.** Rules are bucketed by `hour → (object, zone)`; an event looks at ≤ 4 buckets. Cost depends on the rules that *could* apply, not on how many exist.
- **Tracker with cross-frame memory.** Strong signatures (colour + make/model) re-identify a vehicle across the day; weak ones (an anonymous person) only match nearby in time and space. Visits reset at local midnight; dwell time does not.
- **One code path.** Live replay, backtests and tests all run the same `Pipeline`, so *backtest == live* is a tested property.
- **Cooldowns + one escalation per rule per frame** keep a burst of 5 people from becoming 50 alerts.
- **Typed query tools, no free-form SQL**, for the chat agent.

**Stack:** Python 3.10+ · FastAPI · SQLite with the same indexes as the Postgres design (`sql/schema_postgres.sql` has the pgvector variant) · OpenCV + `imagehash` · React 18 + TypeScript + Vite + Recharts · pytest · Render.

```
HollowEye/
├── backend/
│   ├── app/
│   │   ├── ingest/      sampler · dedup (pHash) · telemetry · vlm (Gemini | mock) · text_sim · embed · clip_pipeline
│   │   ├── pipeline/    extractor · tracker · anomaly · escalation · formatter · runner
│   │   │   └── rules/   schema · index · engine · compiler (NL→rule) · validator · backtest
│   │   ├── agent/       tools (typed queries) · graph (question router)
│   │   ├── api/         routes (REST + SSE replay + clip upload)
│   │   ├── store.py  lifecycle.py  seed.py  summary.py  state.py  main.py
│   ├── rules/default_rules.yaml      8 shipped rules
│   ├── scenarios/                    4 text-simulated patrols
│   ├── sql/                          schema (SQLite) + schema_postgres
│   └── tests/                        53 tests, run offline
├── frontend/src/{pages,components,lib}   7 pages, navy / cream / grey theme
└── render.yaml · PROCESS_LOG.md · docs/keepalive.workflow.example.yml  (cron ping to keep a free Render service awake)
```

**Run it**
```bash
pip install -r requirements.txt
cd backend && uvicorn app.main:app --port 8000      # http://127.0.0.1:8000  (UI is pre-built in frontend/dist)
# UI dev:  cd frontend && npm i && npm run dev        # proxies /api to :8000
```
No API key needed. Set `GOOGLE_API_KEY`, `VLM_MODEL`, `LLM_MODEL` (see `backend/.env.example`) to switch on the Gemini describer, escalation and rule compiler.

---

## 3 · Impact (measured on the bundled demo data)

| Metric | Result |
|---|---|
| Data indexed | **60 frames → 72 events → 27 tracks → 15 alerts** (1 critical · 12 high · 2 medium), shown as **11** after grouping identical alerts |
| False alarms on a normal day | **0 alerts** in 22 frames of ordinary traffic |
| Rule-engine work | **1.83 rules checked per event vs 8** with brute force (**−77%**) |
| Vision cost | **52.8% fewer VLM calls** (17 of 36 sampled frames described) via perceptual-hash dedup |
| Query speed | **6–14 ms median, ≤ 31 ms p95** for time / object / colour / semantic queries |
| LLM-style escalation | **15%** of events on the stress mix (**0%** on the normal day); one judgement per rule per frame |
| Rule lifecycle | English → validated → backtested → versioned → hot-loaded in **one click** |
| Index proof | `EXPLAIN` on every documented query shows an index scan (Briefing page) |

> Honest scope: these are from a **demo dataset** (4 text-simulated patrols + 1 synthetic aerial clip), not real drone footage. The VLM saving comes from the synthetic clip, whose long static stretches favour dedup. The escalation figure misses my own < 10% target on the stress mix.

---

## 4 · Testing

**53 tests, all offline, ~7–16 s** (`cd backend && pytest`).

| Group | Covers |
|---|---|
| A · Logging | exact log string for the F150, empty frames, person logs |
| B · Memory | same track across frames, visit counting, colour mismatch → new track, **midnight reset**, dwell survives midnight, tracker serialise round-trip |
| C · Rules | `00:01` night alert text, no alert at noon, loitering at 5 min but not 4, repeat vehicle on 3rd visit, **cooldown**, restricted zone, absence/deadline rule, **≤ 3 of 8 rules checked**, hot-add / disable |
| D · Lifecycle | unknown zone/field/op rejected, duplicate flagged, **backtest writes no alerts**, **backtest == live**, versioning never overwrites |
| E · Emergencies | climbing → critical, burst of 5 people → 5 alerts not a flood, malformed lines skipped, bad VLM JSON skipped, out-of-order timestamps, pipeline survives a bad frame |
| F · Query + agent | truck events in time order, time-range filter, index use via `EXPLAIN`, semantic search, **6 required questions answered with frame references**, "not found" instead of guessing, replay stream == stored alerts, rule API end-to-end |
| G · Ingest | deterministic telemetry that crosses midnight, dedup + clip pipeline, VLM JSON shape, embedding ranking |

**Bugs the tests and screenshots caught** (full list in [`PROCESS_LOG.md`](PROCESS_LOG.md)): YAML turning `on:` into `True`; a midnight reset that wiped dwell time; "delivery" parsed as a person; track ids colliding across videos; summaries counting other videos' objects.

**Not tested:** the Gemini describer / LLM paths (no API key in this build, each has a tested non-LLM fallback), and the Render deployment (checked by hand: health, UI, chat, replay stream; no automated suite).

---

## 5 · Scope for improvement

1. **Real footage + a real VLM**: run the clip pipeline on a licensed security clip with Gemini and report accuracy against hand-labelled frames.
2. **Postgres + pgvector** in production (schema included, not wired) with real embeddings instead of the hashed bag-of-words search.
3. **Smarter re-identification**: appearance embeddings for people instead of "same place, close in time".
4. **Scale-out**: Redis for tracker state, `LISTEN/NOTIFY` for rule hot-reload across workers, Timescale partitions, one worker per property.
5. **A real LangGraph agent** over the same typed tools (today a deterministic intent router).
6. **Escalation budget** to get the LLM ratio under 10% on busy nights; human feedback to tune anomaly thresholds.
7. **Live RTSP ingest and multi-drone** support; warm-start and retro-check when a new rule activates.
