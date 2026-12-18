# HollowEye — video walkthrough: outline + script

**Target length: 7 min 15 s** (brief: 5–8 min, own voice). **~80 % demo, ~20 % process.**
Record **one audio file per segment**, named `seg01`, `seg02` … (`.wav`, `.mp3` or `.m4a`), then I time the screen to each file.
Speak naturally and change any wording — the lines are a base, not a contract. Keep each segment within ±10 s of its target.

| # | Segment | Target | Share |
|---|---|---|---|
| 1 | Hook, problem, spec | 0:35 | demo |
| 2 | Architecture | 0:40 | demo |
| 3 | Logs | 0:30 | demo |
| 4 | Live analysis (night patrol) | 0:55 | demo |
| 5 | Alerts, reasoning, memory | 0:45 | demo |
| 6 | Emergency scenario | 0:30 | demo |
| 7 | Indexed frames | 0:35 | demo |
| 8 | Follow-up questions | 0:40 | demo |
| 9 | Rules in English | 0:35 | demo |
| 10 | Scale + the video path | 0:40 | demo |
| 11 | How I worked with AI | 0:55 | **process** |
| 12 | Limits and next steps | 0:25 | process |

---

### 1 · Hook, problem, spec — 35 s
**Screen:** Briefing page, summary sentence at the top, then the "How this meets the brief" cards.
> Hi, I'm [name]. A docked drone patrols a property every night, and nobody has time to watch that footage. So I built HollowEye, a security analyst for that drone. It takes in telemetry and video frames, writes a plain-English log of what it sees, raises alerts with a recommended action, remembers objects across the whole video, and lets an owner ask questions afterwards. This is the live app. At the top is a one-sentence summary of each patrol, and these cards map every part of the brief to a page I'll show you.

### 2 · Architecture — 40 s
**Screen:** Report, architecture diagram.
> Here's the design. Each frame arrives with telemetry: time, zone and altitude. Near-identical frames are dropped by a perceptual hash before any model call. The rest are described and turned into typed events. A tracker gives every object a long-lived identity, so it knows visits and dwell time. An indexed rule engine checks only the rules that could apply, then a statistical anomaly layer and a judged escalation handle the unusual cases. Everything lands in one store, and the dashboard and chat agent read it through typed queries.

### 3 · Logs — 30 s
**Screen:** Logs page; filter by object "vehicle"; open a row to show the frame.
> Every detection becomes a log line an owner can read, like "Blue Ford F150 spotted at garage, 12:00." I can filter by patrol, object or zone, and open any line to see the frame it came from. Frames here are text-simulated, as the brief allows, and each one is drawn as a top-down drone view so the index is visual too.

### 4 · Live analysis — 55 s
**Screen:** Live Analysis, patrol "Night: gate loiterer…", speed 2×, replay running; logs stream; alert toast appears; timeline marks.
> This replays a patrol through the same pipeline used live. Logs stream on the right, the drone view on the left, and the timeline shows where alerts landed. Watch the gate: a person is standing there at 23:57, and again at 23:59, 00:01 and 00:04. The tracker knows it's the same person, so at 00:04 it raises "Person loitering at main gate" — with a recommended action, not just a label. Then at 03:10 a white van appears in the backyard, which the anomaly layer flags because nothing like it has been seen there at that hour.

### 5 · Alerts, reasoning, memory — 45 s
**Screen:** Alerts page; open the 00:04 loitering alert (reasoning, track history); scroll to "×5" row; point at the Civic "entered 4 times".
> Every alert explains itself. For the loitering alert: it's night, the person stayed seven minutes, and the track has four earlier sightings, with the whole history underneath. Five people at the gate in one frame used to be five identical rows; now they group into one, times five. And memory works across the day: this grey Civic has entered four times, which is exactly the "entered twice today" style of context the brief asks for.

### 6 · Emergency scenario — 30 s
**Screen:** Live Analysis, patrol "Perimeter breach + gate crowd", replay to the critical alert.
> Now an emergency. Someone climbs the north perimeter at two a.m. That's the only critical alert in the data, and the recommendation changes with it: dispatch security immediately and notify the on-call manager. A normal-day patrol of twenty-two frames, by contrast, produces zero alerts, so it isn't crying wolf.

### 7 · Indexed frames — 35 s
**Screen:** Indexed Frames; chip "All truck events"; chip "After midnight"; semantic search "white van backyard".
> The index is frame by frame, queryable by time, object, colour or meaning. "All truck events" returns every frame with the F150, in order. "After midnight" filters by time. And semantic search finds frames by description, for example the white van in the backyard. These queries return in about ten milliseconds, and the Briefing page shows that each one uses an index.

### 8 · Follow-up questions — 40 s
**Screen:** Ask the Agent; click "What objects were in the video?", "Show all truck events", "Why was the 00:04 alert raised?".
> The agent answers follow-up questions. "What objects were in the video?" "Show all truck events." "Why was the 00:04 alert raised?" It answers from the index only, cites times and frames, and says "not found" instead of guessing. Under the hood it's a deterministic router over typed queries, not free-form SQL. I chose that so it can't invent rows.

### 9 · Rules in English — 35 s
**Screen:** Rules page; Compile → Interpretation; Backtest; Activate.
> Owners can write rules in plain English. I type one, it's compiled into a structured rule, validated against known zones and fields, then backtested on the stored footage to see what it would have caught, before it goes live. It's versioned and hot-loaded, so nothing is overwritten and there's no redeploy.

### 10 · Scale and the video path — 40 s
**Screen:** Briefing → "Under the hood" opened; then Live Analysis with the synthetic clip.
> For scale: only 1.83 of the 8 rules are checked per event, because rules are indexed by hour, object and zone. Before the vision model, a perceptual hash drops duplicate frames — 52.8 percent of calls saved on this clip. This is the real video path, and it streams: frames are sampled, de-duplicated, and described by parallel workers, then re-ordered into one tracker. On the sample clip with a simulated model delay, the first alert arrives in one second instead of two and a half, and the whole clip in 2.8 seconds instead of 15. I haven't load-tested it; the next step is one worker per property with Postgres and Redis.

### 11 · How I worked with AI — 55 s   *(process)*
**Screen:** Spec file → PROCESS_LOG → terminal with 53 passing tests.
> Process. Before prompting, I broke the problem into phases: core logic on text frames first, then rules, storage, the agent, the interface, and last the real video path. I gave Claude Code that plan and had it write each piece, then I checked the output. Where I changed its direction: it matched vehicles within fifteen minutes, which could never count a truck returning hours later, so I split strong and weak identity. Its first agent used free-form SQL; I replaced it with typed tools. There are 108 tests, 53 from the brief and 55 of my own inputs written to break it: hostile strings, boundary times, gibberish rules. They found seven real findings, like a rule that said \u201calert on everything\u201d, and they all pass now.

### 12 · Limits and next steps — 25 s   *(process)*
**Screen:** Report, "Known gaps" and "Next steps".
> What's not done: the vision model in the demo is a stand-in, I haven't verified the Gemini path live, and escalation is 15 percent against my 10 percent goal. Next, I'd run a real model on licensed footage, score it against hand-labelled frames, and move to Postgres. Thanks for watching.

---
**Before you record, fill in:** your name (segment 1) and anything you want to say differently in segment 11 — it's the part they'll judge most on *how you think*, so use your own words and mention which tools were new to you.
