"""Builds the demo database: baseline from normal_day, then every scenario through the full pipeline."""
from __future__ import annotations
import logging
from pathlib import Path

from app.ingest.embed import warm
from app.ingest.scene import save_scene
from app.ingest.text_sim import load_scenario
from app.pipeline import extractor
from app.pipeline.anomaly import AnomalyScorer
from app.pipeline.rules.engine import RuleEngine
from app.pipeline.rules.schema import load_rules
from app.pipeline.runner import Pipeline
from app.pipeline.tracker import local
from app.store import Store
from app.summary import refresh

BASE = Path(__file__).resolve().parent.parent
INPUTS = BASE.parent / "inputs"                       # repo-level inputs/: text_frames, rules, telemetry, footage
SCENARIOS = INPUTS / "text_frames"
RULES_FILE = INPUTS / "rules" / "default_rules.yaml"
CORE = ["normal_day", "night_loiter", "repeat_vehicle", "perimeter_breach"]


def _title(path: Path) -> str:
    for line in path.read_text(encoding="utf-8").splitlines()[:3]:
        if line.lower().startswith("# title:"):
            return line.split(":", 1)[1].strip()
    return path.stem.replace("_", " ").capitalize()


def scenario_order() -> list[str]:
    """The four core scenarios first (the tests are written against them), then every other .txt in inputs/text_frames."""
    extra = sorted(p.stem for p in SCENARIOS.glob("*.txt") if p.stem not in CORE)
    return [c for c in CORE if (SCENARIOS / f"{c}.txt").exists()] + extra


TITLES = {p.stem: _title(p) for p in SCENARIOS.glob("*.txt")}
ORDER = scenario_order()
log = logging.getLogger("seed")


def build_baseline(store: Store, scenario: str = "normal_day") -> int:
    n = 0
    for f in load_scenario(SCENARIOS / f"{scenario}.txt"):
        for ev in extractor.extract(f):
            store.bump_baseline(ev.zone, local(ev.ts).hour, ev.object_type)
            n += 1
    store.commit()
    return n


def default_rules():
    return load_rules(str(RULES_FILE))


def seed(store: Store) -> dict:
    store.clear()
    build_baseline(store)
    rules = default_rules()
    for r in rules:
        store.save_rule(r.id, r.version, "active", r.model_dump(mode="json"), "default rule")
    all_metrics = {}
    warm([f.description for vid in ORDER for f in load_scenario(SCENARIOS / f"{vid}.txt")])
    for vid in ORDER:
        frames = load_scenario(SCENARIOS / f"{vid}.txt")
        for f in frames:
            lt = local(f.ts)
            f.image_url = save_scene(f, lt.hour, lt.strftime("%H:%M"))
        store.upsert_video(vid, TITLES.get(vid, vid), source_url="text-sim scenario (inputs/text_frames/%s.txt)" % vid)
        pipe = Pipeline(RuleEngine(rules), store=store, anomaly=AnomalyScorer(store))
        pipe.run(frames)
        refresh(store, vid, TITLES.get(vid, vid))
        all_metrics[vid] = pipe.metrics()
    store.commit()
    return all_metrics


def materialize_scenes() -> None:
    """Re-draw the text-frame pictures (the disk is ephemeral) without touching the database."""
    for vid in ORDER:
        for f in load_scenario(SCENARIOS / f"{vid}.txt"):
            lt = local(f.ts)
            save_scene(f, lt.hour, lt.strftime("%H:%M"))
