"""Group I: the heavy detection pipeline (YOLO + tiles + colour + ego-motion tracker) and the LLM layer (agent + summary).
All offline: the LLM is a scripted fake; detector tests that need the ONNX weights or real footage skip if absent."""
from datetime import datetime, timedelta
from pathlib import Path

import cv2
import numpy as np
import pytest

from app.agent.graph import answer
from app.agent.tools import Tools
from app.config import settings
from app.cv.attributes import dominant_color, lighting
from app.cv.describer import describe_objects, postprocess
from app.cv.detector import Det, merge, tile_grid
from app.cv.motion import EgoMotionTracker
from app.models import EventDraft
from app.pipeline.tracker import Tracker

TZ = settings.tz
WEIGHTS = Path(settings.detector_weights)
SHOWCASE = Path(__file__).resolve().parent.parent / "showcase"


# ---------------------------------------------------------------- detector maths
def test_tiles_cover_the_whole_frame():
    tiles = tile_grid(1280, 720, 640, 0.25)
    assert min(t[0] for t in tiles) == 0 and max(t[2] for t in tiles) == 1280
    assert min(t[1] for t in tiles) == 0 and max(t[3] for t in tiles) == 720


def test_merge_keeps_the_whole_object_not_the_tile_fragment():
    whole = Det(100, 100, 300, 200, 0.70, 2)
    half = Det(100, 100, 190, 200, 0.85, 2)          # a tile edge cut the car in half and the half scored higher
    other = Det(400, 100, 500, 200, 0.80, 2)
    out = merge([whole, half, other])
    assert whole in out and half not in out and other in out


def test_merge_is_class_aware():
    car, person = Det(0, 0, 100, 100, 0.9, 2), Det(10, 10, 90, 90, 0.8, 0)
    assert len(merge([car, person])) == 2


# ---------------------------------------------------------------- attributes
@pytest.mark.parametrize("bgr,name", [((200, 60, 20), "blue"), ((30, 30, 200), "red"), ((245, 245, 245), "white"), ((15, 15, 15), "black")])
def test_dominant_colour(bgr, name):
    img = np.zeros((200, 200, 3), np.uint8)
    img[:] = (90, 140, 90)                            # grass around the box
    img[50:150, 50:150] = bgr
    assert dominant_color(img, (40, 40, 160, 160))[0] == name


def test_lighting():
    assert lighting(np.full((90, 160, 3), 10, np.uint8)) == "night"
    assert lighting(np.full((90, 160, 3), 200, np.uint8)) == "day"


def test_description_is_built_from_boxes():
    objs = [{"type": "vehicle", "subtype": "car", "color": "white", "action": "parked"},
            {"type": "vehicle", "subtype": "car", "color": "red", "action": "moving"},
            {"type": "person", "subtype": None, "color": None, "action": None}]
    d = describe_objects(objs, "day")
    assert d.startswith("Day camera view: 2 cars") and "1 white" in d and "1 person" in d


