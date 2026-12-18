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

### Streaming ingest (video path)
`POST /api/ingest/clip` returns a job id at once; the clip is processed as a **pipeline**, not a loop:

```
decoder ─► bounded frames queue ─► N stateless VLM workers ─► intents queue ─► ONE ordered consumer ─► tracker + rules ─► alerts (SSE)
 (sample, pHash dedup)  (backpressure)   (cache by phash, retry, dead-letter)     (reorder buffer by seq)     └► side tasks: embed, DB update
```
The slow step (the vision model) runs in parallel; the stateful step (tracker + rule cooldowns) stays single-threaded and sees frames in strict time order via a reorder buffer, so **streaming gives the same alerts as replay** (tested). A frame the model fails on after 3 retries goes to a `dead_letters` table and the stream moves on; a seq that never arrives is skipped after `REORDER_TIMEOUT_S`. The queue is behind an interface (`app/queue.py`): `asyncio` is implemented, a Redis Streams backend is the documented scale path and is **not** implemented.

| Sample clip, 800 ms simulated VLM latency, 6 workers (3 runs each) | Sequential (baseline) | Streaming |
|---|---|---|
| Time to first alert | 2.5 s | **1.0 s** |
| Total time (17 frames described) | 15.2 s | **2.8 s** |

![Streaming vs sequential](docs/screenshots/08-streaming-ingest.png)

> Honest scope: the default describer is the mock, so latency is *simulated* (`SlowVLM`) to show the effect of a real 1–3 s model call; the Gemini path is implemented but unverified live. One process, in-memory queue: jobs do not survive a restart, and at most 2 run at once (HTTP 429 beyond that). API: `POST /api/ingest/clip` (`mode=stream|sequential`), `POST /api/ingest/sample`, `GET /api/ingest/{job}` (status, metrics, dead letters), `GET /api/ingest/{job}/stream` (SSE: `progress`, `frame`, `first_alert`, `done`/`failed`).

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
│   └── tests/                        118 tests, run offline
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

**118 automated tests, all offline, ~45 s** (`cd backend && pytest`): **53 spec-driven** (groups A–G, mirroring the brief) + **10 streaming-ingest tests** (reorder, dead-letter, backpressure, retry cache, parallel speed-up, streaming = replay, time-to-first-alert, job isolation) + a **55-case self-test battery** of inputs I chose to break it with (`tests/test_h_battery.py`).

| Group | Covers |
|---|---|
| A · Logging | exact log string for the F150, empty frames, person logs |
| B · Memory | same track across frames, visit counting, colour mismatch → new track, **midnight reset**, dwell survives midnight, state round-trip |
| C · Rules | `00:01` night alert text, no alert at noon, loitering at 5 min but not 4, repeat vehicle on 3rd visit, **cooldown**, restricted zone, absence/deadline rule, **≤ 3 of 8 rules checked**, hot-add / disable |
| D · Lifecycle | unknown zone/field/op rejected, duplicate flagged, **backtest writes no alerts**, **backtest == live**, versioning |
| E · Emergencies | climbing → critical, **burst of 5 people ≠ flood**, malformed lines skipped, bad VLM JSON skipped, out-of-order timestamps, pipeline survives a bad frame |
| F · Query + agent | truck events in time order, time-range filter, `EXPLAIN` index use, semantic search, the six brief questions with frame references, "not found" over guessing, replay == stored alerts |
| G · Ingest | telemetry crossing midnight, dedup + clip pipeline, VLM JSON shape, embedding ranking |
| **H · Self-test battery (55)** | see below |

### Self-testing: 55 inputs I invented to break it

| Area | Inputs (examples) |
|---|---|
| **19 question phrasings** | `SHOW ALL TRUCK EVENTS` · `show me every pickup` · `any people at the main gate?` · `how often did the grey Honda Civic come?` · `why was the 3:10 alert raised` · `Why was the 07:00 alert raised?` (→ "No alert") · `how many alerts were critical?` |
| **6 hostile inputs** | empty · blank · 6,000 characters · `'; DROP TABLE events; --` · emoji · `<script>` → never crashes, **data intact** |
| **1 nonsense query** | `show all unicorn events` → "not found", not a guess |
| **7 night-boundary times** | 21:59 ✗ · 22:00 ✓ · 23:59 ✓ · 00:00 ✓ · 04:59 ✓ · 05:00 ✗ · 12:00 ✗ |
| **8 dynamic inputs** | two vehicles in one frame · "three people" · `BLUE FORD F150 PARKED` + CRLF + padding · unknown zone · bad timestamp · empty scene · same frame ×4 (one alert) · truck leaves and returns 6 h later (2 visits) |
| **6 rule-compiler inputs** | plain English → rule · gibberish `blorp florp zzz` · `on the moon base` · empty text · activate an invalid spec · disable a rule that doesn't exist |
| **8 API abuse cases** | `limit=-5` · `limit=99999999` · `limit=abc` · `start=garbage` · unknown zone / colour / severity · unknown `/api/…` route · uploading a `.txt` as a video |

**What the battery found (7 real findings, all fixed, now regression tests):**
1. A description with **two vehicles** (`a blue Ford F150 and a red Toyota Camry`) produced one object: the parser only split on known nouns, not makes/models or colours.
2. A truck that **entered at 08:00, exited at 08:30 and returned at 14:00** counted 3 visits: *exiting* started a new visit instead of ending one.
3. The **gibberish rule** `blorp florp zzz` compiled into "alert on any object, anywhere", which would have alerted constantly. It is now refused with an explanation.
4. A rule for **an unknown place** (`moon base`) silently became a rule for the whole property. It is now rejected with the list of known zones.
5. `?start=garbage` returned **HTTP 500**; it now returns 400.
6. An unknown `/api/...` path returned the **web page with 200**; it is now 404. (Also found while running the suite: the server could report "ready" while it was still re-seeding.)
7. **Found by re-running my inputs against the live site:** `how many alerts were critical?` fell through to a vague "closest frames" answer, and my local test had passed only because the digit `1` appears in any frame id. The agent now counts alerts (by severity) and objects, and the test asserts the real answer. Note: the host's edge filter returns 403 for the SQL-injection string before it reaches the app; locally the app handles it.

**Bugs earlier tests and screenshots caught** (full list in [`PROCESS_LOG.md`](PROCESS_LOG.md)): YAML turning `on:` into `True`; a midnight reset that wiped dwell time; "delivery" parsed as a person; track ids colliding across videos; summaries counting other videos' objects; five identical alerts cluttering the dashboard.

**Not tested:** the Gemini describer / LLM paths (no API key in this build, each has a tested non-LLM fallback), and the Render deployment (checked by hand: health, UI, chat, replay stream; no automated suite). No load test.

---

## 5 · Scope for improvement

1. **Real footage + a real VLM**: run the clip pipeline on a licensed security clip with Gemini and report accuracy against hand-labelled frames.
2. **Postgres + pgvector** in production (schema included, not wired) with real embeddings instead of the hashed bag-of-words search.
3. **Smarter re-identification**: appearance embeddings for people instead of "same place, close in time".
4. **Scale-out**: Redis for tracker state, `LISTEN/NOTIFY` for rule hot-reload across workers, Timescale partitions, one worker per property.
5. **A real LangGraph agent** over the same typed tools (today a deterministic intent router).
6. **Escalation budget** to get the LLM ratio under 10% on busy nights; human feedback to tune anomaly thresholds.
7. **Live RTSP ingest and multi-drone** support; warm-start and retro-check when a new rule activates.
