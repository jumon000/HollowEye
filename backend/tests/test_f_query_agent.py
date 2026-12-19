import time
import pytest
from fastapi.testclient import TestClient
from app.agent.graph import answer
from app.agent.tools import Tools


@pytest.fixture(scope="module")
def client():
    from app.main import app
    with TestClient(app) as c:
        for _ in range(120):
            if c.get("/api/health").json().get("ready"):
                break
            time.sleep(0.5)
        yield c


def test_show_all_truck_events(client):
    ev = client.get("/api/events", params={"object_type": "vehicle", "subtype": "pickup", "limit": 500}).json()
    assert ev and all(e["subtype"] in ("pickup", "truck") for e in ev)     # text frames say pickup, YOLO says truck
    assert [e["ts"] for e in ev] == sorted(e["ts"] for e in ev)       # time order


def test_query_by_time_range(client):
    ev = client.get("/api/events", params={"start": "2026-12-17T10:00:00+05:30", "end": "2026-12-17T12:05:00+05:30", "zone": "basement"}).json()
    assert ev and all("10:00" <= e["time"] <= "12:05" and e["zone"] == "basement" for e in ev)


def test_attribute_query_uses_index(client):
    plans = {p["query"]: p["plan"] for p in client.get("/api/explain").json()}
    assert any("events_color_idx" in x for x in plans["anything blue"])
    assert any("events_track_ts_idx" in x for x in plans["history of one track"])
    assert any("events_type_ts_idx" in x for x in plans["all truck events"])


def test_semantic_search(client):
    hits = client.get("/api/search", params={"q": "suspicious white van garden"}).json()
    assert hits and "van" in hits[0]["description"]


def test_stats_shape(client):
    s = client.get("/api/stats").json()
    assert s["total_rules"] == 15 and s["avg_rules_checked"] < s["total_rules"] and s["vlm_calls_saved_pct"] > 0


QUESTIONS = [
    ("What objects were in the video?", "Objects tracked"),
    ("Show all truck events", "truck event"),
    ("What happened after midnight?", "After midnight"),
    ("How many times did the blue F150 come in today?", "2 visits on 2026-12-17 (10:00, 12:00)"),
    ("Anything suspicious near the lobby?", "Person loitering at lobby, 22:48."),   # the tailgater scenario
    ("Show all cow events", "Not found"),
    ("Why was the 00:04 alert raised?", "Person loitering at main gate, 00:04."),
]


@pytest.mark.parametrize("q,needle", QUESTIONS)
def test_agent_questions(client, q, needle):
    from app.state import state
    out = answer(q, Tools(state.store))
    assert needle in out["answer"], out["answer"]
    if "Not found" not in out["answer"]:
        assert out["frames"], "answers must cite frames"


def test_agent_says_not_found_instead_of_guessing(client):
    from app.state import state
    assert "Not found" in answer("Show all deer events", Tools(state.store))["answer"]


def test_replay_stream_matches_stored_alerts(client):
    with client.stream("GET", "/api/replay/stream", params={"video_id": "night_loiter", "speed": 0}) as r:
        import json
        msgs = [json.loads(l[6:]) for l in r.iter_lines() if l.startswith("data: ")]
    live = [a["message"] for m in msgs if m["type"] == "frame" for a in m["alerts"]]
    stored = [a["message"] for a in client.get("/api/alerts", params={"video_id": "night_loiter"}).json()]
    assert live == stored and "Person loitering at main gate, 00:04." in live


def test_rule_endpoints_end_to_end(client):
    import json
    c = client.post("/api/rules/compile", json={"text": "Alert if any vehicle is in the garden at night"}).json()
    assert c["validation"]["valid"] and c["spec"]["on"] == {"object_type": "vehicle", "zone": "garden"}
    bt = client.post("/api/rules/backtest", json={"spec": c["spec"]}).json()
    assert bt["count"] >= 1 and any("white van" in h["description"] for h in bt["hits"])
    assert client.post("/api/rules/activate", json={"spec": c["spec"], "source_text": "t"}).status_code == 200
    assert any(r["rule_id"] == c["spec"]["id"] for r in client.get("/api/rules").json())
    with client.stream("GET", "/api/replay/stream", params={"video_id": "night_loiter", "speed": 0}) as r:   # replay fires the new rule
        msgs = [json.loads(l[6:]) for l in r.iter_lines() if l.startswith("data: ")]
    assert any("custom rule" in a["message"] for m in msgs if m["type"] == "frame" for a in m["alerts"])
    assert client.post(f"/api/rules/{c['spec']['id']}/disable").status_code == 200


def test_spec_example_is_flagged_as_duplicate_of_default_rule(client):
    c = client.post("/api/rules/compile", json={"text": "Alert if any vehicle stays near the driveway for more than 20 minutes at night"}).json()
    assert not c["validation"]["valid"] and any("duplicate of active rule 'vehicle_night_dwell'" in e for e in c["validation"]["errors"])


def test_summaries_count_only_their_own_video(client):
    s = {x["video_id"]: x["summary"] for x in client.get("/api/summary").json()}
    assert "1 person, 1 vehicle" in s["night_loiter"] or "1 vehicle, 1 person" in s["night_loiter"]
    assert "no alerts were raised" in s["normal_day"]


def test_logs_endpoint_returns_owner_readable_lines(client):
    rows = client.get("/api/logs", params={"video_id": "repeat_vehicle"}).json()
    assert rows and all(r["line"].endswith(".") and " spotted at " in r["line"] for r in rows)
    assert any(r["line"] == "Grey Honda Civic spotted at driveway, 14:45." for r in rows)


def test_every_text_frame_has_a_scene_image(client):
    frames = client.get("/api/frames", params={"video_id": "night_loiter"}).json()
    assert frames and all(f["image_url"] for f in frames)
    assert client.get(frames[0]["image_url"]).status_code == 200
