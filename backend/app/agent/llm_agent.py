"""LLM analyst: a small tool-calling loop over the SAME typed query tools the router uses.

The model never sees SQL or the raw database. Each step it returns either
    {"tool": "<name>", "args": {...}}                       -> we run the typed tool, append a compact result, loop
    {"answer": "...", "frame_ids": [..]}                    -> done; cited frames are attached as evidence
Provider-agnostic JSON protocol (works with Gemini and any OpenAI-compatible model) instead of vendor function-calling,
so the loop is identical across providers and testable offline with a fake LLM. Returns None on any failure, and the
caller falls back to the deterministic router."""
from __future__ import annotations
import json
import logging
from typing import Callable, Optional

from app.config import settings
from app.cv.boxes import event_box
from app.timeutil import hhmm, to_local
from app.zones import OBJECT_TYPES, ZONES, zone_h

log = logging.getLogger("agent")

TOOL_DOCS = """Tools (call ONE per step):
- query_events(object_type?, subtype?, zone?, color?, video_id?, start?, end?, limit?)  detections, oldest first
- query_alerts(severity?, rule?, video_id?, start?, end?)      alerts raised by rules / anomaly layer: counts per rule over ALL
                                                                 matches, then the most severe ones (rule names are in by_rule)
- object_counts(video_id?)                                       distinct tracked objects per type/subtype/colour
- track_history(track_id)                                        every sighting of one tracked object (dwell, path)
- semantic_search(text, k?)                                      frames whose description is closest to the text
- list_videos()                                                  patrols/clips with time range, frame and alert counts
- precise_answer(question)                                       deterministic analyst for visit counting ("how many times did X
                                                                 come in"), alert explanations ("why was the 00:04 alert raised")
Arguments: object_type in {types}; zone in {zones}; severity in [low, medium, high, critical];
start/end are property-local "YYYY-MM-DDTHH:MM". Omit an argument rather than guessing it."""

SYSTEM = """You are HollowEye, the security analyst for a drone that patrols one property. You answer the owner's questions
ONLY from tool results. Rules: never invent objects, times or frames; if the tools return nothing relevant, say it was not
found. Times are property-local HH:MM. Cite evidence as (frame N). Be concise: 1-4 sentences, plain English, and add a short
recommendation when the question is about risk. Reply with JSON only, either {{"tool": ..., "args": {{...}}}} or
{{"answer": "...", "frame_ids": [int, ...]}}.
{tools}"""


def _compact_event(e: dict) -> dict:
    a = e.get("attrs") or {}
    return {k: v for k, v in {"frame": e.get("frame_id"), "time": hhmm(e["ts"]), "date": to_local(e["ts"]).date().isoformat(),
                              "video": e.get("video_id"), "track": e.get("track_id"), "object": e.get("subtype") or e.get("object_type"),
                              "type": e.get("object_type"), "color": a.get("color"), "make": a.get("make"), "model": a.get("model"),
                              "zone": e.get("zone"), "action": e.get("action")}.items() if v}


def _compact_alert(a: dict) -> dict:
    return {k: v for k, v in {"frame": a.get("frame_id"), "time": hhmm(a["ts"]), "video": a.get("video_id"), "severity": a.get("severity"),
                              "message": a.get("message"), "rule": a.get("rule_id") or a.get("kind"), "track": a.get("track_id"),
                              "recommendation": a.get("recommendation"), "info_only": bool(a.get("is_info"))}.items() if v not in (None, "")}


