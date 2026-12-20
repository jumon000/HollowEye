"""Real-footage showcase: clips pre-processed OFFLINE by scripts/process_footage.py (YOLO11m + tiles + ego-motion tracker),
shipped as JPG frames + a manifest of detector output. At boot they are replayed through the normal Pipeline (tracker,
rules, anomaly, alerts, index), so the deployed demo shows real detections without needing the detector, a GPU or an
API key on a 512 MB free instance."""
from __future__ import annotations
import json
import logging
import shutil
from datetime import datetime
from pathlib import Path

from app.config import settings
from app.ingest import telemetry
from app.models import Frame
from app.pipeline.anomaly import AnomalyScorer
from app.pipeline.rules.engine import RuleEngine
from app.pipeline.runner import Pipeline
from app.summary import refresh

log = logging.getLogger("showcase")
BASE = Path(__file__).resolve().parent.parent
SHOWCASE = BASE / "showcase"
STATIC = BASE / "static" / "frames"


def manifests(root: Path = SHOWCASE) -> list[dict]:
    out = []
    for m in sorted(root.glob("*/manifest.json")):
        try:
            d = json.loads(m.read_text(encoding="utf-8"))
            d["_dir"] = m.parent
            out.append(d)
        except Exception:                                   # noqa: BLE001 - a broken manifest must not stop the boot
            log.exception("bad manifest %s", m)
    return out


def load_one(man: dict, store, rules) -> dict:
    vid = man["video_id"]
    start = datetime.fromisoformat(man["start"])
    if start.tzinfo is None:
        start = start.replace(tzinfo=settings.tz)
    plan = [tuple(p) for p in man["plan"]]
    tele = telemetry.generate(plan, start, int(man.get("step_s", 20)))
    dst = STATIC / vid
    dst.mkdir(parents=True, exist_ok=True)
    store.upsert_video(vid, man.get("title", vid), source_url=man.get("source", "real footage"))
    pipe = Pipeline(RuleEngine(rules), store=store, anomaly=AnomalyScorer(store))
    for fr in man["frames"]:
        src = Path(man["_dir"]) / fr["file"]
        if src.exists():
            shutil.copyfile(src, dst / fr["file"])
        t = telemetry.at(tele, fr["raw_idx"], int(man.get("step_s", 20)))
        intent = fr["intent"]
        pipe.process_frame(Frame(video_id=vid, seq=fr["raw_idx"], ts=t["ts"], zone=t["zone"], lat=t["lat"], lon=t["lon"], alt_m=t["alt_m"],
                                 image_url=f"/static/frames/{vid}/{fr['file']}", description=intent.get("description") or "No description",
                                 vlm_json=intent, source="video"))
    pipe.flush()
    refresh(store, vid, man.get("title", vid))
    return {"video_id": vid, **pipe.metrics(), **man.get("stats", {})}


def materialize(root: Path = SHOWCASE) -> None:
    """Copy the showcase frames into static/ without touching the database."""
    for man in manifests(root):
        dst = STATIC / man["video_id"]
        dst.mkdir(parents=True, exist_ok=True)
        for fr in man["frames"]:
            src = Path(man["_dir"]) / fr["file"]
            if src.exists():
                shutil.copyfile(src, dst / fr["file"])


def load_all(store, rules, root: Path = SHOWCASE) -> list[dict]:
    stats = []
    for man in manifests(root):
        try:
            stats.append(load_one(man, store, rules))
        except Exception:                                   # noqa: BLE001
            log.exception("showcase %s failed", man.get("video_id"))
    return stats
