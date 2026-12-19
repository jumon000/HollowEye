<div align="center">

# 👁 HollowEye: Drone Security Analyst Agent

A drone docked on the roof of **one gated apartment complex** patrols it every day. HollowEye turns its telemetry and video into
**logs, alerts with a recommended action, a searchable frame index and answers to follow-up questions**.

`YOLO11 (OpenCV DNN) · Gemini LLM + VLM · Postgres + pgvector · FastAPI · React · pytest`

**Live demo → https://hollow-eye.onrender.com** · [report](docs/report/HollowEye_Report.pdf) · [video script](docs/video/VIDEO_SCRIPT.md) · [all measurements](docs/metrics/METRICS.md) · [design details](docs/DETAILS.md)

</div>

![Detection page](docs/screenshots/01-detection.png)

**Detection** (ask Hollow, upload, add rules, AI summary, video processing, alerts) · **Replay** (plays on open, stop/start) · **Search** · **Logs**.

| Upload: two options on hover | Dark theme |
|---|---|
| ![Upload](docs/screenshots/02-upload.png) | ![Dark](docs/screenshots/07-dark.png) |

## 1 · What it does (the 6 capabilities)

| # | Capability | How | Evidence |
|---|---|---|---|
| 1 | **Frame → description + structured objects** (type, colour, make, action, zone) | YOLO11 on the full frame + 640 px tiles (small objects from altitude) → colour vote → ego-motion box tracker (parked / moving); with a key, Gemini VLM labels each numbered box (set-of-marks: make, model, action, veto false positives). Zone and time come from telemetry. | boxes on every frame (below) |
| 2 | **Memory across frames** | Two trackers: a box tracker frame-to-frame (camera motion compensated), and an identity tracker across the day (re-ID by colour + make + model, visits, dwell time; visits reset at midnight, dwell does not) | "Grey Honda Civic: 4 visits"; gate clip: 1 person = 1 track for 22 frames |
| 3 | **Rules, indexed** | 17 residential rules bucketed by hour → (object, zone); an event only checks the buckets it can match | 5.2 of 17 rules checked per event |
| 4 | **Unusual events → LLM** | Baseline of what is normal per zone × hour; only events **no rule covers** and that are rare go to the LLM for reasoning + a recommendation (rule alerts are explained by their rule, no LLM call) | 0.2% of events sent to the LLM |
| 5 | **Everything logged in Postgres** | frames, events, tracks, alerts, rules (versioned), baseline; B-tree indexes on time / type / zone / track, GIN + expression index on attributes, **pgvector HNSW** on frame embeddings (Gemini `gemini-embedding-001`) for search by meaning. SQLite fallback for local runs; both give identical results (tested) | `EXPLAIN` shows index scans; [`test_j_postgres.py`](backend/tests/test_j_postgres.py) |
| 6 | **Answers, summary, dashboard** | Chat agent: Gemini tool-calling over typed query tools (deterministic router as fallback and as a tool); one-sentence LLM summary per video; React web app | 9/10 live Q&A |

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
| **Upload** a video clip or text frames | Detection | ![](docs/screenshots/03-results.png) |
| **Ask Hollow** (cites frames, says "not found" instead of guessing) | Detection | |
| **Add rules** in English (check against past footage → add) or upload YAML | Detection | |
| **Replay** any footage through a fresh tracker + rule engine (same code as live) | Replay | ![](docs/screenshots/04-replay.png) |
| **Search & filter** by words, object, zone, colour or footage | Search | ![](docs/screenshots/05-search.png) |

Every detection is also listed as a plain line in **Logs** (`Blue Ford F150 spotted at basement, 12:00.`).

![Logs](docs/screenshots/06-logs.png)

## 4 · Results ([full tables](docs/metrics/METRICS.md), `python scripts/measure.py all --base <url>`)

Measured 20 Dec 2026. Speed, chat and storage figures come from the deployed app (free Render instance, Gemini `gemini-3.5-flash-lite`).

| # | Measure | Result |
|---|---|---|
| 7.1 | Detection, 38 real frames labelled by eye | YOLO11m + Gemini labelling: **precision 67%, recall 86%** (person 59 / 91, vehicle 98 / 79). YOLO11m alone: 56% / 92% |
| 7.2 | Alerts: 21 text patrols, 46 expected | **recall 100%**, 2 extra alerts (precision 96%); 4/4 processed clips raise their expected rules |
| 7.3 | Memory: one track ID per object | 9/9 tracking tests; on the gate and driveway clips 1 object = 1 track ID |
| 7.4 | Chat agent, 10 fixed questions, live LLM | **9/10** by the script (the miss says "2 times" where the script looks for "2 visits") |
| 7.5 | Speed, streaming vs sequential (800 ms simulated vision model) | first alert **6.5 s → 4.1 s**, total **35 s → 25 s** on the free server; 1.8 s → 0.9 s and 13.6 s → 2.5 s on a laptop |
| 7.6 | Efficiency | dedup skips **24%** of vision calls; **5.2 of 17** rules checked per event; **0.2%** of events sent to the LLM |
| 7.7 | Determinism | replay = live = backtest on **26/26** videos; streaming = sequential |

