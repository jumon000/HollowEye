"""Process-wide singletons (single worker prototype; see README for the multi-worker story)."""
from __future__ import annotations
import json
import logging
import tempfile
from datetime import datetime

from app.config import settings
from app.ingest.clip_pipeline import ingest_clip
from app.ingest.synth import render_clip
from app.ingest.vlm import MockVLM
from app.lifecycle import RuleManager
from app.ingest.jobs import JobManager
from app.fingerprint import seed_version
from app.seed import materialize_scenes, seed, TITLES
from app.store import make_store
from app.summary import refresh

log = logging.getLogger("state")


class State:
    def __init__(self) -> None:
        self.store = make_store()
        self.metrics: dict = {}
        self.ingest_stats: dict = {}
        self.showcase_stats: list = []
        self.jobs = JobManager()
        self.manager: RuleManager | None = None
        self.ready = False

    def boot(self) -> None:
        self.ready = False                      # a restart re-seeds: never report ready while the data is being rebuilt
        from app.showcase import load_all, materialize
        version = seed_version()
        if self.store.get_meta("seed_version") == version:          # same seed data: keep the database (and uploads) as they are
            materialize_scenes()
            materialize()
            saved = json.loads(self.store.get_meta("seed_stats") or "{}")
            self.metrics, self.ingest_stats, self.showcase_stats = saved.get("metrics", {}), saved.get("ingest", {}), saved.get("showcase", [])
            self.manager = RuleManager(self.store)
            self._synthetic_frames()
        else:
            self.metrics = seed(self.store)
            self.manager = RuleManager(self.store)
            self._synthetic_clip()
            self.showcase_stats = load_all(self.store, self.manager.active_rules())
            self.store.set_meta("seed_stats", json.dumps({"metrics": self.metrics, "ingest": self.ingest_stats, "showcase": self.showcase_stats}))
            self.store.set_meta("seed_version", version)
        self.ready = True

    def _synthetic_frames(self) -> None:
        """Rewrite the synthetic clip's JPGs (ephemeral disk) without inserting rows."""
        import cv2
        from app.ingest.clip_pipeline import STATIC
        from app.ingest.sampler import sample_frames
        with tempfile.TemporaryDirectory() as td:
            clip = render_clip(f"{td}/patrol.mp4")
            out = STATIC / "synthetic_patrol"
            out.mkdir(parents=True, exist_ok=True)
            for idx, img in sample_frames(clip, settings.sample_fps, settings.sample_max_width):
                cv2.imwrite(str(out / f"{idx}.jpg"), img, [cv2.IMWRITE_JPEG_QUALITY, 80])

    def _synthetic_clip(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            clip = render_clip(f"{td}/patrol.mp4")
            start = datetime.fromisoformat("2026-12-17T23:55:00").replace(tzinfo=settings.tz)
            plan = [("main_gate", 12), ("driveway", 10), ("basement", 2), ("parking", 12)]
            self.ingest_stats = ingest_clip(clip, "synthetic_patrol", plan, start, self.store, self.manager.active_rules(),
                                            title="Synthetic aerial patrol clip", live=True, vlm=MockVLM(), upload=False)
        vid = "synthetic_patrol"
        refresh(self.store, vid, TITLES.get(vid, "Synthetic aerial patrol clip"))


state = State()
