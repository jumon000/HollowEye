"""Streaming ingest (STREAMING_INGEST.md section 9). No network: a FakeVLM with random latency, injectable failures and a call counter."""
import asyncio
import logging
import random
import tempfile
import threading
import time
from datetime import datetime
from types import SimpleNamespace

import pytest

from app.config import settings
from app.ingest import clip_pipeline
from app.ingest.clip_pipeline import ingest_clip, ingest_clip_stream
from app.ingest.dedup import Deduper
from app.ingest.jobs import Job
from app.ingest.reorder import ReorderBuffer
from app.ingest.sampler import sample_frames
from app.ingest.synth import render_clip
from app.ingest.vlm import MockVLM, VLMError
from app.ingest.workers import IntentCache
from app.pipeline.anomaly import AnomalyScorer
from app.pipeline.rules.backtest import frames_from_rows
from app.pipeline.rules.engine import RuleEngine
from app.pipeline.runner import Pipeline
from app.seed import default_rules
from app.store import Store

PLAN = [("main_gate", 12), ("driveway", 10), ("basement", 2), ("parking", 12)]
START = datetime.fromisoformat("2026-12-17T23:55:00").replace(tzinfo=settings.tz)


@pytest.fixture(scope="module")
def clip():
    d = tempfile.mkdtemp()
    return render_clip(f"{d}/patrol.mp4")


@pytest.fixture(autouse=True)
def fast_retries(monkeypatch):
    monkeypatch.setattr(settings, "vlm_backoff_s", 0.01)
    monkeypatch.setattr(settings, "vlm_max_retries", 2)


class FakeVLM:
    """Delegates to MockVLM (real answers) but adds random latency, can fail chosen frames (by phash) and counts calls."""
    name = "fake"

    def __init__(self, latency=(0.05, 0.3), fail=(), seed=1):
        self.latency, self.fail, self.calls, self.rng, self.inner, self.lock = latency, set(fail), 0, random.Random(seed), MockVLM(), threading.Lock()

    def describe(self, img, key):
        with self.lock:
            self.calls += 1
            delay = self.rng.uniform(*self.latency)
        time.sleep(delay)
        if key in self.fail:
            raise VLMError("injected failure")
        return self.inner.describe(img, key)


def hashes(clip):
    """phash of every KEPT frame in order (what the decoder will produce)."""
    d, out = Deduper(settings.phash_threshold), []
    for _, img in sample_frames(clip, settings.sample_fps):
        keep, h = d.keep_hash(img)
        if keep:
            out.append(h)
    return out


def run_stream(clip, vlm, vid="s1", store=None, workers=6, cache=None, queue_max=None, timeout=None):
    store = store or Store()
    job = Job(vid, "stream", store)
    stats = asyncio.run(ingest_clip_stream(clip, vid, PLAN, START, store, default_rules(), job, vlm=vlm, concurrency=workers,
                                           cache=cache, queue_max=queue_max, reorder_timeout_s=timeout))
    return store, job, stats


def alert_msgs(store, vid):
    return sorted(a["message"] for a in store.query_alerts(video_id=vid, limit=1000))


# 1
def test_reorder_buffer_out_of_order_results():
    buf, order = ReorderBuffer(timeout_s=5), []
    for seq in (3, 1, 0, 2):
        buf.add(SimpleNamespace(seq=seq))
        order += [m.seq for m in buf.pop_ready()]
    assert order == [0, 1, 2, 3]


# 2
def test_tracker_sees_strict_time_order(clip, monkeypatch):
    seen = []
    orig = Pipeline.process_frame
    monkeypatch.setattr(Pipeline, "process_frame", lambda self, f: (seen.append(f.ts), orig(self, f))[1])
    run_stream(clip, FakeVLM(latency=(0.01, 0.4)), workers=8)
    assert len(seen) > 5 and seen == sorted(seen)


# 3
def test_dead_letter_does_not_stall(clip):
    hs = hashes(clip)
    store, job, stats = run_stream(clip, FakeVLM(fail={hs[2]}), vid="dl")
    assert stats["dead_lettered"] == 1 and stats["described"] == len(hs)          # every later frame was still processed
    assert len(store.dead_letters(job.job_id)) == 1
    assert len(store.query_frames(video_id="dl", limit=1000)) == len(hs)


