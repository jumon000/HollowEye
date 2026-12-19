"""Natural language -> rule spec. LLM (structured JSON) when configured, otherwise a transparent keyword compiler."""
from __future__ import annotations
import re
from app.llm import generate_json
from app.zones import OBJECT_TYPES, ZONES, ACTIONS, zone_h

OBJ_WORDS = {"vehicle": ["vehicle", "car", "truck", "van", "pickup", "suv", "bike", "motorcycle"],
             "person": ["person", "people", "someone", "intruder", "man", "woman", "visitor", "guard"],
             "animal": ["animal", "dog", "cat", "deer", "fox"], "package": ["package", "parcel", "box"], "drone": ["drone"]}
UNIT = {"s": 1, "sec": 1, "second": 1, "m": 60, "min": 60, "minute": 60, "h": 3600, "hr": 3600, "hour": 3600}


def _hour(h: str, ap: str) -> int:
    n = int(h) % 12
    return n + 12 if ap == "pm" else n


def _guard_absence(t: str) -> dict | None:
    """'alert if no guard is at the gate for 20 minutes' -> an absence rule that counts only observed time."""
    if not re.search(r"\bguards?\b", t) or not re.search(r"\bno\b|\bnot\b|n't\b|absent|missing|unmanned|unattended|without|away|leaves?\b", t):
        return None
    zones = [z for z in ZONES if zone_h(z) in t or z in t] or (["main_gate"] if "gate" in t else [])
    if not zones:
        return None
    m = re.search(r"(\d+)\s*(minutes?|mins?|hours?|hrs?)", t)
    secs = int(m.group(1)) * (3600 if m.group(2).startswith("h") else 60) if m else 600
    active = "22:00-05:00" if re.search(r"\b(at night|overnight|after dark|night time|nighttime)\b", t) else None
    zone = zones[0]
    spec = {"id": f"custom_no_guard_{zone}{'_night' if active else ''}", "name": f"No guard at {zone_h(zone)} for {secs // 60} min", "type": "absence",
            "require_observed": True, "expect_within_s": secs, "on": {"object_type": "person", "zone": zone, "subtype": "guard"}, "active": active,
            "when": [], "severity": "high" if active else "medium", "cooldown_s": 3600, "message": "No guard seen at {zone_h} for {absent_min} min, {time}.",
            "recommendation": "Call the duty guard or the security supervisor.", "requires": []}
    interp = (f"Alert ({spec['severity']}) when the drone has watched the {zone_h(zone)} for {secs // 60} min without seeing a guard"
              + (" at night" if active else "") + ".")
    return {"spec": spec, "interpretation": interp, "source": "heuristic", "problems": []}


