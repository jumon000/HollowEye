"""clip.mp4 -> sample -> phash dedup -> telemetry -> VLM -> embed -> save JPG -> frames row -> (live) pipeline."""
from __future__ import annotations
import logging
import time
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional

import cv2

from app.config import settings
from app.ingest import telemetry
from app.ingest.dedup import Deduper
from app.ingest.sampler import sample_frames
from app.ingest.vlm import get_vlm, image_key
from app.models import Frame
from app.pipeline.anomaly import AnomalyScorer
from app.pipeline.rules.engine import RuleEngine
from app.pipeline.runner import Pipeline

log = logging.getLogger("clip")
STATIC = Path(__file__).resolve().parent.parent.parent / "static" / "frames"


def ingest_clip(path: str, video_id: str, patrol_plan: list[tuple[str, int]], start_ts: datetime, store, rules,
                vlm=None, live: bool = True, step_s: int = 20, progress: Optional[Callable[[dict], None]] = None,
                title: str = "") -> dict:
    vlm = vlm or get_vlm()
    cb = progress or (lambda d: None)
    dedup = Deduper(settings.phash_threshold)
    samples = list(sample_frames(path, settings.sample_fps))
    tele = telemetry.generate(patrol_plan, start_ts, step_s)
    cb({"stage": "sampled", "sampled": len(samples)})
    store.upsert_video(video_id, title or video_id, source_url=f"uploaded clip ({vlm.name} describer)")
    out_dir = STATIC / video_id
    out_dir.mkdir(parents=True, exist_ok=True)
    pipe = Pipeline(RuleEngine(rules), store=store, anomaly=AnomalyScorer(store)) if live else None
    kept = described = n_alerts = 0
    latencies: list[float] = []
    for idx, img in samples:
        if not dedup.keep(img):
            continue
        kept += 1
        t = tele[min(idx, len(tele) - 1)]
        t0 = time.time()
        data = vlm.describe(img, image_key(img))
        latencies.append(time.time() - t0)
        described += 1
        jpg = out_dir / f"{idx}.jpg"
        cv2.imwrite(str(jpg), img, [cv2.IMWRITE_JPEG_QUALITY, 80])
        frame = Frame(video_id=video_id, seq=idx, ts=t["ts"], zone=t["zone"], lat=t["lat"], lon=t["lon"], alt_m=t["alt_m"],
                      image_url=f"/static/frames/{video_id}/{idx}.jpg", description=data.get("description") or "No description",
                      vlm_json=data, source="video")
        if pipe is not None:
            res = pipe.process_frame(frame)
            n_alerts += len(res.alerts)
        else:
            store.insert_frame(frame)
            store.commit()
        cb({"stage": "described", "sampled": len(samples), "kept": kept, "described": described, "alerts": n_alerts})
    stats = {"video_id": video_id, "sampled": len(samples), "kept": kept, "skipped": dedup.skipped, "vlm_calls": described,
             "vlm_calls_saved_pct": round(100 * dedup.skipped / max(len(samples), 1), 1),
             "avg_vlm_latency_ms": round(1000 * sum(latencies) / max(len(latencies), 1), 1), "alerts": n_alerts, "describer": vlm.name}
    cb({"stage": "done", **stats})
    return stats
