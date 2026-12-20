"""Simulated drone telemetry. The zone comes from the patrol plan (ground truth), NOT from the VLM.
A record: {seq, ts, zone, lat, lon, alt_m, heading_deg, speed_mps, battery_pct}. CLI: inputs/telemetry/telemetry_sim.py"""
from __future__ import annotations
import math
import random
from datetime import datetime, timedelta
from app.zones import ZONE_CENTROIDS


def _record(seq: int, ts: datetime, zone: str, rng: random.Random, prev: dict | None, battery: float) -> dict:
    lat0, lon0 = ZONE_CENTROIDS[zone]
    lat, lon = lat0 + rng.uniform(-2e-5, 2e-5), lon0 + rng.uniform(-2e-5, 2e-5)
    heading = speed = 0.0
    if prev is not None:
        dy, dx = (lat - prev["lat"]) * 111_320, (lon - prev["lon"]) * 111_320 * math.cos(math.radians(lat))
        dt = max((ts - prev["ts"]).total_seconds(), 1e-6)
        heading, speed = (math.degrees(math.atan2(dx, dy)) + 360) % 360, math.hypot(dx, dy) / dt
    return {"seq": seq, "ts": ts, "zone": zone, "lat": round(lat, 7), "lon": round(lon, 7), "alt_m": round(rng.uniform(25, 40), 1),
            "heading_deg": round(heading, 1), "speed_mps": round(min(speed, 15.0), 2), "battery_pct": round(battery, 1)}


def generate(patrol_plan: list[tuple[str, int]], start: datetime, step_s: int = 10, seed: int = 7) -> list[dict]:
    """Patrol plan [(zone, n_frames), ...] -> one record per frame, step_s seconds apart (used for video clips)."""
    rng = random.Random(seed)
    out: list[dict] = []
    seq, battery = 0, 100.0
    for zone, n in patrol_plan:
        for _ in range(n):
            out.append(_record(seq, start + timedelta(seconds=seq * step_s), zone, rng, out[-1] if out else None, battery))
            battery = max(15.0, battery - step_s * 0.02)
            seq += 1
    return out


def for_points(points: list[tuple[datetime, str]], seed: int = 7) -> list[dict]:
    """Timestamped zone visits (e.g. the lines of a text-frame scenario) -> telemetry records."""
    rng = random.Random(seed)
    out: list[dict] = []
    battery = 100.0
    for i, (ts, zone) in enumerate(points):
        if out:
            battery = max(15.0, battery - (ts - out[-1]["ts"]).total_seconds() * 0.002)
        out.append(_record(i, ts, zone, rng, out[-1] if out else None, battery))
    return out


def at(tele: list[dict], idx: int, step_s: int) -> dict:
    """Telemetry for sampled frame `idx`. Past the end of the patrol plan the drone stays over the last zone and the clock
    keeps running (before: every later frame got the LAST record, i.e. one shared timestamp, so their order was lost)."""
    if idx < len(tele):
        return tele[idx]
    last = tele[-1]
    extra = idx - (len(tele) - 1)
    return {**last, "seq": idx, "ts": last["ts"] + timedelta(seconds=extra * step_s), "speed_mps": 0.0}


def even_plan(zones: list[str], n_frames: int) -> list[tuple[str, int]]:
    """Split n_frames over the zones as evenly as possible, in order (used for clips with no plan of their own)."""
    n_frames = max(n_frames, len(zones))
    base, rem = divmod(n_frames, len(zones))
    return [(z, base + (1 if i < rem else 0)) for i, z in enumerate(zones)]
