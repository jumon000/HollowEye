"""clip.mp4 -> sample -> phash dedup -> telemetry -> VLM -> embed -> save JPG -> frames row -> (live) pipeline.
Two orchestrators: `ingest_clip` (sequential, the baseline) and `ingest_clip_stream` (parallel VLM workers + ordered consumer)."""
from __future__ import annotations
import asyncio
import json
import logging
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Callable, Optional

import cv2

from app.config import settings
from app import media
from app.ingest import telemetry
from app.ingest.dedup import Deduper
from app.ingest.sampler import sample_frames
from app.ingest.vlm import VLMError, get_vlm, image_key
from app.cv.describer import postprocess
from app.cv.motion import EgoMotionTracker
from app.models import Frame
from app.pipeline.anomaly import AnomalyScorer
from app.pipeline.rules.engine import RuleEngine
from app.pipeline.runner import Pipeline

log = logging.getLogger("clip")
STATIC = Path(__file__).resolve().parent.parent.parent / "static" / "frames"


def ingest_clip(path: str, video_id: str, patrol_plan: list[tuple[str, int]], start_ts: datetime, store, rules,
                vlm=None, live: bool = True, step_s: int = 20, progress: Optional[Callable[[dict], None]] = None,
                title: str = "", on_frame: Optional[Callable] = None, upload: bool = True) -> dict:
    """upload=False for clips that are rebuilt from the repo at every boot (the synthetic demo clip): no storage needed."""
    vlm = vlm or get_vlm()
    cb = progress or (lambda d: None)
    dedup = Deduper(settings.phash_threshold)
    samples = list(sample_frames(path, settings.sample_fps, settings.sample_max_width))
    motion = EgoMotionTracker()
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
        t = telemetry.at(tele, idx, step_s)
        t0 = time.time()
        try:
            data = vlm.describe(img, image_key(img))
        except VLMError:
            data = {"description": "", "objects": [], "scene": {"lighting": "night", "notable": None}}
        latencies.append(time.time() - t0)
        data = postprocess(motion, img, data)
        described += 1
        jpg = out_dir / f"{idx}.jpg"
        cv2.imwrite(str(jpg), img, [cv2.IMWRITE_JPEG_QUALITY, 80])
        image_url = (media.upload_file(video_id, f"{idx}.jpg", str(jpg)) if upload else None) or f"/static/frames/{video_id}/{idx}.jpg"
        frame = Frame(video_id=video_id, seq=idx, ts=t["ts"], zone=t["zone"], lat=t["lat"], lon=t["lon"], alt_m=t["alt_m"],
                      image_url=image_url, description=data.get("description") or "No description",
                      vlm_json=data, source="video")
        if pipe is not None:
            res = pipe.process_frame(frame)
            n_alerts += len(res.alerts)
            if on_frame is not None:
                on_frame(frame, res, pipe.metrics())
        else:
            store.insert_frame(frame)
            store.commit()
        cb({"stage": "described", "sampled": len(samples), "kept": kept, "described": described, "alerts": n_alerts})
    if pipe is not None:
        pipe.flush()
    stats = {"video_id": video_id, "sampled": len(samples), "kept": kept, "skipped": dedup.skipped, "vlm_calls": described,
             "vlm_calls_saved_pct": round(100 * dedup.skipped / max(len(samples), 1), 1),
             "avg_vlm_latency_ms": round(1000 * sum(latencies) / max(len(latencies), 1), 1), "alerts": n_alerts, "describer": vlm.name,
             "latencies_ms": [int(1000 * x) for x in latencies]}
    cb({"stage": "done", **stats})
    return stats


def make_tracking_stream(vlm, session_id: str):
    """MOT stream for real-video describers; None (with a logged reason) when tracking is off or unavailable."""
    det = getattr(getattr(vlm, "inner", vlm), "detect_objects", None)
    if not settings.tracking_enabled or det is None:
        return None
    try:
        from app.pipeline.mot import make_tracker
        from app.pipeline.mot.stream import TrackingStream
        return TrackingStream(det, make_tracker(session_id=session_id))
    except Exception:                                      # noqa: BLE001 - tracking must never stop the VLM/index path
        log.exception("tracking unavailable")
        return None


