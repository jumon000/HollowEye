<div align="center">

# 👁 HollowEye

**A drone security analyst for one gated apartment complex.**

### [▶ Try it live: hollow-eye.onrender.com](https://hollow-eye.onrender.com)

[All measurements](docs/metrics/METRICS.md) · [Design details](docs/DETAILS.md) · [Process log](PROCESS_LOG.md)

</div>

---

# Our Model

## What we built

A drone on the roof patrols the property. HollowEye turns what it sees into:

- **Alerts** with a severity and a recommended action
- **Logs** in plain English (`Blue Ford F150 spotted at basement, 12:00.`)
- **A searchable record** of every frame
- **Answers** to questions, with the frames as proof
- **Rules** you write in English ("alert if no guard is at the main gate for 20 minutes")

## How we built it

```mermaid
flowchart LR
  V[Video clip] --> S[Sample 1 fps] --> D[Skip duplicates] --> Y[YOLO11 detector] --> G[Gemini vision labels]
  T[Text frames] --> P[Parser]
  TM[Telemetry: time, zone, GPS] --> K
  G --> K[Tracker: same object, same ID]
  P --> K
  K --> B[Behaviour + authorisation] --> R[Indexed rules]
  R --> A[Alerts]
  R -->|no rule covers it| L[LLM anomaly check] --> A
  K --> DB[(Postgres + pgvector)]
  A --> DB
  DB --> C[Ask Hollow]
  DB --> UI[Web app]
```

- **Sample and skip:** one frame a second; near-identical frames never reach a model.
- **Detect, then describe:** YOLO finds and boxes objects; Gemini only labels what was boxed.
- **Track:** camera motion is compensated, so a parked car stays "parked" while the drone moves.
- **Decide:** rules are indexed by hour, object and zone, so each event checks only the few that can match.
- **Escalate rarely:** the LLM sees only unusual events that no rule covers.
- **Order:** vision runs in parallel; tracking and rules stay in frame order, so live and replay agree.
- **Remember:** everything is stored; chat reads it through fixed query tools, never free-form SQL.

| Layer | Tech |
|---|---|
| Vision | YOLO11 (OpenCV DNN), BoT-SORT (offline), Gemini `3.5-flash-lite` |
| Language and search | Gemini LLM, `gemini-embedding-001`, pgvector |
| Backend | Python, FastAPI, server-sent events |
| Data | Postgres (SQLite when run locally) |
| Frontend | React, TypeScript, Vite |
| Hosting and tests | Render (free tier), pytest, Playwright |

## Testing

| Input | What we test with |
|---|---|
| **Text frames** [`inputs/text_frames/`](inputs/text_frames) | 21 written patrols with their expected alerts: abduction attempt, fight, fall, break-in, wall climb, missing guard, and quiet nights that must stay silent |
| **Video clips** [`inputs/clips/`](inputs/clips) | 4 real clips: person pacing at a gate (own footage), night fence climb, rainy street, person at a parked car |
| **Telemetry** [`inputs/telemetry/`](inputs/telemetry) | a simulator giving time, zone, GPS, altitude, heading, speed and battery per frame |
| **Rules** [`inputs/rules/`](inputs/rules) | 17 residential rules, plus rules typed in English or uploaded as YAML |

```bash
pip install -r requirements.txt
cd backend
pytest                                   # 162 passed, 5 skipped
uvicorn app.main:app --port 8000         # open http://127.0.0.1:8000 (no key needed)
python ../inputs/telemetry/telemetry_sim.py --scenario ../inputs/text_frames/night_loiter.txt
```
Add `GOOGLE_API_KEY` for Gemini and `DATABASE_URL` for Postgres.

![Test run](docs/screenshots/10-tests.png)

## Results: 7 performance measures

Measured 20 Dec 2026 with `python scripts/measure.py all --base <url>`.

| # | Measure | Result |
|---|---|---|
| 1 | **Detection**, 38 frames labelled by eye | precision **67%**, recall **86%** (detector alone: 56% / 92%) |
| 2 | **Alerts**, 46 expected | recall **100%**, precision **96%** (2 extras); all 4 processed clips correct |
| 3 | **Memory**, one ID per object | **9/9** tracking tests; correct on the gate and driveway clips |
| 4 | **Chat**, 10 fixed questions, live | **9/10** (the miss is wording: "2 times" for "2 visits") |
| 5 | **Speed**, streaming vs one-by-one | first alert **6.5 → 4.1 s**, total **35 → 25 s** (server, simulated vision model) |
| 6 | **Efficiency** | **24%** of vision calls skipped; **5.2 of 17** rules checked per event; **0.2%** of events sent to the LLM |
| 7 | **Determinism** | replay = live = backtest on **26/26** videos |

## Our live website: how to test it

**https://hollow-eye.onrender.com** (first visit can take a minute while the free server wakes).

### 1 · Detection
![Detection](docs/screenshots/01-detection.png)

