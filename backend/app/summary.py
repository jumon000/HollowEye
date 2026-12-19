from __future__ import annotations
from collections import Counter

from app.llm import generate_json, model_label
from app.timeutil import hhmm

SYSTEM = ("You write the one-sentence briefing a property owner reads first. Use ONLY the facts given. Mention the most "
          "important alert with its time, what was seen, and whether anything needs action. <= 40 words, no lists, no hedging.")


def facts(title: str, frames: list[dict], alerts: list[dict], counts: list[dict]) -> dict:
    """Compact, factual digest of one patrol: what the LLM sees (never the raw DB)."""
    objs = Counter()
    for c in counts:
        objs[" ".join(x for x in [c.get("color"), c.get("subtype") or c["object_type"]] if x)] += c["tracks"]
    real = [a for a in alerts if not a.get("is_info")]
    det = next((f["vlm_json"].get("detector", {}).get("model") for f in frames if isinstance(f.get("vlm_json"), dict)
                and f["vlm_json"].get("detector")), None)
    return {"title": title, "frames": len(frames),
            "time_range": f"{hhmm(frames[0]['ts'])}-{hhmm(frames[-1]['ts'])}" if frames else None,
            "detector": det or "text simulation",
            "distinct_objects": dict(objs.most_common(10)),
            "alerts": [f"{hhmm(a['ts'])} [{a['severity']}] {a['message']}" for a in real[:12]],
            "sample_descriptions": [f["description"] for f in frames[:: max(1, len(frames) // 8)]][:8]}


def summarize_ex(title: str, frames: list[dict], alerts: list[dict], counts: list[dict]) -> tuple[str, str]:
    """(summary, source). LLM if configured, else a deterministic template."""
    if frames:
        data = generate_json("Facts about this patrol (JSON):\n" + str(facts(title, frames, alerts, counts)) +
                             '\nReply JSON: {"summary": "<one sentence>"}', system=SYSTEM)
        if data and data.get("summary"):
            return str(data["summary"]).strip(), model_label()
    return template(title, frames, alerts, counts), "template"


def summarize(title: str, frames: list[dict], alerts: list[dict], counts: list[dict]) -> str:
    return summarize_ex(title, frames, alerts, counts)[0]


def template(title: str, frames: list[dict], alerts: list[dict], counts: list[dict]) -> str:
    types: dict[str, int] = {}
    for c in counts:
        types[c["object_type"]] = types.get(c["object_type"], 0) + c["tracks"]
    seen = ", ".join(f"{n} {('people' if t == 'person' else t + 's') if n != 1 else t}" for t, n in sorted(types.items(), key=lambda kv: -kv[1])) or "no objects"
    sev = {}
    for a in alerts:
        if not a.get("is_info"):
            sev[a["severity"]] = sev.get(a["severity"], 0) + 1
    if not frames:
        return f"{title}: no frames."
    top = max(alerts, key=lambda a: ["low", "medium", "high", "critical"].index(a["severity"]), default=None)
    sevtxt = ", ".join(f"{n} {s}" for s, n in sev.items())
    if not top:
        return f"{title}: over {len(frames)} frames the drone tracked {seen} and no alerts were raised."
    return (f"{title}: over {len(frames)} frames the drone tracked {seen} and raised {sum(sev.values())} alert{'s' if sum(sev.values()) != 1 else ''}"
            f" ({sevtxt}), the most serious being \u201c{top['message'].rstrip('.')}\u201d.")


def refresh(store, video_id: str, title: str | None = None) -> str:
    """Recompute and store one video's summary (LLM or template) from what is in the index."""
    if title is None:
        title = next((v["title"] for v in store.videos() if v["video_id"] == video_id), video_id)
    text, src = summarize_ex(title, store.query_frames(video_id=video_id, limit=1000), store.query_alerts(video_id=video_id),
                             store.object_counts(video_id=video_id))
    store.set_summary(video_id, text, src)
    return text
