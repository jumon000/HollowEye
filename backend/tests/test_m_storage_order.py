"""Group M: the two deployed bugs. (1) frame images must survive a restart (Supabase Storage), (2) logs and timestamps in order."""
import asyncio
import tempfile
import time
from datetime import datetime

import httpx
import pytest
from fastapi.testclient import TestClient

from app import media
from app.config import settings
from app.ingest import telemetry
from app.ingest.clip_pipeline import ingest_clip, ingest_clip_stream
from app.ingest.jobs import Job
from app.ingest.synth import render_clip
from app.ingest.vlm import MockVLM
from app.seed import default_rules
from app.store import Store

START = datetime.fromisoformat("2026-12-17T23:55:00").replace(tzinfo=settings.tz)


# ---------------------------------------------------------------- telemetry
def test_telemetry_past_the_plan_keeps_time_moving():
    tele = telemetry.generate([("main_gate", 3)], START, 20)
    recs = [telemetry.at(tele, i, 20) for i in range(8)]
    ts = [r["ts"] for r in recs]
    assert ts == sorted(ts) and len(set(ts)) == 8                     # before: frames 3..7 all shared frame 2's timestamp
    assert recs[7]["ts"] == START.replace() + (recs[1]["ts"] - recs[0]["ts"]) * 7
    assert {r["zone"] for r in recs[3:]} == {"main_gate"}


def test_even_plan_covers_the_whole_clip():
    plan = telemetry.even_plan(["main_gate", "driveway", "basement"], 121)
    assert sum(n for _, n in plan) == 121 and [z for z, _ in plan] == ["main_gate", "driveway", "basement"]
    assert max(n for _, n in plan) - min(n for _, n in plan) <= 1


def test_long_clip_frames_get_distinct_timestamps():
    d = tempfile.mkdtemp()
    clip = render_clip(f"{d}/c.mp4", seconds=20)
    store = Store()
    ingest_clip(clip, "long", [("main_gate", 5)], START, store, default_rules(), vlm=MockVLM(), live=False, upload=False)
    ts = [r["ts"] for r in store.query_frames(video_id="long", limit=100)]
    assert len(ts) > 5 and len(set(ts)) == len(ts)                      # plan has 5 frames, the clip has more


# ---------------------------------------------------------------- storage
@pytest.fixture
def supabase(monkeypatch):
    monkeypatch.setattr(settings, "supabase_url", "https://proj.supabase.co")
    monkeypatch.setattr(settings, "supabase_service_key", "sb_secret_test")
    monkeypatch.setattr(settings, "storage_bucket", "holloweye")
    monkeypatch.setattr(media.time, "sleep", lambda s: None)


def test_storage_off_without_credentials(monkeypatch):
    monkeypatch.setattr(settings, "supabase_url", "")
    assert not media.enabled() and media.upload_jpg("v", "0.jpg", b"x") is None


def test_upload_uses_apikey_header_for_new_keys(supabase):
    seen = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        return httpx.Response(200, json={"Key": "holloweye/v1/3.jpg"})

    url = media.upload_jpg("v1", "3.jpg", b"\xff\xd8jpg", client=httpx.Client(transport=httpx.MockTransport(handler)))
    assert url == "https://proj.supabase.co/storage/v1/object/public/holloweye/v1/3.jpg"
    r = seen[0]
    assert r.method == "POST" and r.url.path == "/storage/v1/object/holloweye/v1/3.jpg"
    assert r.headers["apikey"] == "sb_secret_test" and "authorization" not in r.headers      # sb_ keys are not JWTs
    assert r.headers["x-upsert"] == "true" and r.content == b"\xff\xd8jpg"


def test_legacy_jwt_key_also_sent_as_bearer(supabase, monkeypatch):
    monkeypatch.setattr(settings, "supabase_service_key", "eyJhbGciOi.legacy")
    assert media.auth_headers() == {"apikey": "eyJhbGciOi.legacy", "Authorization": "Bearer eyJhbGciOi.legacy"}


