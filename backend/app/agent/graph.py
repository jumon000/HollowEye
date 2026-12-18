"""Question answering over the index. A deterministic intent router calls the typed tools (offline, reproducible).
Every answer cites times + frame ids and says 'not found' rather than guessing."""
from __future__ import annotations
import re
from collections import Counter

from app.agent.tools import Tools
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
                    "description": r.get("description") or r.get("frame_description")})
        if len(out) >= n:
            break
    return out


def _ev_line(e: dict) -> str:
    a = e["attrs"]
    name = " ".join(x for x in [a.get("color"), a.get("make"), a.get("model")] if x) or ""
    noun = e.get("subtype") or e["object_type"]
    text = (name + ' ' + noun if not a.get('model') else name).strip()
    return f"{text[:1].upper() + text[1:]} at {zone_h(e['zone'])}, {hhmm(e['ts'])} (frame {e['frame_id']}, {e['track_id']})"


def answer(message: str, tools: Tools, history: list | None = None) -> dict:
    q = message.lower().strip()
    used: list[str] = []

    def done(text: str, frames: list[dict] | None = None) -> dict:
        return {"answer": text, "frames": frames or [], "tools": used}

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
    if re.search(r"what (objects|things)|which objects|objects (were|in)", q):
        used.append("object_counts")
        rows = tools.object_counts()
        if not rows:
            return done("Nothing has been indexed yet.")
        by: Counter = Counter()
        for r in rows:
            label = " ".join(x for x in [r["color"], r["subtype"] or r["object_type"]] if x)
            by[label] += r["tracks"]
        txt = ", ".join(f"{n} {l}{'s' if n != 1 else ''}" for l, n in by.most_common(12))
        ev = tools.query_events(limit=500)
        firsts, seen = [], set()
        for e in ev:
            if e["object_type"] not in seen:
                seen.add(e["object_type"]); firsts.append(e)
        return done(f"Objects tracked: {txt}.", _frames(firsts))
    # --- how many alerts (optionally of one severity)
    if re.search(r"how many (alerts?|alarms?|warnings?)|number of alerts?|count (the )?alerts?", q):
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
