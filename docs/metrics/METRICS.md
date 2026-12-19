# HollowEye measurements

_Generated 2026-12-19 20:37 by `scripts/measure.py`._

## 7.1 Detection quality

no labels yet: run `prepare-labels`, then fill docs/eval/labels.json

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
| fence_climb_night | restricted_zone_intrusion | restricted_zone_intrusion | ✓ |
| shop_street_rain | none | none | ✓ |
| driveway_car_night | car_tampering | car_tampering | ✓ |

## 7.3 Memory correctness

Tracking tests: **9 passed in 0.17s**

| Real clip | Objects | Track IDs | One ID each |
|---|---|---|---|
| gate_loiter_day | {'person': 1} | {'person': 1} | ✓ |
| driveway_car_night | {'person': 1, 'vehicle': 1} | {'person': 1, 'vehicle': 1} | ✓ |

## 7.4 Agent Q&A

**10/10 correct** (engine: {'router': 10})

| Question | Correct | Engine | Answer (start) |
|---|---|---|---|
| What objects were in the video? | ✓ | router | Objects tracked: 62 vehicles (28 cars, 9 trucks, 9 sedans, 5 vans, 4 buses, 2 pickups); 52 people (9 guards, 7 |
| How many times did the blue F150 come in today? | ✓ | router | Blue Ford F150 [normal_day, VEH-005]: 2 visits on 2026-12-17 (10:00, 12:00); Blue Ford F150 [synthetic_patrol, |
| How often did the grey Honda Civic come in? | ✓ | router | Grey Honda Civic [repeat_vehicle, VEH-001]: 4 visits on 2026-12-17 (09:05, 11:20, 14:45, 16:30); Grey car [sho |
| Why was the 00:04 alert raised? | ✓ | router | Person loitering at main gate, 00:04. It was raised by rule 'loitering' v1 with high severity. Person at main  |
| How many critical alerts were there? | ✓ | router | 3 critical alerts: Person climbing at boundary north, 02:14. [critical]; Possible abduction: child being dragg |
| Was any child outside late at night? | ✓ | router | 1 child event(s): Child at garden, 22:15 (frame 338, PER-007) |
| Was there an attempted abduction? When? | ✓ | router | 1 matching alert(s): Possible abduction: child being dragged at main gate, 18:15. [critical, child_abduction_a |
| Anything suspicious near the lobby? | ✓ | router | 3 alert(s) near the lobby: Unattended parcel at lobby, 10:49. [low]; Person loitering at lobby, 23:31. [high]; |
| Show all monkey events | ✓ | router | 7 monkey event(s): Monkey at garden, 05:31 (frame 324, ANI-002); Monkey at garden, 05:31 (frame 324, ANI-003); |
| Show all cow events | ✓ | router | Not found: no cow events. |

## 7.5 Speed

| Run | Time to first alert | Total | p50 describer | p95 describer | Frames |
|---|---|---|---|---|---|
| sample_800ms_vlm_sequential | 1.83 s | 13.58 s | 804 ms | 806 ms | 16 |
| sample_800ms_vlm_stream | 0.86 s | 2.52 s | 815 ms | 825 ms | 16 |
| gate_clip_sequential | 28.76 s | 36.42 s | 1511 ms | 1791 ms | 22 |
| gate_clip_stream | 29.61 s | 30.25 s | 9559 ms | 10201 ms | 22 |

## 7.6 Efficiency

- Vision calls saved by dedup: **24.8%** (88/117 frames described)
- Rules checked per event: **3.94 of 15** (73.7% less than checking every rule)
- Events sent to the LLM: **0.1%** (1 of 690; only events no rule covers)
- Storage backend: sqlite

## 7.7 Determinism

- Replay == live: **25/25** videos
- Backtest == live (rule alerts): **25/25** videos
- Streaming == sequential ingest: **yes**
- Mismatches: none