# 4
def test_reorder_timeout_skips_missing(caplog):
    now = [0.0]
    buf = ReorderBuffer(timeout_s=1.0, clock=lambda: now[0])
    buf.add(SimpleNamespace(seq=1)); buf.add(SimpleNamespace(seq=2))
    assert buf.pop_ready() == []                                                  # seq 0 still missing, not yet timed out
    now[0] = 2.0
    with caplog.at_level(logging.WARNING):
        got = [m.seq for m in buf.pop_ready()]
    assert got == [1, 2] and buf.skipped == 1 and "never arrived" in caplog.text


# 5
def test_backpressure_bounded_queue(clip, monkeypatch):
    from app.queue import AsyncioQueue
    peak = [0]
    orig_put = AsyncioQueue.put

    async def put(self, item):
        await orig_put(self, item)
        if self.q.maxsize:
            peak[0] = max(peak[0], self.q.qsize())
    monkeypatch.setattr(AsyncioQueue, "put", put)
    _, job, stats = run_stream(clip, FakeVLM(latency=(0.1, 0.15)), workers=2, queue_max=3)
    assert 0 < peak[0] <= 3 and stats["described"] == stats["kept"]


# 6
def test_worker_retry_uses_cache(clip):
    cache, vlm = IntentCache(), FakeVLM(latency=(0.0, 0.01))
    run_stream(clip, vlm, vid="c1", cache=cache)
    first = vlm.calls
    assert first > 0
    _, _, stats = run_stream(clip, vlm, vid="c2", cache=cache)
    assert vlm.calls == first and stats["cache_hits"] == stats["described"]       # second run paid for nothing


# 7
def test_parallel_faster_than_sequential(clip):
    t = {}
    for n in (1, 6):
        t0 = time.monotonic()
        run_stream(clip, FakeVLM(latency=(0.3, 0.3)), vid=f"p{n}", workers=n)   # decode alone takes ~1 s, so use a realistic model delay
        t[n] = time.monotonic() - t0
    assert t[6] <= 0.4 * t[1], t


# 8
def test_streaming_equals_replay(clip):
    store, _, _ = run_stream(clip, FakeVLM(), vid="eq")
    rows = store.frames_for_replay("eq")
    pipe = Pipeline(RuleEngine(default_rules()), store=None, anomaly=AnomalyScorer(store))
    replay = sorted(a.message for f in sorted(frames_from_rows(rows), key=lambda f: f.ts) for a in pipe.process_frame(f).alerts)
    assert alert_msgs(store, "eq") == replay and replay
    seq_store = Store()                                                            # and equals the sequential baseline
    ingest_clip(clip, "eq", PLAN, START, seq_store, default_rules(), vlm=MockVLM(), live=True)
    assert alert_msgs(seq_store, "eq") == replay
    assert [r["description"] for r in store.frames_for_replay("eq")] == [r["description"] for r in seq_store.frames_for_replay("eq")]


# 9
def test_ttfa_recorded(clip):
    _, job, stats = run_stream(clip, FakeVLM(), vid="tt")
    kinds = [e["type"] for e in job.events]
    assert "first_alert" in kinds and kinds.index("first_alert") < kinds.index("done")
    fa = next(e for e in job.events if e["type"] == "first_alert")
    assert fa["ttfa_ms"] == job.m.ttfa_ms and 0 <= job.m.ttfa_ms <= job.m.total_ms


# 10
def test_jobs_isolated(clip):
    async def both():
        store = Store()
        jobs = [Job(v, "stream", store) for v in ("iso_a", "iso_b")]
        await asyncio.gather(*[ingest_clip_stream(clip, j.video_id, PLAN, START, store, default_rules(), j, vlm=FakeVLM(seed=i), concurrency=4)
                               for i, j in enumerate(jobs)])
        return store
    store = asyncio.run(both())
    a, b = alert_msgs(store, "iso_a"), alert_msgs(store, "iso_b")
    assert a == b and a                                                            # cooldowns were not shared (b would be empty otherwise)
    tracks = lambda v: {e["track_id"] for e in store.query_events(video_id=v, limit=1000)}
    assert tracks("iso_a") == tracks("iso_b") and "PER-001" in tracks("iso_a")     # each job numbered its own tracks from 001
