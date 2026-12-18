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
