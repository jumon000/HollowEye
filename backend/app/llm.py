"""LLM / VLM access behind one small interface. Providers:
  - gemini  : google-genai (GOOGLE_API_KEY)
  - openai  : any OpenAI-compatible /chat/completions endpoint (OPENAI_API_KEY, OPENAI_BASE_URL) - OpenAI, Groq, OpenRouter, Together...
Every caller has a non-LLM fallback: these functions return None on any failure (network, quota, bad JSON).
Responses are cached on disk by a hash of (provider, model, prompt[, image]) so a demo re-run costs nothing."""
from __future__ import annotations
import base64
import hashlib
import json
import logging
import re
import time
from pathlib import Path
from typing import Optional

from app.config import settings

log = logging.getLogger("llm")
CACHE = Path(".cache/llm")
STATS = {"calls": 0, "cache_hits": 0, "failures": 0}


def provider() -> str:
    return settings.llm_provider_resolved


def _parse_json(text: str) -> dict:
    text = text.strip()
    m = re.search(r"\{.*\}", text, re.S)                 # tolerate ```json fences / chatter around the object
    return json.loads(m.group(0) if m else text)


def _cached(key_src: str):
    key = hashlib.sha256(key_src.encode()).hexdigest()
    f = CACHE / f"{key}.json"
    return f, (json.loads(f.read_text()) if f.exists() else None)


_CLIENT = None


def gemini_client():
    global _CLIENT
    if _CLIENT is None:
        from google import genai
        _CLIENT = genai.Client(api_key=settings.google_api_key)
    return _CLIENT


def _gemini(model: str, prompt: str, image_jpg: Optional[bytes], system: Optional[str]) -> str:
    from google.genai import types
    client = gemini_client()
    contents: list = []
    if image_jpg is not None:
        contents.append(types.Part.from_bytes(data=image_jpg, mime_type="image/jpeg"))
    contents.append(prompt)
    resp = client.models.generate_content(
        model=model, contents=contents,
        config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0, system_instruction=system))
    return resp.text


def _openai(model: str, prompt: str, image_jpg: Optional[bytes], system: Optional[str]) -> str:
    import httpx
    content: list | str = prompt
    if image_jpg is not None:
        content = [{"type": "text", "text": prompt},
                   {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(image_jpg).decode()}}]
    msgs = ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": content}]
    r = httpx.post(settings.openai_base_url.rstrip("/") + "/chat/completions",
                   headers={"Authorization": f"Bearer {settings.openai_api_key}"},
                   json={"model": model, "messages": msgs, "temperature": 0, "response_format": {"type": "json_object"}},
                   timeout=settings.llm_timeout_s)
    r.raise_for_status()
    return r.json()["choices"][0]["message"]["content"]


BLOCKED: dict[str, float] = {}           # model -> monotonic time before which we do not call it (quota exhausted)


def _retry_delay(msg: str) -> float:
    m = re.search(r"retryDelay'?\W+(\d+(?:\.\d+)?)s", msg)
    return float(m.group(1)) if m else 60.0


def _call(model: str, prompt: str, image_jpg: Optional[bytes] = None, system: Optional[str] = None, retries: int = 2) -> Optional[dict]:
    p = provider()
    if not p or not model:
        return None
    f, hit = _cached(p + model + (system or "") + prompt + (hashlib.sha1(image_jpg).hexdigest() if image_jpg else ""))
    if hit is not None:
        STATS["cache_hits"] += 1
        return hit
    if time.monotonic() < BLOCKED.get(model, 0):
        return None                                        # out of quota: go straight to the non-LLM fallback
    fn = _gemini if p == "gemini" else _openai
    for attempt in range(retries + 1):
        try:
            STATS["calls"] += 1
            data = _parse_json(fn(model, prompt, image_jpg, system))
            CACHE.mkdir(parents=True, exist_ok=True)
            f.write_text(json.dumps(data))
            return data
        except Exception as exc:                          # noqa: BLE001 - network, quota, bad JSON -> backoff, then give up
            STATS["failures"] += 1
            log.warning("%s call failed (%s), attempt %d", p, exc, attempt + 1)
            if "429" in str(exc) or "RESOURCE_EXHAUSTED" in str(exc):
                wait = _retry_delay(str(exc))
                if wait <= 20 and attempt < retries:        # per-minute limit: wait it out once
                    time.sleep(wait + 1)
                    continue
                BLOCKED[model] = time.monotonic() + min(wait, 3600)
                break
            time.sleep(min(2 ** attempt, 4))
    return None


def generate_json(prompt: str, system: Optional[str] = None, timeout_s: float = 20.0, retries: int = 2) -> Optional[dict]:
    """Text in, JSON out (LLM_MODEL). None when no LLM is configured or the call fails."""
    if not settings.llm_enabled:
        return None
    return _call(settings.llm_model, prompt, None, system, retries)


def vision_json(prompt: str, image_jpg: bytes, retries: int = 2) -> Optional[dict]:
    """Image + text in, JSON out (VLM_MODEL)."""
    if not settings.vlm_enabled:
        return None
    return _call(settings.vlm_model, prompt, image_jpg, None, retries)


def model_label() -> str:
    return f"{provider()}:{settings.llm_model}" if settings.llm_enabled else "template"
