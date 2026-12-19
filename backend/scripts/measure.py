"""HollowEye evaluation: the 7 measurements from the brief, in one script.

    cd backend
    python scripts/measure.py all                         # offline, in-process (SQLite or DATABASE_URL Postgres)
    python scripts/measure.py all --base https://<app>.onrender.com   # agent Q&A + speed against the deployed app
    python scripts/measure.py detection                   # 7.1 only (needs docs/eval/labels.json filled in)
    python scripts/measure.py prepare-labels              # 7.1 step 1: pick ~40 frames to label by hand

Writes docs/metrics/metrics.json and docs/metrics/METRICS.md (paste-ready tables for the README)."""
from __future__ import annotations
import argparse
import json
import statistics
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REPO = ROOT.parent
sys.path.insert(0, str(ROOT))
OUT = REPO / "docs" / "metrics"
EVAL = REPO / "docs" / "eval"
SHOWCASE = ROOT / "showcase"
TYPES = ["person", "vehicle", "animal", "package"]

AGENT_QA = [  # 10 questions with known answers from the bundled inputs. any_of: one must appear; all_of: every one must appear
    {"q": "What objects were in the video?", "all_of": ["vehicle"], "any_of": ["people", "persons"]},
    {"q": "How many times did the blue F150 come in today?", "any_of": ["2 visits"]},
    {"q": "How often did the grey Honda Civic come in?", "any_of": ["4 visits", "four times", "4 times"]},
    {"q": "Why was the 00:04 alert raised?", "any_of": ["loitering"]},
    {"q": "How many critical alerts were there?", "any_of": ["6 critical", "six critical"]},   # 3 scripted + 3 on the real fence clip
    {"q": "Was any child outside late at night?", "any_of": ["22:15"]},
    {"q": "Was there an attempted abduction? When?", "any_of": ["18:15"]},
    {"q": "Anything suspicious near the lobby?", "any_of": ["lobby"], "all_of": ["loiter"]},
    {"q": "Show all monkey events", "any_of": ["monkey"]},
    {"q": "Show all cow events", "any_of": ["not found", "no cow", "none", "no events"]},   # must not hallucinate
]


# ----------------------------------------------------------------------------------------------- helpers
def boot():
    from app.state import state
    state.boot()
    return state


def client(base: str | None):
    """requests-like client: the deployed app if --base, else the app in-process."""
    if base:
        import httpx
        return httpx.Client(base_url=base.rstrip("/"), timeout=180)
    from fastapi.testclient import TestClient
    from app.main import app
    c = TestClient(app)
    c.__enter__()
    for _ in range(400):
        if c.get("/api/health").json().get("ready"):
            break
        time.sleep(0.3)
    return c


def pct(a, b):
    return round(100.0 * a / b, 1) if b else None


