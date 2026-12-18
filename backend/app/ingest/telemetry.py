"""Simulated drone telemetry. The zone comes from the patrol plan (ground truth), NOT from the VLM."""
from __future__ import annotations
import random
from datetime import datetime, timedelta
from app.zones import ZONE_CENTROIDS


def generate(patrol_plan: list[tuple[str, int]], start: datetime, step_s: int = 10, seed: int = 7) -> list[dict]:
    rng = random.Random(seed)
    out, seq = [], 0
    for zone, n in patrol_plan:
        lat0, lon0 = ZONE_CENTROIDS[zone]
        for _ in range(n):
            out.append({"seq": seq, "ts": start + timedelta(seconds=seq * step_s), "zone": zone,
                        "lat": lat0 + rng.uniform(-2e-5, 2e-5), "lon": lon0 + rng.uniform(-2e-5, 2e-5), "alt_m": round(rng.uniform(25, 40), 1)})
            seq += 1
    return out
