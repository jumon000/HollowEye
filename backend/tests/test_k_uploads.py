"""Group K: the user-facing upload paths (rules YAML, text frames) and the 4 real clips + 20 text inputs."""
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

INPUTS = Path(__file__).resolve().parents[2] / "inputs"


@pytest.fixture(scope="module")
def client():
    from app.main import app
    with TestClient(app) as c:
        for _ in range(200):
            if c.get("/api/health").json().get("ready"):
                break
            time.sleep(0.3)
        yield c


def test_upload_text_frames_runs_the_pipeline(client):
    f = (INPUTS / "text_frames" / "child_abduction_attempt.txt").read_bytes()
    r = client.post("/api/ingest/text", files={"file": ("abduction_copy.txt", f)}).json()
    assert r["frames"] == 7 and any(a["rule_id"] == "child_abduction" and a["severity"] == "critical" for a in r["alerts_fired"])
    assert any(v["video_id"] == r["video_id"] for v in client.get("/api/videos").json())        # replayable / searchable


def test_upload_text_rejects_garbage(client):
    assert client.post("/api/ingest/text", files={"file": ("x.txt", b"hello\nworld")}).status_code == 400


def test_upload_rules_activates_valid_and_reports_invalid(client):
    y = (b"- id: animal_in_lobby\n  on: {object_type: animal, zone: lobby}\n  when: [{field: dwell_seconds, op: '>=', value: 0}]\n"
         b"  severity: low\n  message: 'Animal in the {zone_h}, {time}.'\n- id: bad\n  on: {object_type: person, zone: moon_base}\n  message: x\n")
    r = client.post("/api/rules/upload", files={"file": ("r.yaml", y)}).json()
    assert r["uploaded"] == 2 and r["activated"] == 1
    assert any(x["rule_id"] == "animal_in_lobby" for x in client.get("/api/rules").json())
    assert client.post("/api/rules/upload", files={"file": ("r.yaml", b": : :")}).status_code == 400


def test_all_text_inputs_are_loaded(client):
    vids = {v["video_id"] for v in client.get("/api/videos").json()}
    assert {p.stem for p in (INPUTS / "text_frames").glob("*.txt")} <= vids


@pytest.mark.skipif(not any((Path(__file__).resolve().parents[1] / "showcase").glob("*/manifest.json")), reason="no real clips processed")
def test_real_clips_detect_and_alert(client):
    alerts = {a["video_id"]: a for a in client.get("/api/alerts", params={"include_info": False}).json()}
    frames = client.get("/api/frames", params={"video_id": "shop_street_rain", "limit": 50}).json()
    assert frames and sum(len(f["boxes"]) for f in frames) > 100            # a busy street: many real detections with boxes
    assert "gate_loiter_day" in alerts and "driveway_car_night" in alerts and "fence_climb_night" in alerts
    assert "shop_street_rain" not in alerts                                  # normal street traffic raises nothing