def test_upload_failures_fall_back(supabase):
    calls = []

    def handler(req):
        calls.append(1)
        return httpx.Response(503 if len(calls) < 3 else 200)

    assert media.upload_jpg("v", "0.jpg", b"x", client=httpx.Client(transport=httpx.MockTransport(handler))) is not None   # retried 5xx
    calls.clear()
    deny = httpx.Client(transport=httpx.MockTransport(lambda r: (calls.append(1), httpx.Response(403, text="bad key"))[1]))
    assert media.upload_jpg("v", "0.jpg", b"x", client=deny) is None and len(calls) == 1      # 4xx: no pointless retries


def _fake_upload(monkeypatch):
    uploaded = []

    def fake(video_id, name, local_path):
        uploaded.append((video_id, name, open(local_path, "rb").read()[:2]))
        return media.public_url(media.object_path(video_id, name))

    monkeypatch.setattr(media, "upload_file", fake)
    return uploaded


def test_stream_ingest_points_frames_at_storage(supabase, monkeypatch):
    uploaded = _fake_upload(monkeypatch)
    d = tempfile.mkdtemp()
    clip = render_clip(f"{d}/c.mp4", seconds=12)
    store = Store()
    job = Job("st", "stream", store)
    asyncio.run(ingest_clip_stream(clip, "st", [("main_gate", 12)], START, store, default_rules(), job, vlm=MockVLM()))
    rows = store.query_frames(video_id="st", limit=100)
    assert rows and len(uploaded) == len(rows) and all(b == b"\xff\xd8" for _, _, b in uploaded)    # real JPEG bytes
    assert all(r["image_url"] == f"https://proj.supabase.co/storage/v1/object/public/holloweye/st/{r['seq']}.jpg" for r in rows)


def test_sequential_ingest_points_frames_at_storage(supabase, monkeypatch):
    _fake_upload(monkeypatch)
    d = tempfile.mkdtemp()
    clip = render_clip(f"{d}/c.mp4", seconds=12)
    store = Store()
    ingest_clip(clip, "sq", [("main_gate", 12)], START, store, default_rules(), vlm=MockVLM(), live=True)
    rows = store.query_frames(video_id="sq", limit=100)
    assert rows and all(r["image_url"].startswith("https://proj.supabase.co/storage/v1/object/public/holloweye/sq/") for r in rows)


def test_failed_upload_keeps_local_frame(supabase, monkeypatch):
    monkeypatch.setattr(media, "upload_file", lambda *a: None)
    d = tempfile.mkdtemp()
    clip = render_clip(f"{d}/c.mp4", seconds=12)
    store = Store()
    ingest_clip(clip, "lf", [("main_gate", 12)], START, store, default_rules(), vlm=MockVLM(), live=True)
    assert all(r["image_url"].startswith("/static/frames/lf/") for r in store.query_frames(video_id="lf", limit=100))


# ---------------------------------------------------------------- logs
@pytest.fixture(scope="module")
def client():
    from app.main import app
    with TestClient(app) as c:
        for _ in range(200):
            if c.get("/api/health").json().get("ready"):
                break
            time.sleep(0.3)
        yield c


def test_logs_are_in_time_order_across_patrols(client):
    rows = client.get("/api/logs", params={"limit": 1000}).json()
    assert len({r["video_id"] for r in rows}) > 1
    keys = [(datetime.fromisoformat(r["local_ts"]), r["event_id"]) for r in rows]
    assert keys == sorted(keys)                                         # before: grouped by patrol name, times jumped back
    assert all(r["date"] and r["time"] for r in rows)


def test_logs_limit_keeps_the_newest(client):
    every = client.get("/api/logs", params={"limit": 1000}).json()
    few = client.get("/api/logs", params={"limit": 20}).json()
    assert len(few) == 20 and [r["event_id"] for r in few] == [r["event_id"] for r in every[-20:]]   # before: the OLDEST 20
