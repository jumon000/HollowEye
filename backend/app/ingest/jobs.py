"""Ingest jobs: status, metrics and an SSE event log shared by the streaming and the sequential modes."""
from __future__ import annotations
from app.cv.boxes import frame_boxes
import statistics
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Optional

from app.config import settings
from app.pipeline.formatter import hhmm


class TooManyJobs(Exception):
    pass


@dataclass
class Metrics:
    sampled: int = 0
    kept: int = 0
    described: int = 0
    dead_lettered: int = 0
    skipped_gaps: int = 0
    cache_hits: int = 0
    in_flight: int = 0
    alerts: int = 0
    motion_dropped: int = 0
    ttfa_ms: Optional[int] = None
    total_ms: Optional[int] = None
    vlm_ms: list[int] = field(default_factory=list)


class Job:
    def __init__(self, video_id: str, mode: str, store=None) -> None:
        self.job_id, self.video_id, self.mode, self.store = uuid.uuid4().hex[:8], video_id, mode, store
        self.status = "queued"
        self.m = Metrics()
        self.events: list[dict] = []
        self.task: Any = None
        self.queue_depth: Callable[[], int] = lambda: 0
        self.t0 = time.monotonic()
        self.started_iso = datetime.now(timezone.utc).isoformat()
        self.finished_iso: Optional[str] = None
        self.error: Optional[str] = None

    def elapsed_ms(self) -> int:
        return int(1000 * (time.monotonic() - self.t0))

    def snapshot(self) -> dict:
        v = sorted(self.m.vlm_ms)
        p = lambda q: (v[min(len(v) - 1, int(q * len(v)))] if v else None)
        return {"sampled": self.m.sampled, "kept": self.m.kept, "queued": self.queue_depth(), "in_flight": self.m.in_flight,
                "described": self.m.described, "dead_lettered": self.m.dead_lettered, "cache_hits": self.m.cache_hits,
                "skipped_gaps": self.m.skipped_gaps, "alerts": self.m.alerts, "ttfa_ms": self.m.ttfa_ms, "elapsed_ms": self.elapsed_ms(),
                "p50_vlm_ms": int(statistics.median(v)) if v else None, "p95_vlm_ms": p(0.95)}

    def emit(self, type_: str, **payload) -> None:
        self.events.append({"type": type_, **payload})

    def progress(self) -> None:
        self.emit("progress", **self.snapshot())

    def first_alert_once(self, alerts) -> None:
        real = [a for a in alerts if not getattr(a, "is_info", False)]
        self.m.alerts += len(real)
        if real and self.m.ttfa_ms is None:
            self.m.ttfa_ms = self.elapsed_ms()
            self.emit("first_alert", ttfa_ms=self.m.ttfa_ms, message=real[0].message)

    def _persist(self) -> None:
        if self.store is not None:
            self.store.upsert_job(self.job_id, self.video_id, self.status, self.mode, self.started_iso, self.finished_iso, self.snapshot())
            self.store.commit()

    def start(self) -> None:
        self.status = "running"
        self._persist()

    def finish(self, stats: dict) -> None:
        self.m.total_ms = self.elapsed_ms()
        self.status, self.finished_iso = "done", datetime.now(timezone.utc).isoformat()
        self._persist()
        self.emit("done", **{**self.snapshot(), **stats, "total_ms": self.m.total_ms})

    def fail(self, error: str) -> None:
        self.status, self.error, self.finished_iso = "failed", error, datetime.now(timezone.utc).isoformat()
        self._persist()
        self.emit("failed", error=error)

    @property
    def finished(self) -> bool:
        return self.status in ("done", "failed")

    def status_doc(self) -> dict:
        return {"job_id": self.job_id, "video_id": self.video_id, "mode": self.mode, "status": self.status, "error": self.error, "metrics": self.snapshot()}


class JobManager:
    def __init__(self) -> None:
        self.jobs: dict[str, Job] = {}

    def active(self) -> int:
        return sum(1 for j in self.jobs.values() if not j.finished)

    def create(self, video_id: str, mode: str, store=None) -> Job:
        if self.active() >= settings.max_active_jobs:
            raise TooManyJobs(f"at most {settings.max_active_jobs} ingest jobs run at once")
        j = Job(video_id, mode, store)
        self.jobs[j.job_id] = j
        return j

    def get(self, job_id: str) -> Optional[Job]:
        return self.jobs.get(job_id)

    def summary(self) -> dict:
        done = [j for j in self.jobs.values() if j.status == "done"]
        ttfa = [j.m.ttfa_ms for j in done if j.m.ttfa_ms is not None]
        return {"jobs": len(self.jobs), "completed": len(done), "avg_ttfa_ms": int(sum(ttfa) / len(ttfa)) if ttfa else None,
                "dead_lettered": sum(j.m.dead_lettered for j in self.jobs.values())}


def frame_payload(frame, res, i: int, total: Optional[int], metrics: dict) -> dict:
    """Same shape as /replay/stream frame events, so the dashboard reuses its components."""
    return {"type": "frame", "i": i, "total": total, "time": hhmm(frame.ts), "frame": {
        "frame_id": frame.frame_id, "seq": frame.seq, "zone": frame.zone, "alt_m": frame.alt_m, "image_url": frame.image_url,
        "description": frame.description, "time": hhmm(frame.ts), "source": frame.source, "boxes": frame_boxes(frame.vlm_json)},
        "logs": res.logs if res else [],
        "alerts": [{"severity": a.severity, "message": a.message, "recommendation": a.recommendation, "reasoning": a.reasoning, "kind": a.kind,
                    "rule_id": a.rule_id, "zone": a.zone, "time": hhmm(a.ts), "is_info": a.is_info} for a in (res.alerts if res else [])],
        "metrics": metrics}
