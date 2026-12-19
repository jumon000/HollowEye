"""Drone telemetry simulator (CLI). Same code the app uses (backend/app/ingest/telemetry.py).

  # a patrol plan, e.g. for a video clip: 20 frames over the gate, 20 over the driveway, one frame every 20 s
  python inputs/telemetry/telemetry_sim.py --plan main_gate:20,driveway:20 --start 2026-12-18T23:50 --step 20

  # telemetry for every line of a text-frame scenario (time + zone from the file, GPS/altitude/heading simulated)
  python inputs/telemetry/telemetry_sim.py --scenario inputs/text_frames/night_loiter.txt

  # regenerate inputs/telemetry/generated/*.csv for all scenarios
  python inputs/telemetry/telemetry_sim.py --all

Output columns: seq, time, zone, lat, lon, alt_m, heading_deg, speed_mps, battery_pct  (CSV on stdout or --out)."""
from __future__ import annotations
import argparse
import csv
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.config import settings                     # noqa: E402
from app.ingest.telemetry import for_points, generate   # noqa: E402
from app.zones import ZONES                         # noqa: E402

COLS = ["seq", "time", "zone", "lat", "lon", "alt_m", "heading_deg", "speed_mps", "battery_pct"]


def from_scenario(path: Path) -> list[dict]:
    pts = []
    for line in path.read_text(encoding="utf-8").splitlines():
        parts = [p.strip() for p in line.split("|", 2)]
        if line.startswith("#") or len(parts) != 3 or parts[1] not in ZONES:
            continue
        try:
            ts = datetime.fromisoformat(parts[0])
        except ValueError:
            continue
        pts.append((ts if ts.tzinfo else ts.replace(tzinfo=settings.tz), parts[1]))
    return for_points(sorted(pts, key=lambda p: p[0]))


def write(rows: list[dict], out) -> None:
    w = csv.DictWriter(out, fieldnames=COLS)
    w.writeheader()
    for r in rows:
        w.writerow({**{k: r[k] for k in COLS if k != "time"}, "time": r["ts"].astimezone(settings.tz).strftime("%Y-%m-%d %H:%M:%S")})


def main() -> None:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--plan", help="zone:frames,zone:frames,...")
    g.add_argument("--scenario", help="a text-frame file")
    g.add_argument("--all", action="store_true", help="every scenario in inputs/text_frames -> inputs/telemetry/generated/")
    ap.add_argument("--start", default="2026-12-18T23:50:00")
    ap.add_argument("--step", type=int, default=20)
    ap.add_argument("--out")
    a = ap.parse_args()
    if a.all:
        out_dir = Path(__file__).parent / "generated"
        out_dir.mkdir(exist_ok=True)
        for p in sorted((ROOT / "inputs" / "text_frames").glob("*.txt")):
            with open(out_dir / f"{p.stem}.csv", "w", newline="") as f:
                write(from_scenario(p), f)
            print("wrote", out_dir / f"{p.stem}.csv")
        return
    if a.plan:
        plan = [(z, int(n)) for z, n in (x.split(":") for x in a.plan.split(","))]
        bad = [z for z, _ in plan if z not in ZONES]
        if bad:
            raise SystemExit(f"unknown zone(s) {bad}; use {ZONES}")
        start = datetime.fromisoformat(a.start)
        rows = generate(plan, start if start.tzinfo else start.replace(tzinfo=settings.tz), a.step)
    else:
        rows = from_scenario(Path(a.scenario))
    if a.out:
        with open(a.out, "w", newline="") as f:
            write(rows, f)
    else:
        write(rows, sys.stdout)


if __name__ == "__main__":
    main()