**Where it is weak**
- **Night fence clip:** 2 of 8 labelled people and 0 of 5 motorbikes found.
- **Busy street:** all 50 extra "people" are there. Distant passers-by were detected but not labelled, which counts against precision. All 6 false packages are there too.
- **Live gate-clip upload:** the loitering alert fired in 3 of 5 uploads. The server runs the smaller model and the lighter tracker, and the vision model takes 2 s to over 20 s a frame.
- **Chat questions** are the set the agent was developed against, so 9/10 is not a score on unseen questions.

![Test run](docs/screenshots/10-tests.png)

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
pytest                                                      # 162 tests offline, 5 skipped (includes Postgres parity tests with TEST_DATABASE_URL)
```
**Keys (one secret):** `GOOGLE_API_KEY`, plus model names `LLM_MODEL=gemini-3.5-flash-lite`, `VLM_MODEL=gemini-3.5-flash-lite`,
`EMBED_MODEL=gemini-embedding-001`. Without a key everything still runs: YOLO detection, router agent, template summary,
offline embeddings. **Deploy:** `render.yaml` creates the web service and a Postgres database (free tier: 30 days).

## 7 · What broke, and how it was fixed

Each of these worked on the first try, then failed on real input.

**Found by running the real clips**

| What broke | Why | Fix |
|---|---|---|
| Dedup dropped the gate clip: only 3 of 27 frames kept | a walking person barely changes a whole-frame fingerprint | added a local block-change test (22 of 27 kept) |
| The night climber was invisible | low light pushed the score (0.22-0.32) below the cut-off | night frames use a lower threshold; a weak first sighting is *tentative* until a second frame confirms it |
| A white SUV was reported as black | infrared footage has no real colour | no colour on black-and-white footage |
| 18 false loitering alerts on the street clip | 26 s had been stretched to about 9 min | that clip runs in real time |
| A child and an adult merged into one track | same zone, same class | children never merge with adults |
| The gate loiterer became two people, so the loitering alert vanished | the box tracker dropped them and issued a new id; a new id now rejoins if it reappears on the same spot |
| A man picked up the colour of the car beside him | the parser read "man next to a red car" as a red man | attributes stay with the vehicle |

**Still open:** the fence clip has two climbers but raises three climbing alerts. One climber is picked up again as a new identity (clothing colour changes under infrared-like light).

**Found by tests and hostile inputs**

| What broke | Fix |
|---|---|
| YAML read the rule key `on:` as `True` | normalise the key |
| Midnight reset dwell time, so the 00:04 loitering alert vanished | only the daily visit count resets |
| On-duty guards raised "loitering at main gate" | guards exempted in scripted patrols; on real video only a verified badge exempts |
| `blorp florp zzz` compiled into "alert on anything, anywhere"; a "moon base" rule became property-wide | the compiler refuses what it does not understand |
| Entering then leaving counted as an extra visit | leaving ends a visit and never starts one |
| "a blue F150 and a red Camry" was read as one vehicle | clause splitting handles colour and make |
| `?start=garbage` returned HTTP 500; unknown `/api/...` returned the web page | 400 and 404 |
| One bad query left the Postgres connection broken for every later request | roll back on error, clamp limits |

**Found after deploying**

| What broke | Why | Fix |
|---|---|---|
| Gemini embeddings failed with "client has been closed" | a new client per call was garbage-collected mid-request | one client per process, batched embeddings |
| Every restart re-seeded a remote database (minutes of warm-up) | seeding was unconditional | re-seed only when the seed data changes |
| 28 of 30 model calls failed with 429 | `gemini-3.8-flash` free tier allows 20 requests a day | use flash-lite; stop calling a model that is out of quota |
| The agent said no abduction was attempted | its alert list was cut off before reaching it | counts for every rule, most severe alerts first |
| The timeline read "undefined events" after a streaming upload | pipeline metrics missing from the frame payload | included them |

## 8 · Honest scope

- 3 of the 4 clips are public CCTV clips (credited in `clips.yaml`), not drone footage; telemetry for all clips is simulated, and
  short clips use a time step (e.g. 27 s of pacing = ~9 min of loitering) that is declared per clip.
- COCO-trained YOLO cannot see "climbing": on the fence clip it raises *restricted area*; *wall climbing* needs the VLM.
- Detection on the deployed free instance (0.1 CPU) is slow; showcase clips are pre-processed for that reason.
- More: [docs/DETAILS.md](docs/DETAILS.md) (design decisions, 55-case self-test battery) · [PROCESS_LOG.md](PROCESS_LOG.md) (what AI wrote, what I changed, bugs found).
