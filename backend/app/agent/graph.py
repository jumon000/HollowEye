"""Question answering over the index. A deterministic intent router calls the typed tools (offline, reproducible).
Every answer cites times + frame ids and says 'not found' rather than guessing."""
from __future__ import annotations
import re
from collections import Counter

from app.agent.tools import Tools
from app.config import settings
from app.cv.boxes import event_box
from app.timeutil import hhmm, to_local
from app.zones import ZONES, zone_h, OBJECT_TYPES

COLORS = ["blue", "red", "white", "black", "silver", "grey", "green", "yellow"]


def _frames(rows: list[dict], n: int = 6) -> list[dict]:
    seen, out = set(), []
    for r in rows:
        fid = r.get("frame_id")
        if fid is None or fid in seen:
            continue
        seen.add(fid)
        out.append({"frame_id": fid, "ts": r["ts"], "time": hhmm(r["ts"]), "zone": r.get("zone"), "image_url": r.get("image_url"),
                    "description": r.get("description") or r.get("frame_description"), "boxes": event_box(r)})
        if len(out) >= n:
            break
    return out


def _ev_line(e: dict) -> str:
    a = e["attrs"]
    name = " ".join(x for x in [a.get("color"), a.get("make"), a.get("model")] if x) or ""
    noun = e.get("subtype") or e["object_type"]
    text = (name + ' ' + noun if not a.get('model') else name).strip()
    return f"{text[:1].upper() + text[1:]} at {zone_h(e['zone'])}, {hhmm(e['ts'])} (frame {e['frame_id']}, {e['track_id']})"


