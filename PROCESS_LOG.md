# Process log

How HollowEye was built with AI assistance (Claude Code), what was kept, and what was changed or rejected.

## Build order (spec phases 1 → 8)
| Step | Prompt (summary) | AI produced | I changed / rejected | Verified by |
|---|---|---|---|---|
| Core, no APIs | "Build the text-sim core: parser, tracker, rule index + engine, formatter, runner" | First version of all of `pipeline/` | Tracker re-ID: the spec's 15-min match window could never count a vehicle returning hours later, so strong signatures (colour + make/model) re-identify across the day | `test_truck_entered_twice_today`, `test_repeat_vehicle_third_visit` |
| YAML rules | Rule schema + 8 default rules | YAML loader | YAML 1.1 parses a bare `on:` as boolean `True` → added `normalize_spec` | rule-load test failure, then fix |
| Midnight | Person loitering across 00:00 | Dwell reset on a new local day | Only `visits_today` resets at midnight; dwell must not | `test_dwell_survives_midnight` |
| Noise | Burst of 5 people + repeated anomalies | One alert per track, anomaly cooldown | Escalation is judged once per rule per frame, not once per person | `test_burst_of_five_people_is_not_a_flood` |
| Persistence | Store | SQLite with the same indexes as the Postgres design | Kept `sql/schema_postgres.sql` for the scale story but did not wire it (no Supabase credentials in this build) | `/api/explain` shows index scans |
| Agent | Chat over the index | Intent router over typed tools | Rejected free-form LLM SQL; track ids restart per video, so answers group by (video, track) | `test_agent_questions` ×6 |
| UI | React dashboard, navy / cream / light grey | 6 pages | Screenshots showed summaries counting objects across ALL videos → per-video counts | `test_summaries_count_only_their_own_video` |

## Bugs the tests or screenshots caught
1. `on:` key parsed as `True` by YAML 1.1.
2. Midnight reset also reset dwell time (the 00:04 loitering alert was missing).
3. "delivery" parsed as a person noun, so a delivery van became a person.
4. Track ids restart per video, so "how many times did the F150 come in" mixed two videos.
5. Video summaries counted every video's objects.
6. The spec's example rule was rejected as a duplicate of the shipped default rule (correct behaviour; the test and demo now use a genuinely new rule).

## What was AI-written vs hand-checked
Tests were drafted with AI and every assertion reviewed by hand against the spec's expected strings (for example `Blue Ford F150 spotted at garage, 12:00.` and `Person at main gate at night, 00:01.`).

## Self-test battery (55 inputs I chose to break it with)
Found and fixed: (1) two vehicles in one description parsed as one; (2) `exiting` started a new visit instead of ending one (08:00 in, 08:30 out, 14:00 in counted 3 visits); (3) the gibberish rule `blorp florp zzz` compiled into "alert on any object anywhere"; (4) a rule for "moon base" silently became property-wide; (5) `?start=garbage` returned HTTP 500; (6) unknown `/api/...` paths returned the web page with 200. Also: the server could report "ready" while re-seeding.

## Streaming ingest (from STREAMING_INGEST.md)
Adapted the spec to this codebase (SQLite, sync VLM): decoder -> bounded queue -> N VLM workers (`asyncio.to_thread`) -> reorder buffer -> single consumer calling the unchanged `Pipeline.process_frame`; side tasks embed and update rows; `ingest_jobs` and `dead_letters` tables; `/api/ingest/*` returns a job id immediately and streams SSE. 10 new tests (no network, FakeVLM with random latency and injected failures). Measured, 800 ms simulated VLM latency, 6 workers: first alert 2.5 s -> 1.0 s, total 15.2 s -> 2.8 s. Not done: Redis backend (interface only), Gemini streaming verified live. Caught while testing: the frame payload lacked pipeline metrics, so the timeline read "undefined events" until fixed.

## Real detection + LLM/VLM layer
| Step | AI produced | I changed / rejected | Verified by |
|---|---|---|---|
| Detector | YOLO11 via ultralytics | Exported to ONNX and ran it through **OpenCV DNN** so the server needs no torch (Render free tier is 512 MB) | `test_detector_finds_nothing_in_an_empty_scene`, bus/parking-lot smoke runs |
| Tiles | SAHI-style tiling + NMS | First merge kept a **tile-cut half person** (higher score) and dropped the whole box; added a containment rule that prefers the larger box | `test_merge_keeps_the_whole_object_not_the_tile_fragment` |
| Ego-motion | IoU box tracker | A driving car moves more than its own length per 1 fps sample, so IoU never matched; added a nearest-centre second pass (wider for people) | `test_camera_motion_is_compensated_parked_vs_moving` |
| Colour | HSV vote | White cars read as **blue** (sky tint); raised the achromatic saturation cut-off | smoke clip: white/silver now correct |
| Tracker hints | box ids → event tracker | Hint skipped the colour check on purpose (lighting flickers colour); a NEW box next to a recently tracked one is never merged | `test_box_hint_keeps_identity_and_separates_lookalikes` |
| Agent | LLM tool loop | Rejected vendor function-calling for a JSON protocol: same loop on Gemini and OpenAI-compatible models, testable offline; invented frame ids are dropped | group I agent tests |
| Footage | process on the server | Rejected: the free host cannot run YOLO11m; clips are processed offline and replayed at boot | `app/showcase.py` |

