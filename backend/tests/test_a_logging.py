from conftest import run
from app.pipeline.formatter import log_line


def test_truck_logged_correctly():
    pipe, res = run("2026-12-17T12:00:00 | basement | blue Ford F150 at basement")
    ev = res[0].events[0]
    assert (ev.object_type, ev.subtype, ev.zone) == ("vehicle", "pickup", "basement")
    assert ev.attrs == {"color": "blue", "make": "Ford", "model": "F150"}
    assert log_line(ev) == "Blue Ford F150 spotted at basement, 12:00."


def test_empty_frame_no_events():
    pipe, res = run("2026-12-17T12:00:00 | basement | nothing happening, area clear")
    assert res[0].events == [] and res[0].alerts == []


def test_person_log_line():
    _, res = run("2026-12-17T12:00:00 | main_gate | person standing at main gate")
    assert res[0].logs == ["Person spotted at main gate, 12:00."]
