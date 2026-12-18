from __future__ import annotations
import asyncio
import json
import os
import tempfile
import uuid
from collections import Counter
from datetime import datetime
from typing import Any, Optional

from fastapi import APIRouter, BackgroundTasks, File, Form, HTTPException, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from app.agent.graph import answer
from app.agent.tools import Tools
from app.config import settings
from app.ingest.clip_pipeline import ingest_clip_stream, run_sequential_job
from app.ingest.jobs import TooManyJobs
from app.ingest.vlm import SlowVLM, get_vlm
from app.pipeline.anomaly import AnomalyScorer
from app.pipeline.rules.backtest import frames_from_rows
from app.pipeline.rules.engine import RuleEngine
from app.pipeline.runner import Pipeline
from app.state import state
from app.timeutil import hhmm, to_local
from app.zones import OBJECT_TYPES, ZONES

router = APIRouter(prefix="/api")


def _store():
    if not state.ready:
        raise HTTPException(503, "warming up")
    return state.store


def _loc(row: dict) -> dict:
    row = dict(row)
    if "ts" in row:
        row["time"] = hhmm(row["ts"])
        row["local_ts"] = to_local(row["ts"]).isoformat()
    return row


@router.get("/health")
def health():
    return {"ok": True, "ready": state.ready, "db": "ok" if state.ready else "warming"}


@router.get("/videos")
def videos():
    return _store().videos()


@router.get("/frames")
def frames(start: str | None = None, end: str | None = None, zone: str | None = None, video_id: str | None = None, limit: int = 100):
    return [_loc(r) for r in _store().query_frames(start, end, zone, video_id, min(limit, 500))]


@router.get("/events")
def events(object_type: str | None = None, subtype: str | None = None, zone: str | None = None, start: str | None = None,
           end: str | None = None, color: str | None = None, video_id: str | None = None, limit: int = 200):
    attrs = {"color": color} if color else None
    return [_loc(r) for r in _store().query_events(object_type, subtype, zone, start, end, attrs, video_id=video_id, limit=min(limit, 1000))]


@router.get("/alerts")
def alerts(severity: str | None = None, start: str | None = None, end: str | None = None, video_id: str | None = None, include_info: bool = True):
    rows = _store().query_alerts(severity, start, end, video_id)
    return [_loc(r) for r in rows if include_info or not r["is_info"]]


@router.get("/logs")
def logs(video_id: str | None = None, object_type: str | None = None, zone: str | None = None, limit: int = 500):
    """Human log lines ('Blue Ford F150 spotted at garage, 12:00.') for every event, oldest first."""
    from app.pipeline.formatter import object_h
    rows = _store().query_events(object_type, None, zone, None, None, None, video_id=video_id, limit=min(limit, 1000))
    out = []
    for r in rows:
        r = _loc(r)
        out.append({"event_id": r["event_id"], "frame_id": r["frame_id"], "video_id": r["video_id"], "time": r["time"], "ts": r["ts"], "zone": r["zone"],
                    "track_id": r["track_id"], "object_type": r["object_type"], "action": r["action"], "image_url": r["image_url"],
                    "line": f"{object_h(r['attrs'] or {}, r['subtype'], r['object_type'])} spotted at {r['zone'].replace('_', ' ')}, {r['time']}."})
    out.sort(key=lambda x: (x["video_id"], x["ts"]))
    return out


@router.get("/search")
def search(q: str, k: int = 12, start: str | None = None, end: str | None = None):
    return [_loc(r) for r in _store().semantic_search(q, k, start, end)]


@router.get("/summary")
def summary(video_id: str | None = None):
    return [{"video_id": v["video_id"], "title": v["title"], "summary": v["summary"]} for v in _store().videos() if not video_id or v["video_id"] == video_id]


@router.get("/stats")
def stats():
    s = _store()
    ev = s.query_events(limit=100000)
    al = s.query_alerts(limit=100000)
    by_hour = Counter(to_local(e["ts"]).hour for e in ev)
    totals = {k: sum(m.get(k, 0) for m in state.metrics.values()) for k in ("frames", "events", "alerts", "escalation_calls")}
    checked = sum(m["avg_rules_checked"] * m["events"] for m in state.metrics.values())
    return {
        "frames": len(s.query_frames(limit=100000)), "events": len(ev), "tracks": len({e["track_id"] + e["video_id"] for e in ev}),
        "alerts": len([a for a in al if not a["is_info"]]), "info_alerts": len([a for a in al if a["is_info"]]),
        "alerts_by_severity": dict(Counter(a["severity"] for a in al if not a["is_info"])),
        "events_by_type": dict(Counter(e["object_type"] for e in ev)), "events_by_zone": dict(Counter(e["zone"] for e in ev)),
        "events_by_hour": [{"hour": h, "events": by_hour.get(h, 0)} for h in range(24)],
        "vlm_calls_saved_pct": state.ingest_stats.get("vlm_calls_saved_pct"), "ingest": state.ingest_stats,
        "avg_rules_checked": round(checked / max(totals["events"], 1), 2), "total_rules": len(state.manager.active_rules()),
        "escalation_ratio": round(totals["escalation_calls"] / max(totals["events"], 1), 3),
        "streaming": {**state.jobs.summary(), "dead_letters_total": len(s.dead_letters())},
        "vocab": {"zones": ZONES, "object_types": OBJECT_TYPES},
    }


