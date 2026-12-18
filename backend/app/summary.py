from __future__ import annotations
from app.llm import generate_json


def summarize(title: str, frames: list[dict], alerts: list[dict], counts: list[dict]) -> str:
    """One sentence. LLM if configured, else a deterministic template."""
    data = generate_json("Write ONE sentence summarising this drone patrol for a property owner. Facts: "
                         f"title={title}; descriptions={[f['description'] for f in frames[:40]]}; alerts={[a['message'] for a in alerts]}. "
                         'Reply JSON: {"summary": "..."}')
    if data and data.get("summary"):
        return data["summary"]
    types: dict[str, int] = {}
    for c in counts:
        types[c["object_type"]] = types.get(c["object_type"], 0) + c["tracks"]
    seen = ", ".join(f"{n} {t}{'s' if n != 1 else ''}" for t, n in sorted(types.items(), key=lambda kv: -kv[1])) or "no objects"
    sev = {}
    for a in alerts:
        if not a.get("is_info"):
            sev[a["severity"]] = sev.get(a["severity"], 0) + 1
    if not frames:
        return f"{title}: no frames."
    top = max(alerts, key=lambda a: ["low", "medium", "high", "critical"].index(a["severity"]), default=None)
    tail = (f" Most serious: {top['message']}" if top else " No alerts were raised.")
    sevtxt = ", ".join(f"{n} {s}" for s, n in sev.items())
    return f"{title}: {len(frames)} frames, {seen} tracked; {sum(sev.values())} alert(s){' (' + sevtxt + ')' if sevtxt else ''}.{tail}"
