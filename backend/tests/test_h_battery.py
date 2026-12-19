"""Self-test battery: 40+ inputs chosen to break the system (odd phrasing, hostile strings, boundary times, bad API input).
Every case names the behaviour it protects.  Run:  pytest tests/test_h_battery.py -v"""
import time
import pytest
from fastapi.testclient import TestClient
from conftest import run, alerts_of


@pytest.fixture(scope="module")
def client():
    from app.main import app
    with TestClient(app) as c:
        for _ in range(120):
            if c.get("/api/health").json().get("ready"):
                break
            time.sleep(0.5)
        yield c


def ask(client, q):
    r = client.post("/api/chat", json={"message": q, "history": []})
    assert r.status_code == 200, r.text
    return r.json()


# ---------------------------------------------------------------- 1. follow-up questions (phrasing variety)  [17 cases]
QUESTIONS = [
    ("What objects were in the video?", ["people", "pickup"]),
    ("which objects did you see", ["people"]),
    ("list the things you detected", ["people"]),
    ("Show all truck events", ["truck event"]),
    ("SHOW ALL TRUCK EVENTS", ["truck event"]),
    ("show me every pickup", ["truck event"]),
    ("any people at the main gate?", ["person event", "main gate"]),
    ("Show blue vehicles", ["blue"]),
    ("How many times did the blue F150 come in today?", ["visit"]),
    ("how often did the grey Honda Civic come?", ["visit"]),
    ("What happened after midnight?", ["After midnight"]),
    ("anything suspicious in the garden?", ["white van"]),
    ("Why was the 00:04 alert raised?", ["loitering"]),
    ("why was the 3:10 alert raised", ["white van"]),
    ("Why was the 07:00 alert raised?", ["No alert"]),
    ("give me a summary of the patrols", ["Night: loiterer at the gate"]),
    ("how many alerts were critical?", ["6 critical alerts", "Person climbing"]),   # 3 scripted + 3 climbing alerts on the real fence clip
    ("how many alerts are there in total?", ["65 alerts"]),
    ("how many people did you see?", ["distinct person"]),
]


@pytest.mark.parametrize("q,expect", QUESTIONS, ids=[q[0][:40] for q in QUESTIONS])
def test_question_phrasing(client, q, expect):
    a = ask(client, q)["answer"]
    for e in expect:
        assert e.lower() in a.lower(), f"{q!r} -> {a!r}"


# ---------------------------------------------------------------- 2. hostile / degenerate chat input  [6 cases]
@pytest.mark.parametrize("q", ["", "   ", "x" * 6000, "'; DROP TABLE events; --", "🚚🚚🚚 trucks??", "<script>alert(1)</script>"],
                         ids=["empty", "blank", "6000-chars", "sql-injection", "emoji", "xss"])
def test_chat_never_crashes_and_data_survives(client, q):
    r = client.post("/api/chat", json={"message": q, "history": []})
    assert r.status_code == 200 and isinstance(r.json()["answer"], str) and r.json()["answer"]
    assert len(client.get("/api/events", params={"limit": 1000}).json()) >= 70     # table still intact


def test_nonsense_question_says_not_found_not_a_guess(client):
    a = ask(client, "show all unicorn events")["answer"]
    assert "not found" in a.lower() or "closest" in a.lower()


# ---------------------------------------------------------------- 3. pipeline: boundary + dynamic inputs  [11 cases]
def night(h, m, who="person standing at main gate"):
    return f"2026-12-17T{h:02d}:{m:02d}:00 | main_gate | {who}"


@pytest.mark.parametrize("h,m,fires", [(21, 59, False), (22, 0, True), (23, 59, True), (0, 0, True), (4, 59, True), (5, 0, False), (12, 0, False)],
                         ids=["21:59", "22:00", "23:59", "00:00", "04:59", "05:00", "12:00"])
def test_night_boundary(h, m, fires):
    _, res = run(night(h, m))
    assert bool(alerts_of(res, "night_person_gate")) is fires