Ask Hollow "Was there an attempted abduction?". Then upload [`child_abduction_attempt.txt`](inputs/text_frames/child_abduction_attempt.txt) and watch the alerts arrive.

### 2 · Replay
![Replay](docs/screenshots/04-replay.png)

Plays as soon as you open it. Pick any footage, stop or restart it, and see boxes, summary and alerts again.

### 3 · Search
![Search](docs/screenshots/05-search.png)

Type what you are looking for, or tap a filter. Results from video clips and text patrols are listed separately.

### 4 · Logs
![Logs](docs/screenshots/06-logs.png)

One plain line per sighting, tagged low (blue), medium (yellow) or high (red) when it raised an alert. Filter by patrol, object or zone.

## Scalability

| Already in place | Next step to grow |
|---|---|
| Rules indexed, so more rules barely add work per event | Split rules per property |
| Bounded queue and parallel vision workers | Move the queue to Redis, workers on several machines |
| Time, zone, object and vector indexes in Postgres | Partition tables by month |
| Duplicate frames dropped before any model call | One stream per drone, each with its own tracker |

Today it is one process serving one property. Multi-drone load has not been tested.

## Future scope

- Live drone video feed (RTSP) instead of uploaded clips
- Phone, SMS or WhatsApp alerts for critical events
- Re-identify a person across cameras and days
- A model fine-tuned on night and top-down footage
- Guard rosters and gate access logs from real systems
- Several properties and drones, with user logins

---

# The Process

## Approach: spend compute only where it matters

| Idea | Why | Effect |
|---|---|---|
| Drop duplicate frames | a drone often sees the same thing twice | 24% fewer vision calls |
| Detector first, vision model second | boxes are cheap; descriptions are not | the model labels boxes and cannot invent new ones |
| Index the rules | most rules cannot match a given event | 5.2 of 17 checked |
| LLM only for the unexplained | a rule already explains its own alert | 0.2% of events |
| Stream and parallelise | the owner wants the first alert, not the last frame | first alert 37% sooner |
| Same pipeline for live, replay and backtest | results must be repeatable | 26/26 identical |

## What broke, and how we fixed it

**Real clips**

| Bug | Why → fix |
|---|---|
| Gate clip kept 3 of 27 frames | a walking person barely changes the whole frame → also compare small blocks |
| Night climber invisible | low light lowered the score → lower night threshold, confirmed by a second frame |
| White SUV reported as black | infrared has no colour → skip colour on such footage |
| 18 false loitering alerts on a street | 26 s was stretched to 9 min → run that clip in real time |
| Child and adult became one track | same zone and class → never merge the two |
| Man took the colour of a nearby car | the parser mixed them → colour stays with the vehicle |
| Loitering alert vanished | the tracker renamed the person → rejoin a new ID on the same spot |

**Tests and hostile inputs**

| Bug | Why → fix |
|---|---|
| Rule key `on:` read as `True` | a YAML quirk → normalise it |
| 00:04 loitering alert missing | midnight reset the dwell time → reset only visit counts |
| Guards "loitering" at their own gate | everyone looked alike to the rule → exempt guards |
| Gibberish became "alert on everything" | the compiler guessed → it now refuses |
| One bad query broke all later ones | the database transaction stayed open → roll back |

**After deploying**

| Bug | Why → fix |
|---|---|
| Embeddings failed: "client closed" | a new client per call was discarded mid-request → reuse one |
| Restarts took minutes | the database was re-filled every time → only when the data changes |
| 28 of 30 model calls rejected | that model's free tier allows 20 a day → switch model, stop retrying |
| Chat denied a real abduction | the alert list was cut off → send counts and the worst first |
| Chat missed a child seen at night | the LLM searched badly → give it the exact database lookup first |

## Weaknesses and how we plan to fix them

Most come from running on free services. **The targets are goals, not measurements.**

| Weakness today | Cause | Plan | Now → target |
|---|---|---|---|
| Extra and missed objects | small general detector, street crowds | fine-tune on drone footage, larger model on a GPU | precision 67% → **85%**, recall 86% → **92%** |
| Night fence clip is poor (no motorbikes found) | dark, blurred, unusual angle | night training data, thermal camera | 2/8 people → **6/8** |
| One climber counted twice | identity switches in low light | appearance-based re-identification | 3 climbing alerts → **2** (two climbers) |
| Slow first alert on a real upload (about 64 s) | free server (0.1 CPU, 512 MB) | paid instance or GPU worker | 64 s → **under 5 s** |
| Gate clip upload alerts 3 times in 5 | lighter model and tracker on that server | run the full model and BoT-SORT live | 3/5 → **5/5** |
| Chat tested only on known questions | free lightweight LLM, small question set | stronger LLM, 50 unseen questions | 9/10 known → **95%** unseen |
| Sleeps when idle; database expires | free hosting | paid web service and database | about 1 min wake-up → **none** |
