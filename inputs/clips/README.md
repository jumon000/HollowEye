# inputs/clips: the 4 real clips

| File | What it shows | Zone / clock / step | Expected |
|---|---|---|---|
| `gate_loiter_day.mp4` | person pacing by the main gate (own footage) | main_gate · 11:40 · 20 s | loitering |
| `fence_climb_night.mp4` | intruder at / over the boundary fence at night | boundary_south · 01:50 · 10 s | restricted area (+ wall climbing with the VLM) |
| `shop_street_rain.mp4` | busy rainy street outside the gate | main_gate · 18:35 · real time | nothing (normal traffic) |
| `driveway_car_night.mp4` | person at a parked car at night (IR) | driveway · 20:41 · 30 s | car tampering |

Settings live in `clips.yaml`. Process (from `backend/`): `python scripts/process_footage.py --all --weights models/yolo11m.onnx [--enrich]`
→ `backend/showcase/<id>/` (frames + detections), replayed through the pipeline at boot. Uploading one of these files on the Live
page reuses its `clips.yaml` settings automatically.
