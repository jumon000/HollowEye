"""Deterministic offline embedder (hashed bag-of-words + synonyms). Swappable for a Gemini embedding model."""
from __future__ import annotations
import hashlib
import math
import re

DIM = 256
SYN = {"truck": "pickup", "f150": "pickup", "car": "sedan", "automobile": "vehicle", "guy": "person", "man": "person",
       "woman": "person", "people": "person", "figure": "person", "intruder": "person suspicious",
       "suspicious": "suspicious", "loitering": "standing", "waiting": "standing", "climbing": "climbing suspicious",
       "fence": "perimeter", "wall": "perimeter", "puppy": "dog", "parcel": "package", "box": "package"}
STOP = {"the", "a", "an", "at", "in", "of", "on", "near", "is", "are", "to", "and", "with", "by"}


def _tokens(text: str) -> list[str]:
    out = []
    for w in re.findall(r"[a-z0-9]+", text.lower()):
        if w in STOP:
            continue
        out.extend(SYN.get(w, w).split())
    return out


def embed(text: str) -> list[float]:
    v = [0.0] * DIM
    for t in _tokens(text):
        h = int(hashlib.md5(t.encode()).hexdigest(), 16)
        v[h % DIM] += 1.0
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


def cosine(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b))