def test_two_vehicles_same_frame_get_two_tracks():
    pipe, _ = run("2026-12-17T10:00:00 | parking | a blue Ford F150 and a red Toyota Camry parked in the parking lot")
    assert len({t.track_id for t in pipe.tracker.tracks.values()}) == 2


def test_count_words_expand_to_events():
    _, res = run("2026-12-17T01:00:00 | main_gate | three people standing at main gate")
    assert sum(len(r.events) for r in res) == 3


def test_uppercase_and_messy_whitespace_lines_parse():
    _, res = run("   2026-12-17T12:00:00   |  basement |   BLUE FORD F150 PARKED AT GARAGE  \r")
    assert res and res[0].events and res[0].events[0].attrs.get("model") == "F150"


def test_unknown_zone_and_bad_timestamp_are_skipped_not_fatal():
    _, res = run("2026-12-17T12:00:00 | moon_base | person walking", "not-a-time | basement | person walking",
                 "2026-12-17T12:05:00 | basement | blue Ford F150 parked")
    assert len(res) == 1


def test_empty_scene_makes_no_events():
    _, res = run("2026-12-17T12:00:00 | driveway | empty driveway, nothing visible")
    assert sum(len(r.events) for r in res) == 0


def test_same_frame_repeated_does_not_repeat_the_alert():
    _, res = run(*[night(1, 0) for _ in range(4)])
    assert len(alerts_of(res, "night_person_gate")) == 1


def test_truck_leaves_and_returns_hours_later_counts_two_visits():
    pipe, _ = run("2026-12-17T08:00:00 | basement | blue Ford F150 entering the basement", "2026-12-17T08:30:00 | basement | blue Ford F150 exiting the basement",
                  "2026-12-17T14:00:00 | basement | blue Ford F150 entering the basement")
    assert max(t.visits_today for t in pipe.tracker.tracks.values()) == 2


# ---------------------------------------------------------------- 4. rule lifecycle with odd English  [6 cases]
def compile_(client, text):
    r = client.post("/api/rules/compile", json={"text": text})
    assert r.status_code == 200, r.text
    return r.json()


def test_rule_compiles_from_plain_english(client):
    c = compile_(client, "Alert me if a person is in the utility at night")
    assert c.get("spec") and c["validation"]["valid"] is not False


def test_gibberish_rule_is_refused_gracefully(client):
    c = compile_(client, "blorp florp zzz")
    assert not (c.get("validation") or {}).get("valid") or c.get("error") or c.get("ok") is False


def test_rule_with_unknown_zone_is_rejected(client):
    c = compile_(client, "alert if a vehicle is on the moon base at night")
    assert not (c.get("validation") or {}).get("valid") or c.get("error")


def test_empty_rule_text_does_not_500(client):
    assert client.post("/api/rules/compile", json={"text": ""}).status_code in (200, 400, 422)


def test_activate_invalid_spec_is_422_not_crash(client):
    assert client.post("/api/rules/activate", json={"spec": {"id": "x"}, "source_text": "bad"}).status_code in (400, 422)


def test_disable_unknown_rule_is_404(client):
    assert client.post("/api/rules/does_not_exist/disable", json={}).status_code == 404


# ---------------------------------------------------------------- 5. API robustness  [9 cases]
@pytest.mark.parametrize("params", [{"limit": -5}, {"limit": 99999999}, {"limit": "abc"}, {"start": "garbage"}, {"zone": "nowhere"}, {"color": "plaid"}],
                         ids=["neg-limit", "huge-limit", "text-limit", "bad-date", "bad-zone", "bad-colour"])
def test_events_bad_params_never_500(client, params):
    assert client.get("/api/events", params=params).status_code < 500


def test_unknown_severity_returns_empty_list(client):
    assert client.get("/api/alerts", params={"severity": "banana"}).json() == []


def test_unknown_api_route_is_404_not_the_web_page(client):
    r = client.get("/api/definitely-not-a-route")
    assert r.status_code == 404 and "<html" not in r.text.lower()


def test_non_video_upload_fails_cleanly(client):
    r = client.post("/api/ingest/clip", files={"file": ("notes.txt", b"this is not a video", "text/plain")})
    assert r.status_code < 500