# ----------------------------------------------------------------------------------------------- 7.1 detection
def prepare_labels(n_per_clip: int = 10) -> None:
    """Copy an even spread of real-clip frames to docs/eval/frames and write a labels template to fill in by hand."""
    import shutil
    (EVAL / "frames").mkdir(parents=True, exist_ok=True)
    labels = {}
    for man in sorted(SHOWCASE.glob("*/manifest.json")):
        m = json.loads(man.read_text(encoding="utf-8"))
        frames = m["frames"]
        step = max(1, len(frames) // n_per_clip)
        for f in frames[::step][:n_per_clip]:
            key = f"{m['video_id']}/{f['file']}"
            shutil.copyfile(man.parent / f["file"], EVAL / "frames" / key.replace("/", "__"))
            labels[key] = {t: None for t in TYPES}
    p = EVAL / "labels.json"
    if p.exists():
        old = json.loads(p.read_text(encoding="utf-8"))
        labels.update({k: v for k, v in old.items() if k in labels})
    p.write_text(json.dumps(labels, indent=1), encoding="utf-8")
    print(f"{len(labels)} frames in {EVAL/'frames'}; fill in the true count of each type per frame in {p}")


def detection(manifest_dir: Path = SHOWCASE) -> dict:
    """Count-based precision/recall per object type against hand labels (TP = min(predicted, true) per frame and type)."""
    p = EVAL / "labels.json"
    if not p.exists():
        return {"status": "no labels yet: run `prepare-labels`, then fill docs/eval/labels.json"}
    labels = {k: v for k, v in json.loads(p.read_text(encoding="utf-8")).items() if all(v.get(t) is not None for t in TYPES)}
    if not labels:
        return {"status": "labels.json has no completed frames"}
    pred: dict[str, Counter] = {}
    source = Counter()
    for man in sorted(manifest_dir.glob("*/manifest.json")):
        m = json.loads(man.read_text(encoding="utf-8"))
        for f in m["frames"]:
            c = Counter(o["type"] for o in f["intent"]["objects"] if not o.get("tentative"))
            pred[f"{m['video_id']}/{f['file']}"] = c
            source.update(o.get("source", "?") for o in f["intent"]["objects"])
    tp, fp, fn = Counter(), Counter(), Counter()
    for key, gt in labels.items():
        pc = pred.get(key, Counter())
        for t in TYPES:
            g, q = int(gt.get(t) or 0), int(pc.get(t, 0))
            tp[t] += min(g, q); fp[t] += max(0, q - g); fn[t] += max(0, g - q)
    rows = {t: {"tp": tp[t], "fp": fp[t], "fn": fn[t], "precision": pct(tp[t], tp[t] + fp[t]), "recall": pct(tp[t], tp[t] + fn[t])}
            for t in TYPES if tp[t] + fp[t] + fn[t]}
    T = {k: sum(r[k] for r in rows.values()) for k in ("tp", "fp", "fn")}
    return {"frames_labelled": len(labels), "detector": dict(source), "per_type": rows,
            "overall": {**T, "precision": pct(T["tp"], T["tp"] + T["fp"]), "recall": pct(T["tp"], T["tp"] + T["fn"])}}


# ----------------------------------------------------------------------------------------------- 7.2 alerts
def _expected(path: Path) -> set[tuple[str, str]]:
    for line in path.read_text(encoding="utf-8").splitlines()[:6]:
        if line.startswith("# expect:"):
            body = line.split(":", 1)[1].strip()
            return set() if body in ("", "none") else {tuple(x.strip().split("@")) for x in body.split(",")}
    return set()


def alert_correctness(state) -> dict:
    from app.seed import SCENARIOS
    from app.timeutil import hhmm
    import yaml
    rows, E, F, H = [], 0, 0, 0
    for p in sorted(SCENARIOS.glob("*.txt")):
        exp = _expected(p)
        fired = {(a["rule_id"] or a["kind"], hhmm(a["ts"])) for a in state.store.query_alerts(video_id=p.stem, limit=10000) if not a["is_info"]}
        hit, extra, miss = exp & fired, fired - exp, exp - fired
        E += len(exp); H += len(hit); F += len(extra)
        rows.append({"scenario": p.stem, "expected": len(exp), "fired_ok": len(hit), "missed": sorted(map("@".join, miss)),
                     "extra": sorted(map("@".join, extra))})
    clips = []
    cfg = REPO / "inputs" / "clips" / "clips.yaml"
    for c in (yaml.safe_load(cfg.read_text(encoding="utf-8")) or []) if cfg.exists() else []:
        if not (SHOWCASE / c["id"] / "manifest.json").exists():
            continue
        got = sorted({a["rule_id"] or a["kind"] for a in state.store.query_alerts(video_id=c["id"], limit=10000) if not a["is_info"]})
        want = sorted(c.get("expect_rules") or [])
        clips.append({"clip": c["id"], "expected_rules": want, "fired_rules": got, "ok": set(want) <= set(got) and set(got) <= set(want)})
    return {"text_scenarios": len(rows), "expected_alerts": E, "recall": pct(H, E), "false_positives": F,
            "precision": pct(H, H + F), "per_scenario": rows, "real_clips": clips}


# ----------------------------------------------------------------------------------------------- 7.3 memory
def memory() -> dict:
    import subprocess
    tests = ["tests/test_b_tracking.py", "tests/test_i_detection_ai.py::test_box_hint_keeps_identity_and_separates_lookalikes",
             "tests/test_i_detection_ai.py::test_camera_motion_is_compensated_parked_vs_moving", "tests/test_c_rules.py::test_loitering_after_5_min_and_not_at_4"]
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", *tests], cwd=ROOT, capture_output=True, text=True)
    summary = (r.stdout.strip().splitlines() or ["?"])[-1]
    # one object -> one track on real footage (known object counts per clip)
    known = {"gate_loiter_day": {"person": 1}, "driveway_car_night": {"person": 1, "vehicle": 1}}
    clips = {}
    from app.state import state
    for vid, want in known.items():
        ev = state.store.query_events(video_id=vid, limit=10000)
        got = {t: len({e["track_id"] for e in ev if e["object_type"] == t}) for t in want}
        clips[vid] = {"objects": want, "tracks": got, "one_track_each": got == want}
    return {"pytest": summary, "real_clip_track_ids": clips}


# ----------------------------------------------------------------------------------------------- 7.4 agent
def agent_qa(c) -> dict:
    rows, ok = [], 0
    for item in AGENT_QA:
        t0 = time.time()
        r = c.post("/api/chat", json={"message": item["q"], "history": []}).json()
        a = r.get("answer", "").lower()
        good = all(x.lower() in a for x in item.get("all_of", [])) and (not item.get("any_of") or any(x.lower() in a for x in item["any_of"]))
        ok += good
        rows.append({"q": item["q"], "correct": good, "engine": r.get("engine"), "ms": int(1000 * (time.time() - t0)), "answer": r.get("answer", "")[:220]})
    return {"correct": ok, "total": len(AGENT_QA), "engines": dict(Counter(x["engine"] for x in rows)), "per_question": rows}


# ----------------------------------------------------------------------------------------------- 7.5 speed
def _job(c, url, files=None, data=None) -> dict:
    r = c.post(url, files=files, data=data)
    r.raise_for_status()
    jid = r.json()["job_id"]
    for _ in range(1200):
        d = c.get(f"/api/ingest/{jid}").json()
        if d["status"] in ("done", "failed"):
            m = d["metrics"]
            return {"status": d["status"], "ttfa_s": round(m["ttfa_ms"] / 1000, 2) if m.get("ttfa_ms") is not None else None,
                    "total_s": round(m["elapsed_ms"] / 1000, 2), "p50_vlm_ms": m.get("p50_vlm_ms"), "p95_vlm_ms": m.get("p95_vlm_ms"),
                    "frames": m.get("described"), "alerts": m.get("alerts")}
        time.sleep(0.5)
    return {"status": "timeout"}


def speed(c) -> dict:
    out = {}
    for mode in ("sequential", "stream"):          # synthetic clip with a simulated 800 ms VLM call per frame
        out[f"sample_800ms_vlm_{mode}"] = _job(c, f"/api/ingest/sample?mode={mode}&latency_ms=800&workers=6")
    clip = REPO / "inputs" / "clips" / "gate_loiter_day.mp4"
    if clip.exists():                               # a real clip through the real describer (YOLO, + VLM if configured)
        for mode in ("sequential", "stream"):
            out[f"gate_clip_{mode}"] = _job(c, "/api/ingest/clip", files={"file": (clip.name, clip.read_bytes(), "video/mp4")},
                                            data={"mode": mode})
    return out


# ----------------------------------------------------------------------------------------------- 7.6 efficiency
def efficiency(c) -> dict:
    s = c.get("/api/stats").json()
    return {"dedup_vlm_calls_saved_pct": s["dedup"]["saved_pct"], "dedup_frames": s["dedup"],
            "avg_rules_checked_per_event": s["avg_rules_checked"], "total_rules": s["total_rules"],
            "rule_work_saved_pct": pct(s["total_rules"] - s["avg_rules_checked"], s["total_rules"]),
            "events_sent_to_llm_pct": round(100 * s["escalation_ratio"], 2), "llm_events": s["llm_events"], "pipeline_events": s["pipeline_events"],
            "backend": s["backend"]}


# ----------------------------------------------------------------------------------------------- 7.7 determinism
def determinism(state) -> dict:
    """Same frames -> same alerts, whichever way they are processed:
       live ingest (stored) == replay (fresh pipeline over stored frames) == backtest (each rule alone, sandboxed);
       streaming ingest == sequential ingest (the synthetic clip, parallel workers + reorder buffer vs one loop)."""
    from app.pipeline.anomaly import AnomalyScorer
    from app.pipeline.rules.backtest import backtest, frames_from_rows
    from app.pipeline.rules.engine import RuleEngine
    from app.pipeline.runner import Pipeline
    rules = state.manager.active_rules()
    vids = [v["video_id"] for v in state.store.videos()]
    replay_ok, backtest_ok, bad = 0, 0, []
    bt = defaultdict(set)
    for r in rules:
        for h in backtest(r, state.store)["hits"]:
            bt[h["video_id"]].add((r.id, h["ts"], h["track_id"]))
    for v in vids:
        stored = {(a["rule_id"] or a["kind"], a["message"], a["frame_id"]) for a in state.store.query_alerts(video_id=v, limit=10000)}
        pipe = Pipeline(RuleEngine(rules), store=None, anomaly=AnomalyScorer(state.store))
        rep = set()
        for res in pipe.run(frames_from_rows(state.store.frames_for_replay(v))):
            rep |= {(a.rule_id or a.kind, a.message, a.frame_id) for a in res.alerts}
        replay_ok += stored == rep
        from datetime import datetime
        stored_rule = {(a["rule_id"], datetime.fromisoformat(a["ts"]).isoformat(), a["track_id"])
                       for a in state.store.query_alerts(video_id=v, limit=10000) if a["rule_id"]}
        bt_v = {(r, datetime.fromisoformat(t).isoformat(), tr) for r, t, tr in bt[v]}
        backtest_ok += stored_rule == bt_v
        if stored != rep or stored_rule != bt_v:
            bad.append(v)
    stream = _stream_vs_sequential()
    return {"videos": len(vids), "replay_equals_live": replay_ok, "backtest_equals_live": backtest_ok, "mismatched_videos": bad,
            "streaming_equals_sequential": stream}


def _stream_vs_sequential() -> bool:
    import asyncio
    import tempfile
    from datetime import datetime
    from app.config import settings
    from app.ingest.clip_pipeline import ingest_clip, ingest_clip_stream
    from app.ingest.jobs import JobManager
    from app.ingest.synth import render_clip
    from app.ingest.vlm import MockVLM
    from app.seed import default_rules, seed
    from app.store import Store
    start = datetime.fromisoformat("2026-12-17T23:55:00").replace(tzinfo=settings.tz)
    plan = [("main_gate", 12), ("driveway", 10), ("basement", 2), ("parking", 12)]
    with tempfile.TemporaryDirectory() as td:
        clip = render_clip(f"{td}/c.mp4")
        a, b = Store(), Store()
        seed(a); seed(b)
        ingest_clip(clip, "eq", plan, start, a, default_rules(), vlm=MockVLM(), live=True)
        job = JobManager().create("eq", "stream", b)
        asyncio.run(ingest_clip_stream(clip, "eq", plan, start, b, default_rules(), job, vlm=MockVLM(), concurrency=4))
    sig = lambda s: sorted((x["message"], x["ts"]) for x in s.query_alerts(video_id="eq", limit=1000))
    return sig(a) == sig(b)


# ----------------------------------------------------------------------------------------------- report
def write(results: dict) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "metrics.json").write_text(json.dumps(results, indent=1, default=str), encoding="utf-8")
    L = ["# HollowEye measurements", "", f"_Generated {time.strftime('%Y-%m-%d %H:%M')} by `scripts/measure.py`._", ""]
    d = results.get("detection")
    if d and "per_type" in d:
        L += ["## 7.1 Detection quality (vs hand labels)", "", f"{d['frames_labelled']} labelled frames; detector output sources: {d['detector']}", "",
              "| Type | TP | FP | FN | Precision | Recall |", "|---|---|---|---|---|---|"]
        L += [f"| {t} | {r['tp']} | {r['fp']} | {r['fn']} | {r['precision']}% | {r['recall']}% |" for t, r in d["per_type"].items()]
        o = d["overall"]; L += [f"| **all** | {o['tp']} | {o['fp']} | {o['fn']} | **{o['precision']}%** | **{o['recall']}%** |", ""]
    elif d:
        L += ["## 7.1 Detection quality", "", d.get("status", ""), ""]
    a = results.get("alerts")
    if a:
        L += ["## 7.2 Alert correctness", "", f"{a['text_scenarios']} text scenarios, {a['expected_alerts']} expected alerts: "
              f"**recall {a['recall']}%**, **{a['false_positives']} extra alerts** (precision {a['precision']}%).", "",
              "| Scenario | Expected | Fired correctly | Missed | Extra |", "|---|---|---|---|---|"]
        L += [f"| {r['scenario']} | {r['expected']} | {r['fired_ok']} | {', '.join(r['missed']) or '-'} | {', '.join(r['extra']) or '-'} |" for r in a["per_scenario"]]
        if a["real_clips"]:
            L += ["", "| Real clip | Expected rules | Fired | OK |", "|---|---|---|---|"]
            L += [f"| {c['clip']} | {', '.join(c['expected_rules']) or 'none'} | {', '.join(c['fired_rules']) or 'none'} | {'✓' if c['ok'] else '✗'} |" for c in a["real_clips"]]
        L += [""]
    m = results.get("memory")
    if m:
        L += ["## 7.3 Memory correctness", "", f"Tracking tests: **{m['pytest']}**", "", "| Real clip | Objects | Track IDs | One ID each |", "|---|---|---|---|"]
        L += [f"| {k} | {v['objects']} | {v['tracks']} | {'✓' if v['one_track_each'] else '✗'} |" for k, v in m["real_clip_track_ids"].items()]
        L += [""]
    q = results.get("agent")
    if q:
        L += ["## 7.4 Agent Q&A", "", f"**{q['correct']}/{q['total']} correct** (engine: {q['engines']})", "", "| Question | Correct | Engine | Answer (start) |", "|---|---|---|---|"]
        L += [f"| {r['q']} | {'✓' if r['correct'] else '✗'} | {r['engine']} | {r['answer'][:110].replace('|', '/')} |" for r in q["per_question"]]
        L += [""]
    s = results.get("speed")
    if s:
        L += ["## 7.5 Speed", "", "| Run | Time to first alert | Total | p50 describer | p95 describer | Frames |", "|---|---|---|---|---|---|"]
        L += [f"| {k} | {v.get('ttfa_s')} s | {v.get('total_s')} s | {v.get('p50_vlm_ms')} ms | {v.get('p95_vlm_ms')} ms | {v.get('frames')} |" for k, v in s.items()]
        L += [""]
    e = results.get("efficiency")
    if e:
        L += ["## 7.6 Efficiency", "", f"- Vision calls saved by dedup: **{e['dedup_vlm_calls_saved_pct']}%** ({e['dedup_frames']['kept']}/{e['dedup_frames']['sampled']} frames described)",
              f"- Rules checked per event: **{e['avg_rules_checked_per_event']} of {e['total_rules']}** ({e['rule_work_saved_pct']}% less than checking every rule)",
              f"- Events sent to the LLM: **{e['events_sent_to_llm_pct']}%** ({e['llm_events']} of {e['pipeline_events']}; only events no rule covers)",
              f"- Storage backend: {e['backend']}", ""]
    t = results.get("determinism")
    if t:
        L += ["## 7.7 Determinism", "", f"- Replay == live: **{t['replay_equals_live']}/{t['videos']}** videos",
              f"- Backtest == live (rule alerts): **{t['backtest_equals_live']}/{t['videos']}** videos",
              f"- Streaming == sequential ingest: **{'yes' if t['streaming_equals_sequential'] else 'NO'}**",
              f"- Mismatches: {', '.join(t['mismatched_videos']) or 'none'}", ""]
    (OUT / "METRICS.md").write_text("\n".join(L), encoding="utf-8")
    print("\n".join(L))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("what", choices=["all", "detection", "alerts", "memory", "agent", "speed", "efficiency", "determinism", "prepare-labels"])
    ap.add_argument("--base", help="deployed app URL for agent / speed / efficiency (default: in-process)")
    ap.add_argument("--manifests", default=str(SHOWCASE), help="folder of processed clips for 7.1 (e.g. a YOLO-only vs YOLO+VLM run)")
    a = ap.parse_args()
    if a.what == "prepare-labels":
        prepare_labels(); return
    prev = OUT / "metrics.json"
    results = json.loads(prev.read_text(encoding="utf-8")) if prev.exists() else {}
    need_state = a.what in ("all", "alerts", "memory", "determinism")
    state = boot() if need_state else None
    c = client(a.base) if a.what in ("all", "agent", "speed", "efficiency") else None
    if a.what in ("all", "detection"):
        results["detection"] = detection(Path(a.manifests))
    if a.what in ("all", "alerts"):
        results["alerts"] = alert_correctness(state)
    if a.what in ("all", "memory"):
        results["memory"] = memory()
    if a.what in ("all", "agent"):
        results["agent"] = agent_qa(c)
    if a.what in ("all", "efficiency"):
        results["efficiency"] = efficiency(c)
    if a.what in ("all", "determinism"):
        results["determinism"] = determinism(state)
    if a.what in ("all", "speed"):
        results["speed"] = speed(c)
    write(results)


if __name__ == "__main__":
    main()