def route(message: str, tools: Tools, history: list | None = None) -> dict:
    """Deterministic intent router (offline, reproducible). Also exposed to the LLM agent as `precise_answer`."""
    q = message.lower().strip()
    used: list[str] = []

    def done(text: str, frames: list[dict] | None = None) -> dict:
        return {"answer": text, "frames": frames or [], "tools": used, "engine": "router"}

    # --- why was the HH:MM alert raised
    m = re.search(r"why .*?(\d{1,2}):(\d{2})", q)
    if m:
        used.append("query_alerts")
        want = f"{int(m.group(1)):02d}:{m.group(2)}"
        hits = [a for a in tools.query_alerts(limit=500) if hhmm(a["ts"]) == want]
        if not hits:
            return done(f"No alert was raised at {want}.")
        a = hits[0]
        why = a.get("reasoning") or "It matched the rule's conditions."
        rule = f"rule '{a['rule_id']}' v{a['rule_version']}" if a["rule_id"] else "the anomaly layer (rare for this zone and hour)"
        return done(f"{a['message']} It was raised by {rule} with {a['severity']} severity. {why} Recommendation: {a['recommendation']}",
                    _frames([a]))
    # --- what objects
    if re.search(r"what (objects|things)|which objects|objects (were|in)|things (you|the drone) (detected|saw|found)|what did (you|the drone) (see|detect|find)|list (the |all )?(things|objects|detections)", q):
        used.append("object_counts")
        rows = tools.object_counts()
        if not rows:
            return done("Nothing has been indexed yet.")
        def plural(label: str, n: int) -> str:
            if n == 1:
                return label
            head, _, last = label.rpartition(" ")
            irregular = {"person": "people", "child": "children", "bus": "buses", "sheep": "sheep"}
            return (head + " " if head else "") + irregular.get(last, last + "s")
        per_type: dict[str, Counter] = {}
        for r in rows:                                    # type -> subtype -> distinct tracks
            per_type.setdefault(r["object_type"], Counter())[r["subtype"] or ""] += r["tracks"]
        parts = []
        for otype, subs in sorted(per_type.items(), key=lambda kv: -sum(kv[1].values())):
            total = sum(subs.values())
            detail = ", ".join(f"{n} {plural(sub, n)}" for sub, n in subs.most_common(6) if sub)
            parts.append(f"{total} {plural('person' if otype == 'person' else otype, total)}" + (f" ({detail})" if detail else ""))
        colours = Counter()
        for r in rows:
            if r["color"]:
                colours[f"{r['color']} {r['subtype'] or r['object_type']}"] += r["tracks"]
        txt = "; ".join(parts) + (". Most common by colour: " + ", ".join(f"{n} {plural(l, n)}" for l, n in colours.most_common(5)) if colours else "")
        ev = tools.query_events(limit=500)
        firsts, seen = [], set()
        for e in ev:
            if e["object_type"] not in seen:
                seen.add(e["object_type"]); firsts.append(e)
        return done(f"Objects tracked: {txt}.", _frames(firsts))
    # --- how many alerts (optionally of one severity)
    if re.search(r"how many (critical |high |medium |low )?(alerts?|alarms?|warnings?)|number of (critical |high |medium |low )?alerts?|count (the )?alerts?", q):
        used.append("query_alerts")
        sev = next((x for x in ("critical", "high", "medium", "low") if x in q), None)
        al = [a for a in tools.query_alerts(severity=sev, limit=1000) if not a["is_info"]]
        if not al:
            return done(f"Not found: no {sev + ' ' if sev else ''}alerts.")
        return done(f"{len(al)} {sev + ' ' if sev else ''}alert{'s' if len(al) != 1 else ''}: " + "; ".join(f"{a['message']} [{a['severity']}]" for a in al[:6]) + (" ..." if len(al) > 6 else ""), _frames(al))
    # --- how many people / vehicles / animals were there
    mo = re.search(r"how many (people|persons?|vehicles?|cars?|trucks?|animals?|objects?)\b(?! times)", q)
    if mo:
        used.append("object_counts")
        word = mo.group(1)
        kind = "person" if word.startswith(("people", "person")) else "vehicle" if word.startswith(("vehicle", "car", "truck")) else "animal" if word.startswith("animal") else None
        rows = [r for r in tools.object_counts() if not kind or r["object_type"] == kind]
        n = sum(r["tracks"] for r in rows)
        if not n:
            return done(f"Not found: no {kind or 'object'} tracks.")
        return done(f"{n} distinct {kind or 'object'}{'s' if n != 1 else ''} tracked across all patrols (a track is one individual followed over time).")
    # --- how many times did the <colour> <vehicle> come in
    if re.search(r"how many times|how often", q):
        used += ["query_events"]
        attrs = {"color": c for c in COLORS if c in q}
        sub = "pickup" if re.search(r"truck|f150|f-150|pickup", q) else None
        ev = tools.query_events(object_type="vehicle", subtype=sub, attrs=attrs or None, limit=500)
        if re.search(r"f150|f-150", q):
            ev = [e for e in ev if e["attrs"].get("model") == "F150"]
        if not ev:
            return done("Not found: no matching vehicle events.")
        by_track: dict[tuple, list[dict]] = {}
        for e in ev:                                   # track ids restart per video, so key on (video, track)
            by_track.setdefault((e["video_id"], e["track_id"]), []).append(e)
        parts, shown = [], []
        for (vid, tid), evs in by_track.items():
            day = to_local(evs[-1]["ts"]).date()      # "today" = the latest local day this vehicle was seen in that video
            today = [e for e in evs if to_local(e["ts"]).date() == day]
            groups = tools.visits(today)
            label = _ev_line(today[0]).split(" at ")[0]
            parts.append(f"{label} [{vid}, {tid}]: {len(groups)} visit{'s' if len(groups) != 1 else ''} on {day.isoformat()} "
                         f"({', '.join(hhmm(g[0]['ts']) for g in groups)})")
            shown += today
        return done("; ".join(parts) + ".", _frames(shown))
    # --- a kind of incident (abduction, fight, fall, climbing, break-in, loitering ...): look it up in the alerts
    INCIDENTS = {"abduct": ["child_abduction"], "kidnap": ["child_abduction"], "fight": ["fight"], "assault": ["fight"],
                 "fall": ["person_down"], "fell": ["person_down"], "medical": ["person_down"], "climb": ["wall_climbing"],
                 "break-in": ["car_tampering"], "break in": ["car_tampering"], "tamper": ["car_tampering"], "theft": ["car_tampering"],
                 "loiter": ["loitering"], "parcel": ["unattended_package"], "package": ["unattended_package"],
                 "intru": ["restricted_zone_intrusion", "wall_climbing"], "trespass": ["restricted_zone_intrusion"],
                 "blocked": ["gate_blocked"], "blocking": ["gate_blocked"], "drone": ["drone_over_complex"]}
    rule_ids = sorted({r for k, rs in INCIDENTS.items() if k in q for r in rs})
    if rule_ids and not re.search(r"how many times|how often", q):
        used.append("query_alerts")
        al = [a for a in tools.query_alerts(limit=2000) if a["rule_id"] in rule_ids and not a["is_info"]]
        if not al:
            return done(f"Not found: no {' / '.join(r.replace('_', ' ') for r in rule_ids)} alerts.")
        return done(f"{len(al)} matching alert(s): " + "; ".join(f"{a['message']} [{a['severity']}, {a['video_id']}]" for a in al[:8])
                    + (" ..." if len(al) > 8 else ""), _frames(al))
    # --- a specific kind of object (child, dog, guard, monkey, courier ...)
    from app.ingest.text_sim import NOUNS
    named = next((n for n in sorted(NOUNS, key=len, reverse=True) if re.search(rf"\b{re.escape(n)}s?\b", q)
                  and NOUNS[n][1] and n not in ("truck", "pickup", "f150", "car", "van", "sedan", "suv")), None)
    if named and re.search(r"\b(show|list|all|any|events?|was|were|is|are)\b", q):        # a specific kind ("deer", "dog", "guard")
        used.append("query_events")
        otype_n, sub_n = NOUNS[named]
        ev = tools.query_events(object_type=otype_n, subtype=sub_n, limit=200)
        night = bool(re.search(r"\bnight|late|after midnight|after dark", q))
        if night:
            ev = [e for e in ev if to_local(e["ts"]).hour >= settings.night_start or to_local(e["ts"]).hour < settings.night_end]
        if not ev:
            return done(f"Not found: no {named} events{' at night' if night else ''}.")
        return done(f"{len(ev)} {named} event(s): " + "; ".join(_ev_line(e) for e in ev[:10]) + (" ..." if len(ev) > 10 else ""), _frames(ev, 8))
    # --- after midnight
    if re.search(r"after midnight|past midnight|overnight|at night", q):
        used += ["query_events", "query_alerts"]
        ev = [e for e in tools.query_events(limit=1000) if to_local(e["ts"]).hour < 5]
        al = [a for a in tools.query_alerts(limit=500) if to_local(a["ts"]).hour < 5 and not a["is_info"]]
        if not ev:
            return done("Not found: nothing happened between 00:00 and 05:00.")
        lines = "; ".join(_ev_line(e) for e in ev[:8])
        more = f" (+{len(ev) - 8} more)" if len(ev) > 8 else ""
        return done(f"After midnight there were {len(ev)} events and {len(al)} alerts. Events: {lines}{more}. "
                    f"Alerts: {'; '.join(a['message'] for a in al[:6]) or 'none'}", _frames(ev + al))
    # --- suspicious near <zone>
    if re.search(r"suspicious|unusual|strange|threat", q):
        used += ["query_alerts", "semantic_search"]
        zone = next((z for z in ZONES if zone_h(z) in q or z in q), None)
        al = [a for a in tools.query_alerts(limit=500) if not a["is_info"] and (not zone or a["zone"] == zone)]
        if not al:
            near = tools.semantic_search("suspicious " + (zone_h(zone) if zone else ""), 5)
            if near and zone:
                pass
            return done(f"Not found: no suspicious activity{' near the ' + zone_h(zone) if zone else ''} was alerted.", _frames(near, 3))
        return done(f"{len(al)} alert(s){' near the ' + zone_h(zone) if zone else ''}: " + "; ".join(f"{a['message']} [{a['severity']}]" for a in al[:8]), _frames(al))
    # --- show all <object> events
    sub = "pickup" if re.search(r"\btruck|f150|pickup", q) else None
    otype = next((t for t in OBJECT_TYPES if re.search(rf"\b{t}s?\b", q)), None)
    if otype is None and re.search(r"\b(people|guard|visitor)\b", q): otype = "person"
    if otype is None and re.search(r"\b(car|van|sedan|suv)s?\b", q): otype = "vehicle"
    if sub or otype:
        used.append("query_events")
        zone = next((z for z in ZONES if zone_h(z) in q or z in q), None)
        attrs = {"color": c for c in COLORS if c in q}
        ev = tools.query_events(object_type="vehicle" if sub else otype, subtype=sub, zone=zone, attrs=attrs or None, limit=200)
        if not ev:
            return done(f"Not found: no {'truck' if sub else otype} events.")
        return done(f"{len(ev)} {'truck' if sub else otype} event(s): " + "; ".join(_ev_line(e) for e in ev[:10]) + (" ..." if len(ev) > 10 else ""), _frames(ev, 8))
    # --- summary
    if re.search(r"summary|summari|what happened|overview", q):
        used.append("video_summary")
        return done(" ".join(f"[{v['video_id']}] {v['summary']}" for v in tools.video_summary()))
    # --- fallback: semantic search
    used.append("semantic_search")
    hits = tools.semantic_search(message, 5)
    if not hits:
        return done("Not found: nothing in the index matches that question.")
    return done("Closest frames: " + "; ".join(f"{hhmm(h['ts'])} {zone_h(h['zone'])}: {h['description']} (frame {h['frame_id']})" for h in hits), _frames(hits))


def answer(message: str, tools: Tools, history: list | None = None, llm=None) -> dict:
    """AGENT_MODE=auto: the LLM analyst when an LLM is configured, the deterministic router otherwise (or if the LLM fails).
    `llm` injects a fake model in tests."""
    from app.config import settings
    use_llm = settings.agent_mode == "llm" or (settings.agent_mode == "auto" and (settings.llm_enabled or llm is not None))
    if use_llm and message.strip():
        from app.agent.llm_agent import LLMAgent
        try:
            out = LLMAgent(tools, llm=llm, router=route).answer(message, history)
        except Exception:                                   # noqa: BLE001 - never let the chat endpoint 500
            out = None
        if out is not None:
            return out
        fb = route(message, tools, history)
        fb["engine"] = "router (llm unavailable)"
        return fb
    return route(message, tools, history)
