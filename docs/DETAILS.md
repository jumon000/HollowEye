<div align="center">

# 👁 HollowEye

**An AI security analyst for a patrolling drone** — it watches the video feed, remembers what it has seen, raises alerts with a recommended action, and answers questions about the night in plain English.

`Python · FastAPI · YOLO11 (OpenCV DNN) · Gemini LLM + VLM · SQLite (Postgres-ready) · React + TypeScript · pytest`

**Live demo → https://hollow-eye.onrender.com** *(free tier: the first load after idle can take about a minute)*

</div>

---

## 1 · What it does

A drone sits in a dock on the rooftop and patrols one gated apartment complex. HollowEye turns its **telemetry + video frames** into something an owner can act on:

- **Logs** every detection in plain English: `Blue Ford F150 spotted at basement, 12:00.`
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
| Alerts from rules, with recommendations | **Alerts** (11 rules + anomaly layer) |
| Frame-by-frame index, queryable by time / object | **Indexed Frames** |
| One-sentence video summary | **Briefing** (top of the page) |
| Follow-up questions | **Ask the Agent** |
| Context across the whole video; scale | tracker + **Briefing → Under the hood** |

| Briefing | Logs |
|---|---|
| ![Briefing](screenshots/01-overview.png) | ![Logs](screenshots/04a-logs.png) |
| **Alerts (grouped, with reasoning)** | **Indexed frames** |
| ![Alerts](screenshots/04-alerts.png) | ![Frames](screenshots/05-search-truck-events.png) |
| **Live analysis** | **Ask the Agent** |
| ![Live](screenshots/02-live-replay.png) | ![Chat](screenshots/07-chat.png) |

More: [video-clip path](screenshots/03-live-video-frames.png) · [rule: English → backtest → activate](screenshots/06-rules-backtest.png) · full write-up: [`docs/report`](report/HollowEye_Report.pdf) · video script: [`docs/video`](video/VIDEO_SCRIPT.md)

---

### Real object detection + LLM/VLM layer (new)

```
frame ─► YOLO11 full frame ─┐                                        ┌─► [VLM_MODEL set] set-of-marks: frame with numbered
         YOLO11 640px tiles ─┴► class-aware NMS + fragment merge ─► boxes ─┤   boxes → per-box keep/colour/make/model/action
                                (small objects from altitude)              └─► [no key] HSV colour vote + template description
     ─► ego-motion box tracker (ORB + RANSAC camera motion) ─► parked / moving / standing + stable box ids ─► tracker hints
     ─► existing pipeline: tracker ─► rules ─► anomaly ─► alerts ─► index        (bounding boxes stored with every event)

chat question ─► LLM agent (LLM_MODEL) ─ JSON tool calls ─► typed query tools (+ the deterministic router as a tool) ─► answer + cited frames
             └─► no key / LLM failure ─► deterministic router (previous behaviour)
summary      ─► LLM from a compact fact sheet (alerts, objects, times) ─► template fallback; the dashboard says which one wrote it
```

| Part | Where | Notes |
|---|---|---|
| Detector | `app/cv/detector.py` | YOLO11s exported to ONNX (`backend/models/yolo11s.onnx`, 38 MB) run by **OpenCV DNN**: no torch at runtime. Full-frame pass + overlapping 640 px tiles at native resolution (SAHI-style), merged with class-aware NMS and a containment rule that prefers the whole object over a tile-cut half. |
| Attributes | `app/cv/attributes.py` | Dominant colour per vehicle box (HSV pixel vote on the inner 60%), scene lighting. |
| Ego-motion tracker | `app/cv/motion.py` | The drone moves, so a parked car slides across the image. ORB keypoints + RANSAC similarity transform estimate the camera's motion; last frame's boxes are warped into this frame, then matched (IoU, then nearest centre). The residual motion decides **parked vs moving**, and box ids stop the event tracker from merging look-alike cars. |
| VLM labelling | `app/cv/describer.py` | **Set-of-marks**: the VLM sees the frame with numbered boxes and answers per number (keep/reject, colour, make, model, action) + a one-sentence description. The detector decides *where*; the VLM only says *what*, and can veto false positives but never invent objects. |
| LLM agent | `app/agent/llm_agent.py` | Provider-agnostic JSON tool loop (≤ 5 steps) over the same typed tools; never sees SQL; cited frame ids that were not in a tool result are dropped. |
| LLM summary | `app/summary.py` | One sentence from a fact sheet; source (`gemini:…` or `template`) is stored and shown. |
| Real footage | `scripts/process_footage.py`, `app/showcase.py` | Clips are processed offline (YOLO11m recommended, optional `--enrich` for the VLM) into `backend/showcase/<id>/`; at boot they are replayed through the normal pipeline, so the 512 MB free host never runs the detector to show real detections. |
| Boxes in the UI | `frontend/src/components/ui.tsx` | SVG overlay that crops exactly like the `object-fit: cover` image, on Briefing, Indexed Frames, Live and chat evidence. An "AI status" strip says what is switched on. |

