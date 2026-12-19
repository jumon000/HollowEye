# inputs/: everything the agent consumes

| Folder | What | Used by |
|---|---|---|
| `text_frames/` | 15 human-written patrol scenarios, one line per frame: `local time \| zone \| what the drone sees` (first line `# title:`) | loaded at boot through the full pipeline (tracker, rules, alerts, index) |
| `telemetry/` | `telemetry_sim.py`: drone telemetry simulator (time, zone, GPS, altitude, heading, speed, battery); `generated/` has the telemetry for every scenario | the same code (`backend/app/ingest/telemetry.py`) gives every text frame and every video frame its telemetry |
| `rules/` | `default_rules.yaml`: the 11 residential alert rules; `rule_ideas.md`: rules to type on the Rules page | loaded at boot; new rules via the Rules page (English → validate → backtest → activate) |
| `clips/` | the 4 real clips + `clips.yaml` (id, title, patrol plan, start time) | `backend/scripts/process_footage.py --all` → `backend/showcase/` |

The property is a gated apartment complex. Add a scenario: drop a new `.txt` in `text_frames/` (zones: main_gate, driveway,
parking, lobby, basement, garden, terrace, utility, boundary_north, boundary_south) and restart. Add a rule: edit the YAML or use the Rules page.