def _heuristic(text: str) -> dict:
    t = text.lower()
    guard = _guard_absence(t)
    if guard:
        return guard
    notes: list[str] = []
    otype = next((k for k, ws in OBJ_WORDS.items() if any(re.search(rf"\b{w}s?\b", t) for w in ws)), "*")
    zones = [z for z in ZONES if zone_h(z) in t or z in t]
    if not zones and re.search(r"\bat (the )?gate\b", t):
        zones = ["main_gate"]
    when: list[dict] = []
    active = None
    m = re.search(r"(\d+)\s*(seconds?|secs?|minutes?|mins?|hours?|hrs?)", t)
    if m and re.search(r"stay|dwell|more than|longer|over|at least|for|remain|loiter|linger|idle", t):
        secs = int(m.group(1)) * UNIT[re.sub(r"s$", "", m.group(2))] if re.sub(r"s$", "", m.group(2)) in UNIT else int(m.group(1)) * 60
        when.append({"field": "dwell_seconds", "op": ">=", "value": secs})
        notes.append(f"stays at least {secs // 60 if secs >= 60 else secs} {'min' if secs >= 60 else 's'}")
    m = re.search(r"(\d+)\s*(?:or more\s*)?(?:times|visits)", t)
    if m:
        when.append({"field": "visits_today", "op": ">=", "value": int(m.group(1))})
        notes.append(f"{m.group(1)}+ visits today")
    if "restricted" in t:
        when.append({"field": "zone_is_restricted", "op": "==", "value": True}); notes.append("in a restricted zone")
    for a, stem in (("climbing", "climb"), ("running", "run"), ("carrying", "carr")):
        if re.search(rf"\b{stem}\w*", t) and a in ACTIONS:
            when.append({"field": "action", "op": "==", "value": a}); notes.append(f"is {a}")
    m = re.search(r"between\s+(\d{1,2})\s*(am|pm)\s*(?:and|to|-)\s*(\d{1,2})\s*(am|pm)", t)
    if m:
        active = f"{_hour(m.group(1), m.group(2)):02d}:00-{_hour(m.group(3), m.group(4)):02d}:00"
        notes.append(f"between {m.group(1)}{m.group(2)} and {m.group(3)}{m.group(4)}")
    elif re.search(r"\b(at night|nighttime|night time|overnight|after dark)\b", t):
        active = "22:00-05:00"; notes.append("at night (22:00-05:00)")
    if not when:
        when.append({"field": "dwell_seconds", "op": ">=", "value": 0})
    sev = "critical" if re.search(r"critical|emergency|urgent", t) else "high" if re.search(r"\bhigh\b|serious|intruder", t) else \
          ("high" if active and otype in ("person", "*") else "medium")
    zlabel = (" / ".join(zone_h(z) for z in zones)) if zones else "the property"
    slug = "_".join(w for w in [otype if otype != "*" else "any", *(z for z in zones[:1]), "night" if active else ""] if w)
    rule_id = f"custom_{slug}"
    spec = {"id": rule_id, "name": text.strip()[:80], "on": {"object_type": otype, "zone": zones if len(zones) > 1 else (zones[0] if zones else "*")},
            "active": active, "when": when, "severity": sev, "cooldown_s": 900,
            "message": "{object_h} at {zone_h} (custom rule), {time}.", "recommendation": "Review the live feed and decide whether to dispatch a guard.", "requires": []}
    interp = (f"Alert ({sev}) when {'any object' if otype == '*' else 'a ' + otype} is at {zlabel}"
              + (f" and {', '.join(notes)}" if notes else "") + ". Cooldown 15 min per track.")
    problems: list[str] = []
    recognised = otype != "*" or zones or active or any(w["field"] != "dwell_seconds" or w["value"] for w in when)
    if not recognised:
        problems.append("I could not find an object (person, vehicle…), a place, a time or a condition in that sentence — try e.g. 'alert if a person is at the main gate at night'.")
    known = {t for z in ZONES for t in zone_h(z).split()} | {"property", "premises", "site", "home", "house", "night", "day", "time", "all", "any", "area", "zone", "zones", "end", "least", "once", "evening", "morning", "midnight", "dark", "same", "way", "moment", "least"}
    for ph in re.findall(r"\b(?:in|at|on|near|inside|around|by)\s+(?:the\s+)?([a-z]+(?:\s+[a-z]+)?)", t):
        words = [w for w in ph.split() if w not in ("at", "in", "on", "the", "a", "an", "and", "or", "if", "when", "for", "after", "before", "between", "during", "than", "more", "less")]
        if words and not (set(words) & known) and not re.match(r"\d", ph) and not any(re.search(rf"\b{w}s?\b", " ".join(sum(OBJ_WORDS.values(), []))) for w in words):
            problems.append(f"Unknown place '{ph.strip()}'. Known zones: {', '.join(zone_h(z) for z in ZONES)}.")
            break
    return {"spec": spec, "interpretation": interp, "source": "heuristic", "problems": problems}


def compile_rule(text: str) -> dict:
    prompt = ("Convert this security rule into JSON matching: {id, name, on:{object_type, zone}, active:'HH:MM-HH:MM'|null, when:[{field,op,value}], "
              "severity, cooldown_s, message, recommendation}. "
              f"object_type in {OBJECT_TYPES} or '*'. zone in {ZONES} (string or list) or '*'. "
              "when.field in dwell_seconds, visits_today, seconds_since_first_seen, is_night, zone_is_restricted, action, attrs.<key>; op in == != > >= < <= in. "
              'Message may use {object_h} {zone_h} {time} {visits_today} {dwell_min}. Reply JSON: {"spec": {...}, "interpretation": "<one sentence>"}\n'
              f"Rule: {text}")
    data = generate_json(prompt)
    if data and isinstance(data.get("spec"), dict):
        return {"spec": data["spec"], "interpretation": data.get("interpretation", ""), "source": "llm"}
    return _heuristic(text)