**Keys (all optional, one secret):** `GOOGLE_API_KEY` + model names `LLM_MODEL=gemini-3.8-flash`, `VLM_MODEL=gemini-3.5-flash-lite` (or any OpenAI-compatible endpoint via `OPENAI_API_KEY` + `OPENAI_BASE_URL`). With no key: YOLO detection still runs, the chat uses the deterministic router and the summary uses the template.

**Add real footage:**
```bash
cd backend
python scripts/process_footage.py ~/Downloads/intersection.mp4 --id intersection --title "Busy intersection, afternoon" \
    --plan main_gate:20,driveway:20,parking:20 --start 2026-12-18T14:00 --weights models/yolo11m.onnx [--enrich]
```
(`yolo11m.onnx`: `pip install ultralytics && yolo export model=yolo11m.pt format=onnx imgsz=640 opset=12`; not committed, 80 MB.)

> Honest scope: the detector, tiling, colour, ego-motion tracker and showcase replay are tested offline and were checked end to end on a public parking-lot clip. The Gemini paths (VLM labelling, LLM agent, LLM summary) are tested with a scripted fake model only: this build environment could not reach Google's API. COCO-trained YOLO is weaker on strictly top-down views than a VisDrone-trained model; `DETECTOR_WEIGHTS` accepts any YOLO ONNX export.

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

![Streaming vs sequential](screenshots/08-streaming-ingest.png)

> Honest scope: the default describer is the mock, so latency is *simulated* (`SlowVLM`) to show the effect of a real 1–3 s model call; the Gemini path is implemented but unverified live. One process, in-memory queue: jobs do not survive a restart, and at most 2 run at once (HTTP 429 beyond that). API: `POST /api/ingest/clip` (`mode=stream|sequential`), `POST /api/ingest/sample`, `GET /api/ingest/{job}` (status, metrics, dead letters), `GET /api/ingest/{job}/stream` (SSE: `progress`, `frame`, `first_alert`, `done`/`failed`).

---

## The property and its inputs (`inputs/`)

**One fixed property:** a gated residential apartment complex that the drone patrols every day from its dock on the rooftop terrace.

```
 boundary_north (wall) ───────────────────────────────────────────────────────────────
   garden (lawns, kids' play area)   terrace (rooftop, drone dock)   utility (transformer, water tanks)
   lobby (tower entrance)            basement (residents' car park ramp)
   parking (visitor parking)         driveway (internal road)
   main_gate (security gate + guard cabin)
 boundary_south (wall) ───────────────────────────────────────────────────────────────
 restricted: utility, terrace, boundary walls
```

| Folder | Contents |
|---|---|
| [`inputs/text_frames/`](../inputs/text_frames) | **15 human-written patrols** of the complex (`time \| zone \| what the drone sees`): normal weekday, loiterer at the gate + van on the lawn, same car keeps coming back, boundary-wall breach + crowd at the gate, morning deliveries + parcel left in the lobby, intruder climbing the north wall, monkeys near the drone dock, guard shift change (must stay quiet), tailgater behind a resident's car, SUV idling at the gate, quiet rainy night (must stay quiet), unknown drone over the towers, society party (a guest and a child wander off), motorcycle casing the gate, cab blocking the gate |
| [`inputs/telemetry/`](../inputs/telemetry) | `telemetry_sim.py` (time, zone, GPS, altitude, heading, speed, battery from a patrol plan or a scenario) + `generated/` telemetry CSV for every patrol |
| [`inputs/rules/`](../inputs/rules) | `default_rules.yaml`: **11 residential rules** (person at the gate at night, loitering, unauthorised person in a restricted area, same outside vehicle 3+ times a day, vehicle idling at the gate at night, wall climbing, parcel left unattended, animal near the drone dock, vehicle blocking the gate / fire lane, child outside late at night, unknown drone over the complex) + `rule_ideas.md` |
| [`inputs/clips/`](../inputs/clips) | drop real apartment-complex clips here; `clips.yaml` gives each one an id, title, patrol plan over the complex's zones and a start time; `python scripts/process_footage.py --all` |

