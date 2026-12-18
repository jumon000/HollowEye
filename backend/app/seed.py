"""Builds the demo database: baseline from normal_day, then every scenario through the full pipeline."""
from __future__ import annotations
import logging
from pathlib import Path

from app.ingest.scene import save_scene
from app.ingest.text_sim import load_scenario
from app.pipeline import extractor
from app.pipeline.anomaly import AnomalyScorer
from app.pipeline.rules.engine import RuleEngine
from app.pipeline.rules.schema import load_rules
from app.pipeline.runner import Pipeline
from app.pipeline.tracker import local
from app.store import Store
from app.summary import summarize

BASE = Path(__file__).resolve().parent.parent
TITLES = {"normal_day": "Normal day patrol", "night_loiter": "Night: gate loiterer + backyard van",
          "repeat_vehicle": "Repeat visitor vehicle", "perimeter_breach": "Perimeter breach + gate crowd"}
ORDER = ["normal_day", "night_loiter", "repeat_vehicle", "perimeter_breach"]
log = logging.getLogger("seed")


def build_baseline(store: Store, scenario: str = "normal_day") -> int:
    n = 0
    for f in load_scenario(BASE / "scenarios" / f"{scenario}.txt"):
        for ev in extractor.extract(f):
            store.bump_baseline(ev.zone, local(ev.ts).hour, ev.object_type)
            n += 1
    store.commit()
    return n


def default_rules():
    return load_rules(str(BASE / "rules" / "default_rules.yaml"))


def seed(store: Store) -> dict:
    store.clear()
    build_baseline(store)
    rules = default_rules()
    for r in rules:
        store.save_rule(r.id, r.version, "active", r.model_dump(mode="json"), "default rule")
    all_metrics = {}
    for vid in ORDER:
        frames = load_scenario(BASE / "scenarios" / f"{vid}.txt")
        for f in frames:
            lt = local(f.ts)
            f.image_url = save_scene(f, lt.hour, lt.strftime("%H:%M"))
        store.upsert_video(vid, TITLES.get(vid, vid), source_url="text-sim scenario (scenarios/%s.txt)" % vid)
        pipe = Pipeline(RuleEngine(rules), store=store, anomaly=AnomalyScorer(store))
        pipe.run(frames)
        store.set_summary(vid, summarize(TITLES.get(vid, vid), store.query_frames(video_id=vid, limit=1000),
                                         store.query_alerts(video_id=vid), store.object_counts(video_id=vid)))
        all_metrics[vid] = pipe.metrics()
    store.commit()
    return all_metrics
