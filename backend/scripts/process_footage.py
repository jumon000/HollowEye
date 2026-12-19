"""Run the heavy detector on a real drone clip OFFLINE and write a showcase the app replays at boot.

    cd backend
    python scripts/process_footage.py ~/Downloads/parking.mp4 --id parking_lot --title "Parking lot, afternoon" \
        --plan parking:40,driveway:20 --start 2026-12-18T14:00 --weights models/yolo11m.onnx

Writes backend/showcase/<id>/{manifest.json, <n>.jpg} and docs/samples/<id>_<n>.jpg (annotated previews).
Re-run with --enrich to have the VLM label the boxes (needs GOOGLE_API_KEY/OPENAI_API_KEY + VLM_MODEL)."""
from __future__ import annotations
import argparse
import json
import sys
import time
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

import cv2

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.config import settings                                  # noqa: E402
from app.cv.describer import DroneCVDescriber, draw_marks, postprocess   # noqa: E402
from app.cv.motion import EgoMotionTracker                       # noqa: E402
from app.ingest.dedup import Deduper                             # noqa: E402
from app.ingest.sampler import sample_frames                     # noqa: E402
from app.pipeline.mot import make_tracker                        # noqa: E402
from app.pipeline.mot.stream import TrackingStream, merge_tracks  # noqa: E402
from app.zones import ZONES                                      # noqa: E402


def parse_plan(s: str) -> list[list]:
    plan = []
    for part in s.split(","):
        z, n = part.split(":")
        if z not in ZONES:
            raise SystemExit(f"unknown zone {z}; use one of {ZONES}")
        plan.append([z, int(n)])
    return plan


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("video", nargs="?")
    ap.add_argument("--all", action="store_true", help="process every clip listed in inputs/clips/clips.yaml")
    ap.add_argument("--id")
    ap.add_argument("--title")
    ap.add_argument("--source", default="real drone footage")
    ap.add_argument("--plan", default="driveway:15,parking:15,basement:15,main_gate:15")
    ap.add_argument("--start", default="2026-12-18T14:00:00", help="property-local time of the first frame")
    ap.add_argument("--step", type=int, default=20, help="simulated seconds between sampled frames")
    ap.add_argument("--fps", type=float, default=1.0)
    ap.add_argument("--width", type=int, default=settings.sample_max_width)
    ap.add_argument("--max-seconds", type=float, default=90)
    ap.add_argument("--weights", default=settings.detector_weights)
    ap.add_argument("--tiles", default="auto")
    ap.add_argument("--conf", type=float, default=settings.det_conf)
    ap.add_argument("--enrich", action="store_true")
    ap.add_argument("--out", default=str(ROOT / "showcase"))
    ap.add_argument("--previews", type=int, default=3)
    ap.add_argument("--track-fps", type=float, default=settings.tracking_fps, help="0 = old 1 fps ego-motion only")
    ap.add_argument("--tracker", default=settings.tracker_backend, help="botsort (needs ultralytics) | egomotion")
    a = ap.parse_args()
    if a.all:
        import yaml
        folder = ROOT.parent / "inputs" / "clips"
        clips = yaml.safe_load((folder / "clips.yaml").read_text(encoding="utf-8")) or []
        done = 0
        for c in clips:
            f = folder / c["file"]
            if not f.exists():
                print(f"skip {c['id']}: {f.name} not found in inputs/clips/")
                continue
            print(f"=== {c['id']} ({f.name})")
            run(argparse.Namespace(**{**vars(a), "video": str(f), "id": c["id"], "title": c.get("title", c["id"]),
                                     "source": c.get("source", a.source), "plan": c.get("plan", a.plan),
                                     "start": str(c.get("start", a.start)), "step": int(c.get("step", a.step))}))
            done += 1
        print(f"processed {done}/{len(clips)} clips")
        return
    if not (a.video and a.id and a.title):
        ap.error("give VIDEO --id --title, or --all")
    run(a)


def run(a) -> None:
    det = DroneCVDescriber(weights=a.weights, enrich=a.enrich, tiles=a.tiles, conf=a.conf)
    motion, dedup = EgoMotionTracker(), Deduper(settings.phash_threshold)
    out = Path(a.out) / a.id
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("*.jpg"):
        old.unlink()
    frames, ms, classes, sampled = [], [], Counter(), 0
    t_all = time.time()
    mot, every = None, 1
    if a.track_fps > 0:
        fast = DroneCVDescriber(weights=a.weights, enrich=False, tiles="off", conf=a.conf)   # one pass per tracking frame
        mot = TrackingStream(fast.detect_objects, make_tracker(a.tracker, session_id=a.id))
        every = max(1, round(a.track_fps / a.fps))
    base = datetime.fromisoformat(a.start)
    for fine, (fine_idx, img) in enumerate(sample_frames(a.video, a.fps * every, a.width)):
        idx = fine_idx // every
        if idx / a.fps > a.max_seconds:
            break
        if mot is not None:
            mot.feed(img, base + timedelta(seconds=fine / (a.fps * every)))
        if fine_idx % every:
            continue
        sampled += 1
        tracks = mot.take() if mot is not None else None
        if not dedup.keep(img):
            continue
        intent = det.describe(img)
        intent = merge_tracks(intent, tracks) if mot is not None else postprocess(motion, img, intent)
        if mot is not None:
            intent["detector"]["tracker"] = mot.tracker.backend
        ms.append(intent["detector"]["ms"])
        classes.update(o.get("subtype") or o["type"] for o in intent["objects"])
        name = f"{idx}.jpg"
        cv2.imwrite(str(out / name), img, [cv2.IMWRITE_JPEG_QUALITY, 82])
        frames.append({"raw_idx": idx, "file": name, "intent": intent})
        print(f"[{idx:3d}] {intent['detector']['ms']:7.0f} ms  passes={intent['detector']['passes']}  "
              f"cam={'ok' if intent.get('motion', {}).get('camera', {}).get('ok') else '--'}  {intent['description'][:110]}")
    stats = {"sampled": sampled, "kept": len(frames), "detector": det.name, "weights": Path(a.weights).name,
             "avg_detect_ms": round(sum(ms) / max(len(ms), 1)), "detections": sum(classes.values()), "classes": dict(classes.most_common()),
             "frame_wh": frames[0]["intent"]["detector"]["frame_wh"] if frames else None, "wall_s": round(time.time() - t_all, 1)}
    if mot is not None:
        stats.update(tracker=mot.tracker.backend, tracking_fps=round(a.fps * every, 2), tracking_frames=mot.frames, track_ids=len(mot.ids))
    man = {"video_id": a.id, "title": a.title, "source": a.source, "plan": parse_plan(a.plan), "start": a.start, "step_s": a.step,
           "stats": stats, "frames": frames}
    (out / "manifest.json").write_text(json.dumps(man, indent=1), encoding="utf-8")
    prev = ROOT.parent / "docs" / "samples"
    prev.mkdir(parents=True, exist_ok=True)
    for f in sorted(frames, key=lambda f: -len(f["intent"]["objects"]))[:a.previews]:
        img = cv2.imread(str(out / f["file"]))
        cv2.imwrite(str(prev / f"{a.id}_{f['raw_idx']}.jpg"), draw_marks(img, f["intent"]["objects"]), [cv2.IMWRITE_JPEG_QUALITY, 85])
    print(json.dumps(stats, indent=1))


if __name__ == "__main__":
    main()
