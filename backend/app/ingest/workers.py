"""Stateless VLM workers: JPG -> intent JSON, cached by perceptual hash, retried with backoff, dead-lettered on failure."""
from __future__ import annotations
import asyncio
import json
import logging
import time
from pathlib import Path
from typing import Optional

import cv2

from app.config import settings
from app.ingest.messages import FrameRef, IntentMsg
from app.ingest.vlm import VLMError

log = logging.getLogger("worker")
CACHE_DIR = Path(".cache/intents")


class IntentCache:
    """phash -> intent JSON. In-memory always; optionally mirrored to disk so a restart does not pay for the same frame twice."""

    def __init__(self, disk: bool = False) -> None:
        self.mem: dict[str, dict] = {}
        self.disk = disk

    def get(self, key: str) -> Optional[dict]:
        if key in self.mem:
            return self.mem[key]
        f = CACHE_DIR / f"{key}.json"
        if self.disk and f.exists():
            self.mem[key] = json.loads(f.read_text())
            return self.mem[key]
        return None

    def put(self, key: str, intent: dict) -> None:
        self.mem[key] = intent
        if self.disk:
            CACHE_DIR.mkdir(parents=True, exist_ok=True)
            (CACHE_DIR / f"{key}.json").write_text(json.dumps(intent))


async def describe_with_retry(vlm, ref: FrameRef) -> dict:
    """Up to `vlm_max_retries` attempts with exponential backoff; raises VLMError when all fail."""
    last: Optional[Exception] = None
    for attempt in range(max(1, settings.vlm_max_retries)):
        try:
            img = await asyncio.to_thread(cv2.imread, ref.jpg_path)
            if img is None:
                raise VLMError(f"cannot read {ref.jpg_path}")
            return await asyncio.to_thread(vlm.describe, img, ref.phash)
        except Exception as e:                                    # noqa: BLE001 - any describer failure is retried
            last = e
            await asyncio.sleep(settings.vlm_backoff_s * (2 ** attempt))
    raise VLMError(str(last))


async def vlm_worker(frames_q, intents_q, job, vlm, cache: IntentCache, store=None) -> None:
    while (ref := await frames_q.get()) is not None:
        t0 = time.monotonic()
        job.m.in_flight += 1
        try:
            hit = cache.get(ref.phash)
            if hit is not None:
                job.m.cache_hits += 1
                msg = IntentMsg(ref.job_id, ref.video_id, ref.seq, ref, hit, vlm_ms=0, cached=True)
            else:
                intent = await describe_with_retry(vlm, ref)
                cache.put(ref.phash, intent)
                ms = int(1000 * (time.monotonic() - t0))
                job.m.vlm_ms.append(ms)
                msg = IntentMsg(ref.job_id, ref.video_id, ref.seq, ref, intent, vlm_ms=ms)
        except VLMError as e:                                     # dead-letter: keep the frame, never stall the stream
            log.warning("dead-letter seq %d: %s", ref.seq, e)
            if store is not None:
                store.insert_dead_letter(ref.job_id, ref.seq, ref.jpg_path, str(e))
            job.m.dead_lettered += 1
            msg = IntentMsg(ref.job_id, ref.video_id, ref.seq, ref, None, error=str(e))
        finally:
            job.m.in_flight -= 1
        await intents_q.put(msg)                                  # ALWAYS emit so the reorder buffer never waits on this seq
        await frames_q.ack(ref)