@router.get("/explain")
def explain():
    s = _store()
    qs = {
        "events between 22:00-01:00": ("select * from events where ts between ? and ?", ("2026-12-17T16:30:00+00:00", "2026-12-17T19:30:00+00:00")),
        "all truck events": ("select * from events where object_type=? and ts>=?", ("vehicle", "2026-12-17")),
        "history of one track": ("select * from events where track_id=? order by ts", ("VEH-001",)),
        "anything blue": ("select * from events where json_extract(attrs,'$.color')=?", ("blue",)),
        "events in a zone": ("select * from events where zone=? and ts>=?", ("garage", "2026-12-17")),
        "alerts by severity": ("select * from alerts where severity=? order by ts", ("high",)),
    }
    return [{"query": k, "sql": v[0], "plan": s.explain(v[0], v[1])} for k, v in qs.items()]


# ---------- replay (SSE) ----------
@router.get("/replay/stream")
async def replay_stream(video_id: str, speed: float = 1.0):
    s = _store()
    rows = s.frames_for_replay(video_id)
    if not rows:
        raise HTTPException(404, f"unknown video {video_id}")
    frames = sorted(frames_from_rows(rows), key=lambda f: f.ts)
    pipe = Pipeline(RuleEngine(state.manager.active_rules()), store=None, anomaly=AnomalyScorer(s))   # fresh state each replay

    async def gen():
        yield f"data: {json.dumps({'type': 'start', 'video_id': video_id, 'total': len(frames), 'rules': pipe.engine.total_rules})}\n\n"
        for i, f in enumerate(frames):
            res = pipe.process_frame(f)
            payload = {"type": "frame", "i": i, "total": len(frames), "time": hhmm(f.ts), "frame": {
                "frame_id": f.frame_id, "seq": f.seq, "zone": f.zone, "alt_m": f.alt_m, "image_url": f.image_url, "description": f.description,
                "time": hhmm(f.ts), "source": f.source},
                "logs": res.logs,
                "alerts": [{"severity": a.severity, "message": a.message, "recommendation": a.recommendation, "reasoning": a.reasoning,
                            "kind": a.kind, "rule_id": a.rule_id, "zone": a.zone, "time": hhmm(a.ts), "is_info": a.is_info} for a in res.alerts],
                "metrics": pipe.metrics()}
            yield f"data: {json.dumps(payload)}\n\n"
            if speed > 0:
                await asyncio.sleep(max(0.05, 1.1 / speed))
        yield f"data: {json.dumps({'type': 'end', 'metrics': pipe.metrics()})}\n\n"

    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


# ---------- rules ----------
class TextBody(BaseModel):
    text: str


class SpecBody(BaseModel):
    spec: dict[str, Any]
    source_text: str = ""


@router.get("/rules")
def rules():
    _store()
    return state.manager.listing()


@router.post("/rules/compile")
def rules_compile(b: TextBody):
    _store()
    return state.manager.compile(b.text)


@router.post("/rules/validate")
def rules_validate(b: SpecBody):
    _store()
    return state.manager.validate(b.spec)


@router.post("/rules/backtest")
def rules_backtest(b: SpecBody):
    _store()
    return state.manager.backtest(b.spec)


@router.post("/rules/activate")
def rules_activate(b: SpecBody):
    _store()
    out = state.manager.activate(b.spec, b.source_text)
    if not out["ok"]:
        raise HTTPException(422, out["errors"])
    return out


@router.post("/rules/{rule_id}/disable")
def rules_disable(rule_id: str):
    _store()
    if not state.manager.disable(rule_id):
        raise HTTPException(404, "no active rule with that id")
    return {"ok": True}


# ---------- chat ----------
class ChatBody(BaseModel):
    message: str
    history: list[Any] = []


@router.post("/chat")
def chat(b: ChatBody):
    out = answer(b.message, Tools(_store()), b.history)
    out["frames"] = [dict(f) for f in out["frames"]]
    return out


