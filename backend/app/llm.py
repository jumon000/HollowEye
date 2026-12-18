"""Optional LLM access (Gemini via google-genai). Every caller has a non-LLM fallback; this returns None on any failure."""
from __future__ import annotations
import hashlib
import json
import logging
import time
from pathlib import Path
from typing import Optional

from app.config import settings

log = logging.getLogger("llm")
CACHE = Path(".cache/llm")


def generate_json(prompt: str, timeout_s: float = 20.0, retries: int = 2) -> Optional[dict]:
    if not settings.llm_enabled:
        return None
    key = hashlib.sha256((settings.llm_model + prompt).encode()).hexdigest()
    f = CACHE / f"{key}.json"
    if f.exists():
        return json.loads(f.read_text())
    for attempt in range(retries + 1):
        try:
            from google import genai
            from google.genai import types
            client = genai.Client(api_key=settings.google_api_key)
            resp = client.models.generate_content(
                model=settings.llm_model, contents=prompt,
                config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0))
            data = json.loads(resp.text)
            CACHE.mkdir(parents=True, exist_ok=True)
            f.write_text(json.dumps(data))
            return data
        except Exception as exc:       # network, quota, bad JSON ... -> backoff, then give up
            log.warning("LLM call failed (%s), attempt %d", exc, attempt + 1)
            time.sleep(min(2 ** attempt, 4))
    return None
