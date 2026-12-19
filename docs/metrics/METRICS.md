# HollowEye measurements

_Generated 2026-12-20 00:13 by `scripts/measure.py`._

## 7.1 Detection quality (vs hand labels)

38 labelled frames; detector output sources: {'yolo+vlm': 415, 'yolo': 12}

| Type | TP | FP | FN | Precision | Recall |
|---|---|---|---|---|---|
| person | 72 | 50 | 7 | 59.0% | 91.1% |
| vehicle | 42 | 1 | 11 | 97.7% | 79.2% |
| package | 0 | 6 | 0 | 0.0% | None% |
| **all** | 114 | 57 | 18 | **66.7%** | **86.4%** |

## 7.2 Alert correctness

21 text scenarios, 46 expected alerts: **recall 100.0%**, **2 extra alerts** (precision 95.8%).

| Scenario | Expected | Fired correctly | Missed | Extra |
|---|---|---|---|---|
| cab_blocking_gate | 2 | 2 | - | - |
| car_break_in | 2 | 2 | - | - |
| casing_motorcycle | 2 | 2 | - | - |
| child_abduction_attempt | 3 | 3 | - | - |
| delivery_rush | 1 | 1 | - | - |
| elderly_fall | 1 | 1 | - | - |
| fight_in_parking | 3 | 3 | - | - |
| guard_shift_change | 0 | 0 | - | - |
| monkeys_on_terrace | 1 | 1 | - | animal_on_terrace@06:05 |
| night_loiter | 3 | 3 | - | - |
| normal_day | 0 | 0 | - | - |
| perimeter_breach | 5 | 5 | - | - |
| quiet_rainy_night | 0 | 0 | - | - |
| repeat_vehicle | 2 | 2 | - | - |
| society_party | 2 | 2 | - | - |
| stalker_following | 2 | 2 | - | - |
| suspicious_suv_idle | 6 | 6 | - | - |
| tailgating_gate | 2 | 2 | - | - |
| unknown_drone | 1 | 1 | - | drone_over_complex@20:23 |
| unmanned_gate_night | 4 | 4 | - | - |
| wall_climber | 4 | 4 | - | - |

| Real clip | Expected rules | Fired | OK |
|---|---|---|---|
| gate_loiter_day | loitering | loitering | ✓ |
| fence_climb_night | restricted_zone_intrusion, wall_climbing | restricted_zone_intrusion, wall_climbing | ✓ |
| shop_street_rain | none | none | ✓ |
| driveway_car_night | car_tampering | car_tampering | ✓ |

## 7.3 Memory correctness

Tracking tests: **9 passed in 1.54s**

| Real clip | Objects | Track IDs | One ID each |
|---|---|---|---|
| gate_loiter_day | {'person': 1} | {'person': 1} | ✓ |
| driveway_car_night | {'person': 1, 'vehicle': 1} | {'person': 1, 'vehicle': 1} | ✓ |

## 7.4 Agent Q&A

**9/10 correct** (engine: {'llm': 10})

| Question | Correct | Engine | Answer (start) |
|---|---|---|---|
| What objects were in the video? | ✓ | llm | Tracked objects include 167 people, 47 vehicles, 11 animals, 10 packages, and 2 drones (frame 64). |
| How many times did the blue F150 come in today? | ✗ | llm | The blue F150 came in 2 times today on 2026-12-17, at 10:00 and 12:00 (frames 8, 9, 10, 11, 154, 155). |
| How often did the grey Honda Civic come in? | ✓ | llm | The grey Honda Civic came in 4 times on 2026-12-17 at 09:05, 11:20, 14:45, and 16:30 (frame 28). |
| Why was the 00:04 alert raised? | ✓ | llm | The alert at 00:04 was raised because a person was loitering at the main gate during night time and had stayed |
| How many critical alerts were there? | ✓ | llm | There were 6 critical alerts, including person climbing incidents at the north and south boundaries between 01 |
| Was any child outside late at night? | ✓ | llm | A child was detected in the garden at 22:15 (frame 109). Recommendation: Check garden perimeter security for l |
| Was there an attempted abduction? When? | ✓ | llm | Yes, a critical child abduction attempt was detected at the main gate at 18:15 (frame 61). Recommendation: Rev |
| Anything suspicious near the lobby? | ✓ | llm | There were 3 alerts near the lobby: an unattended parcel at 10:49 (frame 73) and two high-severity person loit |
| Show all monkey events | ✓ | llm | There were 7 monkey events recorded: in the garden at 05:31 (frame 95), and at the terrace at 05:40, 05:52, an |
| Show all cow events | ✓ | llm | No cow events were found on the property. |

## 7.5 Speed

| Run | Time to first alert | Total | p50 describer | p95 describer | Frames |
|---|---|---|---|---|---|
| sample_800ms_vlm_sequential | 6.48 s | 35.28 s | 804 ms | 818 ms | 17 |
| sample_800ms_vlm_stream | 4.09 s | 25.06 s | 1030 ms | 1478 ms | 17 |
| gate_clip_sequential | None s | 83.98 s | 2122 ms | 2374 ms | 22 |
| gate_clip_stream | 64.04 s | 69.89 s | 15900 ms | 22904 ms | 22 |

## 7.6 Efficiency

- Vision calls saved by dedup: **23.9%** (89/117 frames described)
- Rules checked per event: **5.23 of 17** (69.2% less than checking every rule)
- Events sent to the LLM: **0.2%** (1 of 612; only events no rule covers)
- Storage backend: postgres

## 7.7 Determinism

- Replay == live: **26/26** videos
- Backtest == live (rule alerts): **26/26** videos
- Streaming == sequential ingest: **yes**
- Mismatches: none