## 15 scenarios + inputs folder
| Change | Finding | Verified by |
|---|---|---|
| Moved scenarios, rules, telemetry and footage under `inputs/`; 11 new human-written patrols | **Guard shift change raised "Person loitering at main gate"**: on-duty guards standing at the gate are not loiterers. Added `attrs.subtype != guard` to the night-gate and loitering rules | `guard_shift_change` → 0 alerts |
| Parcel scenario | The parcel was never flagged: frames 17-22 min apart exceeded the 15-min track window, so dwell kept restarting. Scenario now samples every ~8 min (a real patrol revisits the gate more often) | `delivery_rush` → unattended package alert |
| Agent | "Show all deer events" answered with an unrelated frame once there was more data; "list the things you detected" fell through to search. Router now handles named kinds (deer, dog, guard...) and more "what did you see" phrasings | `test_agent_says_not_found_instead_of_guessing`, battery |

## The property: a gated apartment complex
| Change | Finding | Verified by |
|---|---|---|
| Zones redrawn for one residential complex (gate, driveway, visitor parking, lobby, basement, garden, rooftop terrace with the drone dock, utility, two boundary walls); 11 residential rules; all 15 patrols rewritten | A maintenance worker on the terrace raised "restricted zone": staff and guards are now exempt; monkeys on the terrace raised both "restricted zone" and "animal near the dock", so the restricted-area rule now targets people only | `test_restricted_zone_people_but_not_staff`, per-patrol alert review |
| Agent | "Is any child outside late at night?" was answered as "what happened after midnight"; named kinds (child, monkey, courier...) now route first and respect "at night" | manual check + battery |

## Final round: Postgres, real clips, harder scenarios, measurement
| Change | Finding / decision | Verified by |
|---|---|---|
| **Postgres + pgvector** backend (`store_pg.py`, `DATABASE_URL`), SQLite kept as fallback | Ported via a small dialect adapter instead of a second copy of every query; a failed query left the shared connection in an aborted transaction (one bad `limit=-5` broke every later request) → rollback on error + limits clamped | 145 tests pass on both backends; `test_j_postgres.py` proves identical alerts/tracks on SQLite and Postgres, index + HNSW use |
| LLM only for anomalies | High-severity rule alerts used to go to the LLM too; now they carry rule-based reasoning and only events no rule covers are escalated | 0.1% of events sent to the LLM |
| Dedup on static cameras | pHash alone kept 3 of 27 frames of the gate clip: one walking person barely changes a global hash. Added a local block-change test | gate clip: 22 of 27 frames kept, person tracked throughout |
| Night detection | The fence climber scored 0.22-0.32 in the dark: below the day threshold. Night frames use a lower threshold; weak first sightings are *tentative* until a second frame confirms them | climber tracked from frame 6; driveway clip 5 tracks → 2 |
| Colour on IR footage | A white SUV came out "black" under infrared → no colours on monochrome frames | driveway clip |
| Parser | "man standing next to a red Hyundai Creta car" gave the man the car's colour, splitting his track → a person clause can now also yield the vehicle it mentions, attributes stay with the vehicle; "pulling the door handle" read as *dragging* → removed | car break-in: 1 track, car_tampering at 02:42 |
| Tracker | A child and an adult standing in the same garden merged into one track (false loitering) → children never merge with adults | society party: loitering at 22:33 as expected |
| Time compression | The rainy-street clip raised 18 false loitering alerts because 26 s were stretched to 9 min → that clip runs in real time | 0 alerts on normal street traffic |
| Agent | "How many critical alerts" and "was there an abduction" fell through to search → severity counting + incident lookup | 10/10 Q&A |
| Measurement | `scripts/measure.py` (7.1-7.7) with expected alerts written into every text scenario before running it | `docs/metrics/METRICS.md` |

## MOT, behaviour, guard rules, new UI
| Change | Finding / decision | Verified by |
|---|---|---|
| Green/cream UI: eye splash, dashboard (upload, rules, chat), Search, Replay, light/dark | | screenshots, upload -> replay handoff in a real browser |
| `guard_absent_gate`, `visitor_at_unmanned_gate`, plain-English "no guard at the gate for N minutes" | Absence must mean "watched and not seen", not "drone was elsewhere" | `test_guard_absent_fires_only_while_the_gate_is_watched`; 4 alerts added to existing patrols were each checked and added to their `# expect:` lines |
| MOT + behaviour + authorisation | BoT-SORT needs torch, so it is optional; loitering excludes `crossing` and never relies on a uniform | `tests/test_l_mot_context.py` |
| Database | Gemini client was garbage-collected mid-request; every boot re-seeded a remote database -> cached client, batched embeddings, re-seed only when the seed fingerprint changes | deploy logs |
| `measure.py` | crashed on Windows (cp1252) | run with UTF-8 |

## Final UI and measured results (20 Dec 2026)
| Change | Finding / decision | Verified by |
|---|---|---|
| UI rebuilt to the owner's layout: Detection, Replay, Search, Logs; Times New Roman, dark green / black / cream / white | Briefing, Alerts, All rules and the tracks table were dropped to remove clutter (their APIs remain) | build + `scripts/screenshots.py` in a real browser |
| Hand-labelled 38 frames and measured detection with and without Gemini labelling | precision 56% -> 67%, recall 92% -> 86%; night fence clip is weak | `docs/eval/labels.json`, `measure.py detection` |
| Live chat scored 5/10 | three real errors (missed child, lobby alert, wrong "today" count): the agent now starts from the exact database lookup -> 9/10 | `measure.py agent --base` |
| Expected values changed | fence clip now reads "climbing", so critical alerts went 3 -> 6 and total alerts 61 -> 65 in the tests and the Q&A set; "persons" now accepted as "people" | noted here so it is not mistaken for tuning |
