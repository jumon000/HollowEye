<div align="center">

# 👁 HollowEye: Drone Security Analyst Agent

A drone docked on the roof of **one gated apartment complex** patrols it every day. HollowEye turns its telemetry and video into
**logs, alerts with a recommended action, a searchable frame index and answers to follow-up questions**.

`YOLO11 (OpenCV DNN) · Gemini LLM + VLM · Postgres + pgvector · FastAPI · React · pytest`

**Live demo → https://hollow-eye.onrender.com** · [report](docs/report/HollowEye_Report.pdf) · [video script](docs/video/VIDEO_SCRIPT.md) · [all measurements](docs/metrics/METRICS.md) · [design details](docs/DETAILS.md)

</div>

| Light | Dark |
|---|---|
| ![Dashboard](docs/screenshots/00-dashboard.png) | ![Dashboard dark](docs/screenshots/00-dashboard-dark.png) |

**Dashboard** (upload a clip, add a rule, ask the agent) · **Search** (filter and semantic search) · **Replay**. Briefing, Alerts, Logs and All rules sit beside them.

![Briefing](docs/screenshots/01-briefing.png)

## 1 · What it does (the 6 capabilities)

| # | Capability | How | Evidence |
|---|---|---|---|
| 1 | **Frame → description + structured objects** (type, colour, make, action, zone) | YOLO11 on the full frame + 640 px tiles (small objects from altitude) → colour vote → ego-motion box tracker (parked / moving); with a key, Gemini VLM labels each numbered box (set-of-marks: make, model, action, veto false positives). Zone and time come from telemetry. | boxes on every frame (below) |
| 2 | **Memory across frames** | Two trackers: a box tracker frame-to-frame (camera motion compensated), and an identity tracker across the day (re-ID by colour + make + model, visits, dwell time; visits reset at midnight, dwell does not) | "Grey Honda Civic: 4 visits"; gate clip: 1 person = 1 track for 22 frames |
| 3 | **Rules, indexed** | 17 residential rules bucketed by hour → (object, zone); an event only checks the buckets it can match | 3.9 of 15 rules checked per event |
| 4 | **Unusual events → LLM** | Baseline of what is normal per zone × hour; only events **no rule covers** and that are rare go to the LLM for reasoning + a recommendation (rule alerts are explained by their rule, no LLM call) | 0.1% of events sent to the LLM |
| 5 | **Everything logged in Postgres** | frames, events, tracks, alerts, rules (versioned), baseline; B-tree indexes on time / type / zone / track, GIN + expression index on attributes, **pgvector HNSW** on frame embeddings (Gemini `gemini-embedding-001`) for search by meaning. SQLite fallback for local runs; both give identical results (tested) | `EXPLAIN` shows index scans; [`test_j_postgres.py`](backend/tests/test_j_postgres.py) |
| 6 | **Answers, summary, dashboard** | Chat agent: Gemini tool-calling over typed query tools (deterministic router as fallback and as a tool); one-sentence LLM summary per video; 7-page dashboard | 10/10 Q&A |

![Real clips with detections](docs/samples/real_clips.jpg)
*The 4 real clips through YOLO11m: person pacing by the gate · intruder at the fence at night · rainy street outside the gate · person at a parked car at night (IR).*

## 2 · The 4 inputs ([`inputs/`](inputs))

| Input | What's there |
|---|---|
| **Clips** [`inputs/clips/`](inputs/clips) | 4 real clips + `clips.yaml` (zone plan, clock, time step, expected rules): **gate loitering** (own footage), **fence climb at night**, **rainy street outside the gate**, **person at a parked car at night**. Processed offline with `scripts/process_footage.py --all` into `backend/showcase/`, replayed at boot. |
| **Text frames** [`inputs/text_frames/`](inputs/text_frames) | 20 human-written patrols, `time \| zone \| what the drone sees`, each with its **expected alerts**: normal weekday, loiterer, repeat car, wall breach, **attempted child abduction**, **fight**, **elderly fall**, **car break-in**, **woman followed home**, tailgater, SUV at the gate, parcel left in the lobby, monkeys at the drone dock, unknown drone, cab blocking the gate, casing motorcycle, society party, and 2 quiet patrols that must raise nothing. |
| **Rules** [`inputs/rules/`](inputs/rules) | 17 residential rules (YAML): person at gate at night, loitering, restricted area, repeat vehicle, vehicle idling, wall climbing, **possible abduction**, **fight**, **person down**, **car tampering**, parcel unattended, animal at the drone dock, gate blocked, child outside late, unknown drone. Guards and maintenance staff are exempt where it matters. |
| **Telemetry** [`inputs/telemetry/`](inputs/telemetry) | `telemetry_sim.py`: time, zone, GPS, altitude, heading, speed, battery from a patrol plan or a scenario; `generated/` has the telemetry of every patrol. |

**Property zones:** main gate · driveway · visitor parking · lobby · basement · garden · rooftop terrace (drone dock) · utility · north/south boundary walls (last four restricted).

## 3 · The 5 user interfaces

