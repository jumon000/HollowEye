import os
from datetime import datetime
from app.config import settings
from app.ingest import telemetry
from app.ingest.clip_pipeline import ingest_clip
from app.ingest.dedup import Deduper
from app.ingest.embed import cosine, embed
from app.ingest.sampler import sample_frames
from app.ingest.synth import render_clip
from app.ingest.vlm import MockVLM
from app.seed import default_rules
from app.store import Store


def test_telemetry_deterministic_and_crosses_midnight():
    start = datetime.fromisoformat("2026-12-17T23:55:00").replace(tzinfo=settings.tz)
    a = telemetry.generate([("main_gate", 5), ("basement", 5)], start, 120)
    assert a == telemetry.generate([("main_gate", 5), ("basement", 5)], start, 120)
    assert a[0]["zone"] == "main_gate" and a[-1]["zone"] == "basement" and a[-1]["ts"].day == 18


def test_dedup_and_clip_pipeline(tmp_path):
    clip = render_clip(str(tmp_path / "c.mp4"), seconds=20)
    samples = list(sample_frames(clip, 1.0))
    assert len(samples) == 20
    d = Deduper(6)
    kept = [d.keep(img) for _, img in samples]
    assert 0 < sum(kept) < len(samples)                       # static stretches are dropped
    store = Store()
    start = datetime.fromisoformat("2026-12-17T23:55:00").replace(tzinfo=settings.tz)
    stats = ingest_clip(clip, "t1", [("main_gate", 10), ("driveway", 10)], start, store, default_rules(), vlm=MockVLM(), live=True)
    assert stats["vlm_calls"] == stats["kept"] < stats["sampled"] and stats["vlm_calls_saved_pct"] > 0
    rows = store.query_frames(video_id="t1")
    assert len(rows) == stats["kept"] and all(r["image_url"].startswith("/static/frames/t1/") for r in rows)
    assert any("person" in r["description"] for r in rows)


def test_mock_vlm_json_shape(tmp_path):
    clip = render_clip(str(tmp_path / "c.mp4"), seconds=12)
    img = [i for _, i in sample_frames(clip, 1.0)][10]
    d = MockVLM().describe(img)
    assert set(d) == {"description", "objects", "scene"} and d["objects"]


def test_embedding_ranks_synonyms():
    q = embed("show the truck")
    assert cosine(q, embed("blue pickup parked at the basement")) > cosine(q, embed("cat walking in the garden"))