What each patrol triggers: wall climber → **critical** climbing + restricted zone; tailgater → person at the gate at night + loitering in the lobby; SUV at the gate → gate blocked + idling at night + person at the gate; casing motorcycle → *entered 3/4 times today*; parcel in the lobby → unattended parcel; monkeys → animal near the drone dock; society party → child outside late + loitering guest; cab → gate blocked; unknown drone → drone over the complex. **Guard shift change and the rainy night raise no alerts**: guards and maintenance staff are exempt from the gate, loitering and restricted-area rules (a false positive the guard scenario exposed).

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
│   │   ├── cv/          detector (YOLO11 + tiles) · attributes · motion (ego-motion tracker) · describer (set-of-marks VLM) · boxes
│   │   ├── agent/       tools (typed queries) · graph (router) · llm_agent (LLM tool loop)
│   │   ├── api/         routes (REST + SSE replay + clip upload)
│   │   ├── store.py  lifecycle.py  seed.py  summary.py  state.py  main.py
│   ├── sql/                          schema (SQLite) + schema_postgres
│   ├── models/yolo11s.onnx           detector weights (OpenCV DNN)
│   ├── showcase/                     real clips processed offline (frames + detections), replayed at boot
│   ├── scripts/process_footage.py    run the heavy detector (+ optional VLM) on a clip
│   └── tests/                        140 tests, run offline
├── frontend/src/{pages,components,lib}   7 pages, navy / cream / grey theme
└── render.yaml · PROCESS_LOG.md · docs/keepalive.workflow.example.yml  (cron ping to keep a free Render service awake)
```

**Run it**
```bash
pip install -r requirements.txt
cd backend && uvicorn app.main:app --port 8000      # http://127.0.0.1:8000  (UI is pre-built in frontend/dist)
# UI dev:  cd frontend && npm i && npm run dev        # proxies /api to :8000
```
No API key needed. Set `GOOGLE_API_KEY`, `VLM_MODEL`, `LLM_MODEL` (see `backend/.env.example`) to switch on VLM box labelling, the LLM chat agent, LLM summaries, escalation and the rule compiler.

---

## 3 · Impact (measured on the bundled demo data)

| Metric | Result |
|---|---|
| Data indexed | **129 frames → 152 events → 70 tracks → 35 alerts** (2 critical · 20 high · 8 medium · 5 low) across 15 text patrols + 1 synthetic clip |
| False alarms on quiet patrols | **0 alerts** on the guard shift change and the rainy night; the normal weekday raises none either |
| Rule-engine work | **2.1 rules checked per event vs 11** with brute force (**−81%**) |
| Vision cost | **52.8% fewer VLM calls** (17 of 36 sampled frames described) via perceptual-hash dedup |
| Query speed | **6–14 ms median, ≤ 31 ms p95** for time / object / colour / semantic queries |
| LLM-style escalation | **15%** of events on the stress mix (**0%** on the normal day); one judgement per rule per frame |
| Rule lifecycle | English → validated → backtested → versioned → hot-loaded in **one click** |
| Index proof | `EXPLAIN` on every documented query shows an index scan (Briefing page) |

> Honest scope: these are from a **demo dataset** (15 human-written text patrols + 1 synthetic aerial clip; real-footage numbers are added per clip in `backend/showcase/`), not real drone footage. The VLM saving comes from the synthetic clip, whose long static stretches favour dedup. The escalation figure misses my own < 10% target on the stress mix.

---

## 4 · Testing

**140 automated tests (+1 that runs once a real-footage showcase is committed), all offline, ~20 s** (`cd backend && pytest`): **21 detection + AI tests** (group I: tile coverage, tile-fragment merge, class-aware NMS, colour on 4 colours, lighting, ego-motion parked-vs-moving under a 40 px/frame camera pan, box-hint identity, cached-intent safety, empty scene, LLM agent tool loop with a scripted fake model, router delegation, bad tool arguments, invented frame ids dropped, LLM-failure fallback, LLM summary + template) + the original 118: **53 spec-driven** (groups A–G, mirroring the brief) + **10 streaming-ingest tests** (reorder, dead-letter, backpressure, retry cache, parallel speed-up, streaming = replay, time-to-first-alert, job isolation) + a **55-case self-test battery** of inputs I chose to break it with (`tests/test_h_battery.py`).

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

**Bugs earlier tests and screenshots caught** (full list in [`PROCESS_LOG.md`](../PROCESS_LOG.md)): YAML turning `on:` into `True`; a midnight reset that wiped dwell time; "delivery" parsed as a person; track ids colliding across videos; summaries counting other videos' objects; five identical alerts cluttering the dashboard.

**Not tested live:** the Gemini VLM / LLM paths (tested with a scripted fake model; this build environment could not reach Google's API; each has a tested non-LLM fallback), and the Render deployment (checked by hand: health, UI, chat, replay stream; no automated suite). No load test.

---

## 5 · Scope for improvement

1. **Accuracy numbers on real footage**: hand-label a few frames per clip and report detector precision/recall, YOLO-only vs YOLO + VLM set-of-marks; swap in VisDrone-trained weights for top-down views.
2. **Postgres + pgvector** in production (schema included, not wired) with real embeddings instead of the hashed bag-of-words search.
3. **Smarter re-identification**: appearance embeddings for people instead of "same place, close in time".
4. **Scale-out**: Redis for tracker state, `LISTEN/NOTIFY` for rule hot-reload across workers, Timescale partitions, one worker per property.
5. **Agent memory across sessions** and a LangGraph graph for multi-step investigations (the LLM tool loop is in place).
6. **Escalation budget** to get the LLM ratio under 10% on busy nights; human feedback to tune anomaly thresholds.
7. **Live RTSP ingest and multi-drone** support; warm-start and retro-check when a new rule activates.

## Tracking, behaviour and authorisation
**Three separate questions.** Tracking: which detection is the same continuously observed object? Behaviour: what is it doing? Authorisation: is that allowed here and now?

| Layer | Where | Notes |
|---|---|---|
| Multi-object tracker | `app/pipeline/mot/` | BoT-SORT (Ultralytics) for offline processing; a camera-motion-compensated IoU tracker on OpenCV for the 512 MB server, which cannot load torch. Track ids are temporary and scoped to camera + session. |
| Tracking stream | `mot/stream.py` | `TRACKING_FPS` consecutive frames, no VLM dedup; movement accumulates between the frames the vision model sees. A tracker error leaves a gap, never a failed job. |
| Behaviour | `app/pipeline/behavior/` | crossing / walking / stationary / patrolling_candidate / parked_candidate / unknown, per track. Dwell and coverage count observed time only. |
| Authorisation | `app/pipeline/authorization.py`, `inputs/roster/roster.yaml` | roster + shift + zone permission + a trusted access event, linked only when exactly one person is in the zone. A uniform or caption never exempts anyone on real video. |
| Rules | `guard_absent_gate`, `visitor_at_unmanned_gate`, fields such as `behavior_label`, `movement_score`, `authorization_status` | "No guard" counts only time the drone was actually watching the gate. |

**Limits.** Movement is measured in camera-compensated image space (box diagonals), not calibrated ground metres. Tracks can switch or fragment under occlusion. Patrol-route similarity is shown as context and never whitelists anyone. Text frames carry no boxes, so their behaviour is `unknown`. Live uploads use `TRACKING_ENABLED=off` on the free server. Not built from the spec: `rule_track_state` table, checkpoint time windows, appearance re-identification. The spec names Supabase / Next.js / LangGraph; this project keeps its existing Postgres / Vite React / tool-calling agent.