| Interface | Where | |
|---|---|---|
| **Upload video clips** (streaming or sequential, live progress) and **text frames** | Live Analysis | ![](docs/screenshots/02-live-replay-boxes.png) |
| **Replay** any patrol through a fresh tracker + rule engine (same code as live) | Live Analysis | ![](docs/screenshots/03-live-text-frames.png) |
| **Search & filter** the frame index by time, object, colour, zone, video, or meaning | Indexed Frames | ![](docs/screenshots/04-indexed-frames-boxes.png) |
| **Chat** with the agent (cites frames, says "not found" instead of guessing) | Ask the Agent | ![](docs/screenshots/07-chat.png) |
| **Upload rules** (YAML) or write one in English → validate → backtest → activate | Rules | ![](docs/screenshots/08-rules-upload.png) |

Plus Briefing (summary, alerts, KPIs), Alerts (grouped, with reasoning) and Logs (`Blue Ford F150 spotted at basement, 12:00.`).

## 4 · Results ([full tables](docs/metrics/METRICS.md), `python scripts/measure.py all`)

| # | Measure | Result |
|---|---|---|
| 7.1 | Detection quality: precision / recall per type vs ~40 hand-labelled real frames | _filled after labelling: see [METRICS.md](docs/metrics/METRICS.md)_ |
| 7.2 | Alert correctness: 20 text patrols, 38 expected alerts | **recall 100%**, 2 extra alerts (precision 95%); 4/4 real clips raise exactly the expected rules |
| 7.3 | Memory: visit counts, dwell, one track ID per object | 9/9 tracking tests; real clips: 1 object = 1 track ID |
| 7.4 | Agent Q&A: 10 fixed questions | **10/10** (offline router; LLM agent re-measured on the deployed app) |
| 7.5 | Speed (800 ms simulated VLM, 16 frames) | first alert **1.8 s → 0.9 s**, total **13.6 s → 2.5 s** (sequential → streaming); real gate clip, YOLO on 2 CPUs: p95 1.8 s/frame sequential |
| 7.6 | Efficiency | dedup saves **25%** of vision calls on the real clips (55.6% on the synthetic one); **3.9 of 15** rules checked per event (−74%); **0.1%** of events sent to the LLM |
| 7.7 | Determinism | replay = live = backtest on **25/25** videos; streaming = sequential |

> Numbers above are offline (YOLO-only, no LLM key). The deployed run with Gemini (VLM labelling, LLM agent, LLM summaries) is
> measured with the same script against the live URL; see [METRICS.md](docs/metrics/METRICS.md) for the latest tables.

## 5 · How it works

```
clip ─► sample 1 fps ─► dedup (pHash + local change) ─► YOLO11 + tiles ─► [Gemini VLM set-of-marks] ─┐   telemetry (zone, time, GPS, alt)
                                                       (parallel workers)                           ▼          │
text frame ─► rule-based parser ─────────────────────────────────────────────► ego-motion box tracker ◄────┘
                                                                                     │ (ordered consumer)
        identity tracker (visits, dwell) ─► indexed rule engine ─► anomaly baseline ─► LLM only for anomalies ─► alerts
                                                     │
      Postgres: frames · events · tracks · alerts · rules · baseline · pgvector ◄── typed query tools ◄── chat agent / dashboard
```

Rule alerts never wait on a model; the vision model runs in parallel workers while tracking + rules stay single-threaded and in
frame order (a reorder buffer), so streaming, replay and backtest give the same alerts.

## 6 · Run it

```bash
pip install -r requirements.txt
cd backend && uvicorn app.main:app --port 8000            # http://127.0.0.1:8000 (UI pre-built in frontend/dist), SQLite in memory
DATABASE_URL=postgresql://... uvicorn app.main:app        # Postgres + pgvector
pytest                                                      # 145 tests offline (+4 Postgres parity tests with TEST_DATABASE_URL)
```
**Keys (one secret):** `GOOGLE_API_KEY`, plus model names `LLM_MODEL=gemini-3.5-flash-lite`, `VLM_MODEL=gemini-3.5-flash-lite`,
`EMBED_MODEL=gemini-embedding-001`. Without a key everything still runs: YOLO detection, router agent, template summary,
offline embeddings. **Deploy:** `render.yaml` creates the web service and a Postgres database (free tier: 30 days).

## 7 · Honest scope

- 3 of the 4 clips are public CCTV clips (credited in `clips.yaml`), not drone footage; telemetry for all clips is simulated, and
  short clips use a time step (e.g. 27 s of pacing = ~9 min of loitering) that is declared per clip.
- COCO-trained YOLO cannot see "climbing": on the fence clip it raises *restricted area*; *wall climbing* needs the VLM.
- Detection on the deployed free instance (0.1 CPU) is slow; showcase clips are pre-processed for that reason.
- More: [docs/DETAILS.md](docs/DETAILS.md) (design decisions, 55-case self-test battery) · [PROCESS_LOG.md](PROCESS_LOG.md) (what AI wrote, what I changed, bugs found).
