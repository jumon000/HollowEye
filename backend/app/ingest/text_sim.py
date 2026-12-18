"""Parse text-simulated scenarios ("ISO-time | zone | description") into frames, with a rule-based
(no API) extractor producing the same vlm_json shape the real VLM returns."""
from __future__ import annotations
import logging
import re
from datetime import datetime
from pathlib import Path
from typing import Iterable

from app.config import settings
from app.models import Frame
from app.zones import ZONES, ACTIONS

log = logging.getLogger("text_sim")

COLORS = ["blue", "red", "white", "black", "silver", "grey", "gray", "green", "yellow", "orange", "brown", "maroon"]
MAKES = {"ford": "Ford", "toyota": "Toyota", "honda": "Honda", "chevy": "Chevrolet", "chevrolet": "Chevrolet",
         "nissan": "Nissan", "tesla": "Tesla", "bmw": "BMW", "mahindra": "Mahindra", "tata": "Tata"}
MODELS = {"f150": "F150", "f-150": "F150", "camry": "Camry", "civic": "Civic", "model 3": "Model 3",
          "hilux": "Hilux", "scorpio": "Scorpio", "swift": "Swift"}
NUM = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8}

# noun -> (object_type, subtype)
NOUNS = {
    "pickup": ("vehicle", "pickup"), "truck": ("vehicle", "pickup"), "f150": ("vehicle", "pickup"),
    "van": ("vehicle", "van"), "sedan": ("vehicle", "sedan"), "car": ("vehicle", "sedan"), "suv": ("vehicle", "suv"),
    "motorcycle": ("vehicle", "motorcycle"), "bike": ("vehicle", "motorcycle"), "vehicle": ("vehicle", None),
    "person": ("person", None), "people": ("person", None), "man": ("person", None), "woman": ("person", None),
    "guard": ("person", "guard"), "intruder": ("person", "intruder"), "worker": ("person", "worker"),
    "figure": ("person", None), "visitor": ("person", None),
    "dog": ("animal", "dog"), "cat": ("animal", "cat"), "deer": ("animal", "deer"), "fox": ("animal", "fox"),
    "animal": ("animal", None), "package": ("package", None), "box": ("package", None), "parcel": ("package", None),
    "drone": ("drone", None),
}
ACTION_WORDS = [
    ("climbing", "climbing"), ("climbs", "climbing"), ("running", "running"), ("runs", "running"),
    ("carrying", "carrying"), ("carries", "carrying"), ("entering", "entering"), ("enters", "entering"),
    ("arrives", "entering"), ("arriving", "entering"), ("exiting", "exiting"), ("leaves", "exiting"),
    ("leaving", "exiting"), ("exits", "exiting"), ("parked", "parked"), ("parks", "parked"),
    ("standing", "standing"), ("stands", "standing"), ("loitering", "standing"), ("waiting", "standing"),
    ("walking", "moving"), ("moving", "moving"), ("driving", "moving"), ("passing", "moving"), ("walks", "moving"),
]
_VEH_WORDS = sorted(set(list(MAKES) + list(MODELS)), key=len, reverse=True)
_veh_re = re.compile(r"\b(" + "|".join(re.escape(w) for w in _VEH_WORDS) + r")\b", re.I)
_noun_re = re.compile(r"\b(" + "|".join(sorted(map(re.escape, NOUNS), key=len, reverse=True)) + r")\b", re.I)


def _norm_color(c: str) -> str:
    return "grey" if c == "gray" else c


def parse_description(text: str) -> dict:
    """Rule-based extractor: text -> {description, objects[], scene}. No network."""
    low = text.lower()
    scene = {"lighting": "night" if re.search(r"\bnight|dark|midnight\b", low) else "day", "notable": None}
    objects: list[dict] = []
    # split compound sentences into object clauses
    clauses = [c for c in re.split(r";|,| and (?=(?:a |an |the |\d+ |two |three |four |five |six )?(?:(?:" + "|".join(COLORS) + r") )?(?:" +
                                  "|".join(list(NOUNS) + _VEH_WORDS) + r")\b)", low) if c and c.strip()]
    for cl in clauses:
        m = _noun_re.search(cl)
        if m:
            noun = m.group(1).lower()
            otype, subtype = NOUNS[noun]
        elif _veh_re.search(cl):                     # "a red Toyota Camry" has a make/model but no noun
            noun, otype, subtype = _veh_re.search(cl).group(1).lower(), "vehicle", None
        else:
            continue
        color = next((_norm_color(c) for c in COLORS if re.search(rf"\b{c}\b", cl)), None)
        make = next((v for k, v in MAKES.items() if re.search(rf"\b{re.escape(k)}\b", cl)), None)
        model = next((v for k, v in MODELS.items() if re.search(rf"(?<![a-z0-9]){re.escape(k)}(?![a-z0-9])", cl)), None)
        if model == "F150":
            subtype, otype = "pickup", "vehicle"
        action = next((a for w, a in ACTION_WORDS if re.search(rf"\b{w}\b", cl)), None)
        count = 1
        cm = re.search(r"\b(\d+|a|an|one|two|three|four|five|six|seven|eight)\s+(?:\w+\s+){0,2}?" + re.escape(noun), cl)
        if cm:
            tok = cm.group(1)
            count = int(tok) if tok.isdigit() else NUM.get(tok, 1)
        elif noun == "people":
            count = 2
        objects.append({"type": otype, "subtype": subtype, "color": color, "make": make, "model": model,
                        "action": action if action in ACTIONS else None, "count": max(1, count), "confidence": 0.9})
    if re.search(r"\b(nothing|no one|empty|clear|quiet)\b", low) and not objects:
        objects = []
    return {"description": text.strip(), "objects": objects, "scene": scene}


def parse_scenario_lines(lines: Iterable[str], video_id: str) -> list[Frame]:
    frames: list[Frame] = []
    for n, raw in enumerate(lines, 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = [p.strip() for p in line.split("|", 2)]
        if len(parts) != 3:
            log.warning("skipping malformed line %d: %r", n, line)
            continue
        ts_s, zone, desc = parts
        try:
            ts = datetime.fromisoformat(ts_s)
        except ValueError:
            log.warning("skipping line %d: bad timestamp %r", n, ts_s)
            continue
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=settings.tz)
        if zone not in ZONES:
            log.warning("skipping line %d: unknown zone %r", n, zone)
            continue
        if not desc:
            log.warning("skipping line %d: empty description", n)
            continue
        frames.append(Frame(video_id=video_id, seq=0, ts=ts, zone=zone, alt_m=30.0, description=desc,
                            vlm_json=parse_description(desc), source="text_sim"))
    # out-of-order timestamps: sort (stable) and log
    ordered = sorted(frames, key=lambda f: f.ts)
    if [f.ts for f in ordered] != [f.ts for f in frames]:
        log.warning("%s: out-of-order timestamps were sorted", video_id)
    for i, f in enumerate(ordered):
        f.seq = i
    return ordered


def load_scenario(path: str | Path) -> list[Frame]:
    p = Path(path)
    return parse_scenario_lines(p.read_text(encoding="utf-8").splitlines(), p.stem)