# ------------------------------------------------------------------ streaming orchestrator
async def ingest_clip_stream(path: str, video_id: str, patrol_plan: list[tuple[str, int]], start_ts: datetime, store, rules, job,
                             vlm=None, live: bool = True, cache=None, step_s: int = 20, title: str = "",
                             concurrency: Optional[int] = None, queue_max: Optional[int] = None,
                             reorder_timeout_s: Optional[float] = None) -> dict:
    """decoder -> bounded frames queue -> N stateless VLM workers -> intents queue -> ONE ordered consumer -> Pipeline.process_frame.
    The slow, stateless step (VLM) runs in parallel; the stateful step (tracker + rules) stays single-threaded and in strict seq order."""
    from app.ingest.jobs import frame_payload
    from app.ingest.messages import EndOfStream, FrameRef
    from app.ingest.reorder import ReorderBuffer
    from app.ingest.side_tasks import SideTasks, embed_and_update, upload_and_update
    from app.ingest.workers import IntentCache, vlm_worker
    from app.ingest.dedup import MotionGate
    from app.queue import make_queue

    vlm = vlm or get_vlm()
    cache = cache if cache is not None else IntentCache()
    n = concurrency or settings.vlm_concurrency
    frames_q = make_queue("frames", queue_max or settings.frames_queue_max)
    intents_q = make_queue("intents", 0)
    job.queue_depth = frames_q.qsize
    side = SideTasks()
    tele = telemetry.generate(patrol_plan, start_ts, step_s)
    store.upsert_video(video_id, title or video_id, source_url=f"uploaded clip ({vlm.name} describer, streaming)")
    out_dir = STATIC / video_id
    out_dir.mkdir(parents=True, exist_ok=True)
    pipe = Pipeline(RuleEngine(rules), store=store, anomaly=AnomalyScorer(store)) if live else None   # one tracker + engine PER JOB
    motion = EgoMotionTracker()                                       # stateful -> lives with the ordered consumer
    job.start()

    async def decoder() -> None:
        dedup, gate = Deduper(settings.phash_threshold), MotionGate(settings.motion_threshold)
        mot = make_tracking_stream(vlm, job.job_id)
        every = max(1, round(settings.tracking_fps / settings.sample_fps)) if mot else 1    # tracking frames per kept-candidate frame
        gen = sample_frames(path, settings.sample_fps * every, settings.sample_max_width)
        seq, n_track = 0, -1
        while True:
            item = await asyncio.to_thread(next, gen, None)
            if item is None:
                break
            fine_idx, img = item
            n_track += 1
            if mot is not None:                            # every consecutive frame, in order, no dedup
                try:
                    await asyncio.to_thread(mot.feed, img, start_ts + timedelta(seconds=n_track / (settings.sample_fps * every)))
                except Exception:                          # noqa: BLE001 - a tracking gap, not a failed job
                    log.exception("tracking gap at frame %s", n_track)
            if fine_idx % every:
                continue
            raw_idx = fine_idx // every
            job.m.sampled += 1
            keep, ph = dedup.keep_hash(img)
            if not keep or not gate.moved(img):
                job.m.motion_dropped = gate.dropped
                continue
            t = telemetry.at(tele, raw_idx, step_s)
            jpg = out_dir / f"{raw_idx}.jpg"
            await asyncio.to_thread(cv2.imwrite, str(jpg), img, [cv2.IMWRITE_JPEG_QUALITY, 80])
            await frames_q.put(FrameRef(job.job_id, video_id, seq, raw_idx, str(jpg), ph, t["ts"], t["zone"], t["lat"], t["lon"], t["alt_m"], tracks=mot.take() if mot else None))
            seq += 1
            job.m.kept = seq
        for _ in range(n):
            await frames_q.put(None)                      # one stop signal per worker
        await intents_q.put(EndOfStream(job.job_id, seq))

    async def consumer() -> None:
        buf = ReorderBuffer(timeout_s=reorder_timeout_s if reorder_timeout_s is not None else settings.reorder_timeout_s)
        i = 0
        while not buf.done:
            msg = await intents_q.get_with_timeout(max(0.05, buf.time_until_timeout()))
            if isinstance(msg, EndOfStream):
                buf.set_total(msg.total)
            elif msg is not None:
                buf.add(msg)
            for ready in buf.pop_ready():                 # strictly increasing seq; timed-out gaps are skipped with a warning
                ref, d = ready.frame_ref, (ready.intent or {"description": "", "objects": [], "scene": {"lighting": "night", "notable": None}})
                if ref.tracks is not None and ready.intent is not None:
                    from app.pipeline.mot.stream import merge_tracks
                    d = merge_tracks(json.loads(json.dumps(d)), ref.tracks)
                elif any(o.get("bbox") for o in d.get("objects") or []):
                    d = postprocess(motion, await asyncio.to_thread(cv2.imread, ref.jpg_path), d)
                frame = Frame(video_id=video_id, seq=ref.raw_idx, ts=ref.ts, zone=ref.zone, lat=ref.lat, lon=ref.lon, alt_m=ref.alt_m,
                              image_url=f"/static/frames/{video_id}/{ref.raw_idx}.jpg",
                              description=d.get("description") or ("(description unavailable)" if ready.error else "No description"),
                              vlm_json=d, source="video")
                frame.frame_id = store.insert_frame_partial(frame)
                side.spawn(embed_and_update(store, frame.frame_id, frame.description))
                if media.enabled():
                    side.spawn(upload_and_update(store, frame.frame_id, video_id, f"{ref.raw_idx}.jpg", ref.jpg_path))
                res = await asyncio.to_thread(pipe.process_frame, frame) if pipe is not None else None
                if res is None:
                    store.commit()
                else:
                    job.first_alert_once(res.alerts)
                job.m.described += 1
                job.emit("frame", **frame_payload(frame, res, i, None, {**job.snapshot(), **(pipe.metrics() if pipe else {})}))
                job.progress()
                i += 1
        job.m.skipped_gaps = buf.skipped
        if pipe is not None:
            await asyncio.to_thread(pipe.flush)

    tasks = [asyncio.create_task(decoder()), asyncio.create_task(consumer())] + \
            [asyncio.create_task(vlm_worker(frames_q, intents_q, job, vlm, cache, store)) for _ in range(n)]
    try:
        await asyncio.gather(*tasks)
        await side.drain()
        store.commit()
    except BaseException:
        for t in tasks:
            t.cancel()
        raise
    m = job.m
    stats = {"video_id": video_id, "sampled": m.sampled, "kept": m.kept, "described": m.described, "vlm_calls": m.described - m.cache_hits - m.dead_lettered,
             "dead_lettered": m.dead_lettered, "cache_hits": m.cache_hits, "vlm_calls_saved_pct": round(100 * (m.sampled - m.kept) / max(m.sampled, 1), 1),
             "alerts": m.alerts, "describer": vlm.name, "mode": "stream", "workers": n}
    from app.summary import refresh
    await asyncio.to_thread(refresh, store, video_id)
    job.finish(stats)
    return stats


def run_sequential_job(path: str, video_id: str, patrol_plan, start_ts, store, rules, job, vlm=None, title: str = "", step_s: int = 20) -> dict:
    """The baseline, wrapped as a job so the dashboard can compare it with the streaming mode (runs in a worker thread)."""
    from app.ingest.jobs import frame_payload
    job.start()
    i = [0]

    def on_frame(frame, res, pm):
        job.first_alert_once(res.alerts)
        job.m.described += 1
        job.emit("frame", **frame_payload(frame, res, i[0], None, {**job.snapshot(), **pm}))
        i[0] += 1

    def progress(d):
        job.m.sampled = d.get("sampled", job.m.sampled)
        job.m.kept = d.get("kept", job.m.kept)
        job.progress()

    stats = ingest_clip(path, video_id, patrol_plan, start_ts, store, rules, vlm=vlm, live=True, progress=progress, title=title,
                        on_frame=on_frame, step_s=step_s)
    job.m.vlm_ms = list(stats.pop("latencies_ms", []))           # so sequential reports p50/p95 like streaming
    stats["mode"] = "sequential"
    from app.summary import refresh
    refresh(store, video_id)
    job.finish(stats)
    return stats
