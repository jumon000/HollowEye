from __future__ import annotations
from datetime import datetime
from app.models import Frame
from app.pipeline.rules.engine import RuleEngine
from app.pipeline.rules.schema import Rule
from app.pipeline.runner import Pipeline
from app.timeutil import hhmm


def frames_from_rows(rows: list[dict]) -> list[Frame]:
    return [Frame(video_id=r["video_id"], seq=r["seq"], ts=datetime.fromisoformat(r["ts"]), zone=r["zone"], lat=r.get("lat"), lon=r.get("lon"),
                  alt_m=r.get("alt_m"), image_url=r.get("image_url"), description=r["description"], vlm_json=r["vlm_json"],
                  source=r.get("source", "text_sim"), frame_id=r["frame_id"]) for r in rows]


def backtest(rule: Rule, store, video_ids: list[str] | None = None) -> dict:
    """Replay stored frames through a FRESH sandbox (Tracker + RuleEngine(dry_run) with ONLY this rule). Writes nothing."""
    hits = []
    for v in store.videos():
        if video_ids and v["video_id"] not in video_ids:
            continue
        pipe = Pipeline(RuleEngine([rule], dry_run=True), store=None, anomaly=None, escalate_enabled=False)
        for res in pipe.run(frames_from_rows(store.frames_for_replay(v["video_id"]))):
            for a in res.alerts:
                hits.append({"video_id": v["video_id"], "ts": a.ts.isoformat(), "time": hhmm(a.ts), "track_id": a.track_id,
                             "frame_id": a.frame_id, "image_url": res.frame.image_url, "message": a.message, "severity": a.severity,
                             "description": res.frame.description})
    return {"count": len(hits), "hits": hits}
