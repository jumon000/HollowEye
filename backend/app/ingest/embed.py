"""Frame-description embeddings for search by meaning.
  - EMBED_MODEL set (e.g. gemini-embedding-001) + GOOGLE_API_KEY: real semantic embeddings, 768 dims, cached on disk
  - otherwise: deterministic offline embedder (hashed bag-of-words + synonyms), 256 dims
A failed model call falls back to the offline vector (zero-padded) so ingest never stalls."""
from __future__ import annotations
import hashlib
import json
import logging
import math
import re
from pathlib import Path

from app.config import settings

log = logging.getLogger("embed")
SEMANTIC = bool(settings.embed_model and settings.google_api_key)
DIM = 768 if SEMANTIC else 256
HASH_DIM = 256
CACHE = Path(".cache/embed")
SYN = {"truck": "pickup", "f150": "pickup", "car": "sedan", "automobile": "vehicle", "guy": "person", "man": "person",
       "woman": "person", "people": "person", "figure": "person", "intruder": "person suspicious", "stranger": "person suspicious",
       "suspicious": "suspicious", "loitering": "standing", "waiting": "standing", "climbing": "climbing suspicious",
       "fence": "boundary", "wall": "boundary", "puppy": "dog", "parcel": "package", "box": "package", "kid": "child",
       "kids": "child", "children": "child", "dragged": "dragging", "pulling": "dragging", "fight": "fighting",
       "punching": "fighting", "fallen": "lying", "collapsed": "lying", "cab": "car", "taxi": "car"}
STOP = {"the", "a", "an", "at", "in", "of", "on", "near", "is", "are", "to", "and", "with", "by"}


def _tokens(text: str) -> list[str]:
    out = []
    for w in re.findall(r"[a-z0-9]+", text.lower()):
        if w in STOP:
            continue
        out.extend(SYN.get(w, w).split())
    return out


def hashed(text: str) -> list[float]:
    v = [0.0] * HASH_DIM
    for t in _tokens(text):
        h = int(hashlib.md5(t.encode()).hexdigest(), 16)
        v[h % HASH_DIM] += 1.0
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


def _model(text: str) -> list[float] | None:
    f = CACHE / (hashlib.sha256((settings.embed_model + text).encode()).hexdigest() + ".json")
    if f.exists():
        return json.loads(f.read_text())
    try:
        from google.genai import types
        from app.llm import gemini_client
        r = gemini_client().models.embed_content(
            model=settings.embed_model, contents=text, config=types.EmbedContentConfig(output_dimensionality=DIM))
        v = list(r.embeddings[0].values)
        n = math.sqrt(sum(x * x for x in v)) or 1.0
        v = [x / n for x in v]
        CACHE.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(v))
        return v
    except Exception as e:                                # noqa: BLE001
        log.warning("embedding model failed (%s); using the offline embedder", e)
        return None


def _cache_file(text: str) -> Path:
    return CACHE / (hashlib.sha256((settings.embed_model + text).encode()).hexdigest() + ".json")


def warm(texts: list[str]) -> None:
    """Embed many descriptions in batches so seeding does not make one API call per frame."""
    if not SEMANTIC:
        return
    todo = [t for t in dict.fromkeys(texts) if t and not _cache_file(t).exists()]
    for i in range(0, len(todo), 80):
        chunk = todo[i:i + 80]
        try:
            from google.genai import types
            from app.llm import gemini_client
            r = gemini_client().models.embed_content(model=settings.embed_model, contents=chunk,
                                                     config=types.EmbedContentConfig(output_dimensionality=DIM))
            CACHE.mkdir(parents=True, exist_ok=True)
            for t, e in zip(chunk, r.embeddings):
                n = math.sqrt(sum(x * x for x in e.values)) or 1.0
                _cache_file(t).write_text(json.dumps([x / n for x in e.values]))
        except Exception as e:                            # noqa: BLE001
            log.warning("batch embedding failed (%s); frames will be embedded one by one", e)
            return


def embed(text: str) -> list[float]:
    if SEMANTIC:
        v = _model(text)
        if v is not None:
            return v
    v = hashed(text)
    return v + [0.0] * (DIM - len(v))


def cosine(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b))