# ---------- clip upload ----------
def _clip_seconds(path: str) -> float:
    import cv2
    cap = cv2.VideoCapture(path)
    try:
        if not cap.isOpened():
            raise ValueError("not a readable video")
        fps = cap.get(cv2.CAP_PROP_FPS) or 10.0
        return (cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0) / fps
    finally:
        cap.release()


def _launch(job, coro_or_fn, threaded: bool = False) -> None:
    """Run the ingest job in the background and turn any crash into a 'failed' event."""
    async def runner():
        try:
            if threaded:
                await asyncio.to_thread(coro_or_fn)
            else:
                await coro_or_fn
        except Exception as e:                       # noqa: BLE001
            job.fail(f"{type(e).__name__}: {e}")
    job.task = asyncio.create_task(runner())


@router.post("/ingest/clip")
async def ingest(file: UploadFile = File(...), video_id: Optional[str] = Form(None), mode: str = Form("stream")):
    """Returns a job id immediately; progress, frames and alerts stream from GET /ingest/{job_id}/stream."""
    s = _store()
    name = (file.filename or "").lower()
    if not name.endswith((".mp4", ".mov", ".webm")):
        raise HTTPException(400, "upload an .mp4, .mov or .webm clip")
    data = await file.read()
    if len(data) > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(413, f"clip too large (max {settings.max_upload_mb} MB)")
    tmp = tempfile.NamedTemporaryFile(suffix=os.path.splitext(name)[1] or ".mp4", delete=False)
    tmp.write(data); tmp.close()
    try:
        secs = _clip_seconds(tmp.name)
    except ValueError as e:
        os.unlink(tmp.name)
        raise HTTPException(400, str(e))
    if secs > settings.max_clip_seconds:
        os.unlink(tmp.name)
        raise HTTPException(413, f"clip is {secs:.0f}s; max {settings.max_clip_seconds}s")
    return _start_job(tmp.name, video_id, mode, file.filename or "clip", latency_ms=0, workers=None)


def _start_job(path: str, video_id: Optional[str], mode: str, title: str, latency_ms: int, workers: Optional[int]):
    s = _store()
    if mode not in ("stream", "sequential"):
        raise HTTPException(400, "mode must be 'stream' or 'sequential'")
    vid = video_id or f"upload_{uuid.uuid4().hex[:6]}"
    try:
        job = state.jobs.create(vid, mode, s)
    except TooManyJobs as e:
        raise HTTPException(429, str(e))
    vlm = get_vlm()
    if latency_ms:
        vlm = SlowVLM(vlm, latency_ms)
    plan = [("main_gate", 20), ("driveway", 20), ("garage", 20)]
    start = datetime.now(settings.tz).replace(microsecond=0)
    rules = state.manager.active_rules()
    if mode == "stream":
        _launch(job, ingest_clip_stream(path, vid, plan, start, s, rules, job, vlm=vlm, title=title, concurrency=workers))
    else:
        _launch(job, lambda: run_sequential_job(path, vid, plan, start, s, rules, job, vlm=vlm, title=title), threaded=True)
    return {"job_id": job.job_id, "video_id": vid, "mode": mode}


@router.post("/ingest/sample")
async def ingest_sample(mode: str = "stream", latency_ms: int = 800, workers: int = 6):
    """Runs the bundled synthetic clip with a simulated VLM latency, so streaming vs sequential can be compared on screen."""
    _store()
    from app.ingest.synth import render_clip
    latency_ms = max(0, min(latency_ms, 3000)); workers = max(1, min(workers, 8))
    tmp = tempfile.NamedTemporaryFile(suffix=".mp4", delete=False); tmp.close()
    await asyncio.to_thread(render_clip, tmp.name)
    return _start_job(tmp.name, None, mode, f"Sample clip ({mode}, {latency_ms} ms VLM)", latency_ms, workers)


@router.get("/ingest/{job_id}")
def ingest_status(job_id: str):
    job = state.jobs.get(job_id)
    if not job:
        raise HTTPException(404, "unknown job")
    return {**job.status_doc(), "dead_letters": _store().dead_letters(job_id)}


@router.get("/ingest/{job_id}/stream")
async def ingest_stream(job_id: str):
    job = state.jobs.get(job_id)
    if not job:
        raise HTTPException(404, "unknown job")

    async def gen():
        sent = 0
        while True:
            while sent < len(job.events):
                ev = job.events[sent]
                sent += 1
                yield f"data: {json.dumps(ev)}\n\n"
            if job.finished and sent >= len(job.events):
                break
            await asyncio.sleep(0.1)
    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