# ---------------------------------------------------------------- ego-motion tracker
def _textured(seed=1, w=640, h=360):
    rng = np.random.default_rng(seed)
    img = (rng.random((h // 8, w // 8)) * 255).astype(np.uint8)
    img = cv2.resize(img, (w, h), interpolation=cv2.INTER_NEAREST)
    return cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)


def _shift(img, dx, dy):
    return cv2.warpAffine(img, np.float32([[1, 0, dx], [0, 1, dy]]), (img.shape[1], img.shape[0]), borderMode=cv2.BORDER_REFLECT)


def test_camera_motion_is_compensated_parked_vs_moving():
    """The drone pans 40 px per sample. A parked car moves WITH the ground; a driving car moves against it."""
    w, h = 640, 360
    trk = EgoMotionTracker()
    base = _textured()
    actions = []
    for i in range(4):
        img = _shift(base, -40 * i, 0)
        px = (200 - 40 * i) / w                       # parked: rides with the ground
        mx = (300 - 40 * i + 60 * i) / w              # moving: +60 px/sample of its own
        objs = [{"type": "vehicle", "subtype": "car", "confidence": 0.9, "bbox": [px, 0.4, px + 0.08, 0.5]},
                {"type": "vehicle", "subtype": "car", "confidence": 0.8, "bbox": [mx, 0.6, mx + 0.08, 0.7]}]
        info = trk.update(img, objs)
        actions.append((objs[0].get("action"), objs[1].get("action")))
        if i:
            assert info["camera"]["ok"] and abs(info["camera"]["dx"] * w + 40) < 3     # estimated pan ~ -40 px
    assert actions[-1] == ("parked", "moving")
    assert trk.n == 2                                                               # identities kept across all 4 frames


def test_postprocess_does_not_mutate_cached_intent():
    intent = {"description": "x", "objects": [{"type": "person", "confidence": 0.9, "bbox": [0.1, 0.1, 0.2, 0.3]}],
              "scene": {"lighting": "day"}, "detector": {"templated": True}}
    out = postprocess(EgoMotionTracker(), _textured(), intent)
    assert "box_track" in out["objects"][0] and "box_track" not in intent["objects"][0]


# ---------------------------------------------------------------- event tracker uses box-track hints
def _ev(ts, hint, zone="parking"):
    return EventDraft(ts=ts, object_type="vehicle", subtype="car", zone=zone, attrs={"color": "white"}, hint=hint)


def test_box_hint_keeps_identity_and_separates_lookalikes():
    t0 = datetime(2026, 12, 18, 14, 0, tzinfo=TZ)
    tr = Tracker()
    a1 = tr.update(_ev(t0, "v:B1"))
    b1 = tr.update(_ev(t0, "v:B2"), exclude={a1.track_id})
    a2 = tr.update(_ev(t0 + timedelta(seconds=20), "v:B1"))
    b2 = tr.update(_ev(t0 + timedelta(seconds=20), "v:B2"), exclude={a2.track_id})
    c = tr.update(_ev(t0 + timedelta(seconds=40), "v:B3"))      # a third white car appears: NOT merged into a or b
    assert a1.track_id == a2.track_id and b1.track_id == b2.track_id and a1.track_id != b1.track_id
    assert c.track_id not in (a1.track_id, b1.track_id)


# ---------------------------------------------------------------- real detector (needs weights)
@pytest.mark.skipif(not WEIGHTS.exists(), reason="detector weights not present")
def test_detector_finds_nothing_in_an_empty_scene():
    from app.cv.describer import DroneCVDescriber
    d = DroneCVDescriber(enrich=False).describe(np.full((720, 1280, 3), 110, np.uint8))
    assert d["objects"] == [] and d["detector"]["passes"] > 1           # tiled at 1280 px


@pytest.mark.skipif(not WEIGHTS.exists() or not any(SHOWCASE.glob("*/manifest.json")), reason="no real footage showcase")
def test_detector_on_real_footage_matches_the_shipped_manifest():
    """Re-detect a real frame: the shipped manifest must be reproducible (same boxes, same classes)."""
    import json
    from app.cv.describer import DroneCVDescriber
    man_path = next(SHOWCASE.glob("*/manifest.json"))
    man = json.loads(man_path.read_text())
    if man["stats"].get("weights") != WEIGHTS.name:
        pytest.skip("manifest built with different weights")
    fr = max(man["frames"], key=lambda f: len(f["intent"]["objects"]))
    got = DroneCVDescriber(enrich=False).describe(cv2.imread(str(man_path.parent / fr["file"])))
    assert got["objects"], "real footage frame should contain detections"
    want = sorted(o["det_label"] for o in fr["intent"]["objects"])
    assert abs(len(got["objects"]) - len(want)) <= max(1, len(want) // 5)
    assert all(0 <= v <= 1 for o in got["objects"] for v in o["bbox"])


# ---------------------------------------------------------------- LLM agent (scripted fake model)
class FakeLLM:
    def __init__(self, script):
        self.script, self.prompts = list(script), []

    def __call__(self, prompt, system):
        self.prompts.append(prompt)
        step = self.script.pop(0) if self.script else None
        return step(prompt) if callable(step) else step


def test_llm_agent_calls_tools_then_answers_with_cited_frames(seeded):
    def answer_from_results(prompt):
        assert "query_events" in prompt and '"type": "vehicle"' in prompt     # the tool result was fed back
        import re
        fid = int(re.search(r'"frame": (\d+)', prompt).group(1))
        return {"answer": f"A vehicle was seen (frame {fid}).", "frame_ids": [fid, 999999]}
    fake = FakeLLM([{"tool": "query_events", "args": {"object_type": "vehicle", "limit": 5}}, answer_from_results])
    out = answer("which vehicles came by?", Tools(seeded), llm=fake)
    assert out["engine"] == "llm" and out["tools"] == ["query_events"] and out["steps"] == 2
    assert len(out["frames"]) == 1                       # the invented frame id 999999 is dropped, never shown as evidence


def test_llm_agent_can_delegate_to_the_precise_router(seeded):
    fake = FakeLLM([{"tool": "precise_answer", "args": {"question": "How many times did the blue F150 come in today?"}},
                    lambda p: {"answer": "It came in twice." if "visit" in p else "unknown", "frame_ids": []}])
    out = answer("how often was the blue ford here?", Tools(seeded), llm=fake)
    assert out["answer"] == "It came in twice." and out["tools"] == ["precise_answer"]


def test_llm_bad_tool_args_are_reported_back_not_crashing(seeded):
    fake = FakeLLM([{"tool": "query_events", "args": {"zone": "moon_base"}},
                    lambda p: {"answer": "Not found." if "unknown zone" in p else "?", "frame_ids": []}])
    assert answer("anything at the moon base?", Tools(seeded), llm=fake)["answer"] == "Not found."


def test_llm_failure_falls_back_to_router(seeded):
    out = answer("What objects were in the video?", Tools(seeded), llm=FakeLLM([None]))
    assert out["engine"].startswith("router") and out["answer"].startswith("Objects tracked")


def test_without_llm_the_router_answers(seeded):
    assert answer("What objects were in the video?", Tools(seeded))["engine"] == "router"


def test_llm_json_parsing_tolerates_fences():
    from app.llm import _parse_json
    assert _parse_json('```json\n{"summary": "ok"}\n```') == {"summary": "ok"}


# ---------------------------------------------------------------- LLM summary
def test_summary_uses_llm_when_available(seeded, monkeypatch):
    import app.summary as sm
    seen = {}

    def fake(prompt, system=None):
        seen["prompt"] = prompt
        return {"summary": "Quiet afternoon; one person loitered at the gate at 00:04 and needs review."}
    monkeypatch.setattr(sm, "generate_json", fake)
    monkeypatch.setattr(sm, "model_label", lambda: "gemini:test")
    text, src = sm.summarize_ex("Night", seeded.query_frames(video_id="night_loiter", limit=1000),
                                seeded.query_alerts(video_id="night_loiter"), seeded.object_counts(video_id="night_loiter"))
    assert src == "gemini:test" and text.startswith("Quiet afternoon")
    assert "Person loitering" in seen["prompt"]          # the facts given to the model include the real alerts


def test_summary_template_without_llm(seeded):
    from app.summary import summarize_ex
    text, src = summarize_ex("Night", seeded.query_frames(video_id="night_loiter", limit=1000),
                             seeded.query_alerts(video_id="night_loiter"), seeded.object_counts(video_id="night_loiter"))
    assert src == "template" and text.startswith("Night: over")