class LLMAgent:
    def __init__(self, tools, llm: Optional[Callable[[str, str], Optional[dict]]] = None, router: Optional[Callable] = None,
                 max_steps: Optional[int] = None) -> None:
        from app.llm import generate_json
        self.tools = tools
        self.llm = llm or (lambda prompt, system: generate_json(prompt, system=system))
        self.router = router
        self.max_steps = max_steps or settings.agent_max_steps
        self.seen_rows: dict[int, dict] = {}        # frame_id -> a row usable as evidence

    # ------------------------------------------------------------------ tools
    def _remember(self, rows: list[dict]) -> None:
        for r in rows:
            if r.get("frame_id") is not None:
                self.seen_rows.setdefault(int(r["frame_id"]), r)

    def run_tool(self, name: str, args: dict) -> object:
        s = self.tools.store
        args = {k: v for k, v in (args or {}).items() if v not in (None, "", [])}
        lim = max(1, min(int(args.pop("limit", 40) or 40), 60))
        if name == "query_events":
            color = args.pop("color", None)
            if args.get("object_type") not in (None, *OBJECT_TYPES):
                args.pop("object_type")
            if args.get("zone") not in (None, *ZONES):
                return {"error": f"unknown zone; use one of {ZONES}"}
            rows = s.query_events(attrs={"color": str(color).lower()} if color else None, limit=lim,
                                  **{k: args[k] for k in ("object_type", "subtype", "zone", "start", "end", "video_id") if k in args})
            self._remember(rows)
            return {"count": len(rows), "events": [_compact_event(e) for e in rows]}
        if name == "query_alerts":
            rows = s.query_alerts(limit=2000, **{k: args[k] for k in ("severity", "start", "end", "video_id") if k in args})
            if args.get("rule"):
                want = str(args["rule"]).lower()
                rows = [a for a in rows if want in str(a.get("rule_id") or a.get("kind")).lower()]
            by_rule: dict[str, int] = {}
            for a in rows:
                key = a.get("rule_id") or a.get("kind")
                by_rule[key] = by_rule.get(key, 0) + 1
            rank = {"critical": 0, "high": 1, "medium": 2, "low": 3}
            top = sorted(rows, key=lambda a: (rank.get(a.get("severity"), 4), a["ts"]))[:20]
            self._remember(top)
            return {"count": len(rows), "by_rule": by_rule,
                    "alerts": [{k: v for k, v in _compact_alert(a).items() if k not in ("recommendation", "track", "info_only")} for a in top]}
        if name == "object_counts":
            return s.object_counts(video_id=args.get("video_id"))
        if name == "track_history":
            rows = s.track_history(str(args.get("track_id", "")))
            self._remember(rows)
            if not rows:
                return {"count": 0}
            first, last = rows[0], rows[-1]
            return {"count": len(rows), "first": hhmm(first["ts"]), "last": hhmm(last["ts"]),
                    "zones": sorted({r["zone"] for r in rows}), "sightings": [_compact_event(e) for e in rows[:30]]}
        if name == "semantic_search":
            rows = s.semantic_search(str(args.get("text", "")), min(int(args.get("k", 8)), 15))
            self._remember(rows)
            return [{"frame": r["frame_id"], "time": hhmm(r["ts"]), "video": r["video_id"], "zone": r["zone"],
                     "description": r["description"]} for r in rows]
        if name == "list_videos":
            out = []
            for v in s.videos():
                fr = s.query_frames(video_id=v["video_id"], limit=1000)
                rng = f"{to_local(fr[0]['ts']):%Y-%m-%d %H:%M} to {to_local(fr[-1]['ts']):%H:%M}" if fr else None
                out.append({"video": v["video_id"], "title": v["title"], "frames": v["frames"], "alerts": v["alerts"], "local_time_range": rng})
            return out
        if name == "precise_answer" and self.router is not None:
            r = self.router(str(args.get("question", "")), self.tools)
            for f in r.get("frames", []):
                self.seen_rows.setdefault(int(f["frame_id"]), f)
            return {"answer": r["answer"], "frames": [f["frame_id"] for f in r.get("frames", [])]}
        return {"error": f"unknown tool {name}"}

    # ------------------------------------------------------------------ loop
    def answer(self, message: str, history: list | None = None) -> Optional[dict]:
        system = SYSTEM.format(tools=TOOL_DOCS.format(types=OBJECT_TYPES, zones=ZONES))
        convo = ""
        for h in (history or [])[-6:]:
            if isinstance(h, dict) and h.get("text"):
                convo += f"{'Owner' if h.get('me') else 'You'}: {h['text']}\n"
        scratch: list[str] = []
        used: list[str] = []
        if self.router is not None:                  # ground the model: counting and incident lookups are done exactly, in code
            try:
                facts = self.run_tool("precise_answer", {"question": message})
                used.append("precise_answer")
                scratch.append(f"[0] precise_answer (exact database lookup; trust its counts, days and incidents unless it says "
                               f"it only found the closest matches) -> {json.dumps(facts, default=str)[:3000]}")
            except Exception as e:                   # noqa: BLE001 - the model can still use the other tools
                log.warning("precise_answer failed: %s", e)
        for step in range(self.max_steps):
            prompt = (f"{convo}Owner: {message}\n\n" + ("Tool results so far:\n" + "\n".join(scratch) + "\n\n" if scratch else "")
                      + ("Answer now." if step == self.max_steps - 1 else "Next step (JSON):"))
            out = self.llm(prompt, system)
            if not isinstance(out, dict):
                return None
            if out.get("answer"):
                ids = [int(i) for i in out.get("frame_ids", []) or [] if str(i).isdigit() and int(i) in self.seen_rows]
                return {"answer": str(out["answer"]), "frames": self._frames(ids), "tools": used,
                        "engine": "llm", "steps": step + 1}
            name = out.get("tool")
            if not name:
                return None
            try:
                res = self.run_tool(name, out.get("args") or {})
            except Exception as e:                       # noqa: BLE001 - a bad argument is reported back to the model
                res = {"error": f"{type(e).__name__}: {e}"}
            used.append(name)
            scratch.append(f"[{step + 1}] {name}({json.dumps(out.get('args') or {})}) -> {json.dumps(res, default=str)[:6000]}")
        return None

    def _frames(self, ids: list[int]) -> list[dict]:
        out = []
        for fid in ids[:8]:
            r = self.seen_rows[fid]
            out.append({"frame_id": fid, "ts": r["ts"], "time": hhmm(r["ts"]), "zone": r.get("zone"), "image_url": r.get("image_url"),
                        "description": r.get("description") or r.get("frame_description"), "boxes": r.get("boxes") or event_box(r)})
        return out
