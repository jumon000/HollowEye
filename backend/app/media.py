"""Durable frame images. Render's disk is wiped on every restart, so a frame JPG that only lives in static/frames is lost
while its database row (and image_url) survives -> a black frame in the UI. When SUPABASE_URL + SUPABASE_SERVICE_KEY are
set, each JPG is also uploaded to the Supabase Storage bucket STORAGE_BUCKET and the frame row points at its public URL.
Without them, nothing changes: frames are served from static/frames (local dev, tests).

Showcase, text-sim and synthetic frames are NOT uploaded: they are rebuilt from the repo at every boot."""
from __future__ import annotations
import logging
import time
from typing import Optional

import httpx

from app.config import settings

log = logging.getLogger("media")


def enabled() -> bool:
    return bool(settings.supabase_url and settings.supabase_service_key and settings.storage_bucket)


def auth_headers() -> dict:
    """New-style keys (sb_secret_...) are not JWTs: they go in `apikey` only; a Bearer copy is rejected as an invalid JWT.
    Legacy service_role keys (JWTs, eyJ...) go in both headers."""
    key = settings.supabase_service_key
    return {"apikey": key} if key.startswith("sb_") else {"apikey": key, "Authorization": f"Bearer {key}"}


def object_path(video_id: str, name: str) -> str:
    return f"{video_id}/{name}"


def public_url(path: str) -> str:
    return f"{settings.supabase_url.rstrip('/')}/storage/v1/object/public/{settings.storage_bucket}/{path}"


def upload_jpg(video_id: str, name: str, data: bytes, client: Optional[httpx.Client] = None) -> Optional[str]:
    """Upload (overwrite) one JPG; return its public URL, or None if storage is off or every attempt failed.
    The caller keeps the local /static URL on None, so an upload problem never loses a frame."""
    if not enabled():
        return None
    path = object_path(video_id, name)
    url = f"{settings.supabase_url.rstrip('/')}/storage/v1/object/{settings.storage_bucket}/{path}"
    headers = {**auth_headers(), "Content-Type": "image/jpeg", "x-upsert": "true", "Cache-Control": "max-age=31536000"}
    own = client is None
    c = client or httpx.Client(timeout=settings.storage_timeout_s)
    try:
        for attempt in range(3):
            try:
                r = c.post(url, content=data, headers=headers)
                if r.status_code < 300:
                    return public_url(path)
                if r.status_code < 500 and r.status_code != 429:      # auth / bucket / path problem: retrying will not help
                    log.error("storage upload %s failed: %s %s", path, r.status_code, r.text[:200])
                    return None
                log.warning("storage upload %s: %s, retrying", path, r.status_code)
            except httpx.HTTPError as e:
                log.warning("storage upload %s: %s, retrying", path, e)
            time.sleep(0.5 * 2 ** attempt)
        log.error("storage upload %s failed after retries", path)
        return None
    finally:
        if own:
            c.close()


def upload_file(video_id: str, name: str, local_path: str) -> Optional[str]:
    try:
        with open(local_path, "rb") as fh:
            data = fh.read()
    except OSError as e:
        log.error("cannot read %s for upload: %s", local_path, e)
        return None
    return upload_jpg(video_id, name, data)
