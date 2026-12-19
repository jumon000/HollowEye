"""Version of the seed data: when nothing that produces it has changed, a restart keeps the database as it is."""
from __future__ import annotations
import hashlib
from pathlib import Path

from app.config import settings

BASE = Path(__file__).resolve().parent.parent
SOURCES = ["app/**/*.py", "sql/*.sql", "showcase/*/manifest.json", "../inputs/text_frames/*.txt", "../inputs/rules/*.yaml", "../inputs/roster/*.yaml"]


def seed_version() -> str:
    h = hashlib.sha256(f"{settings.embed_model}|{bool(settings.google_api_key)}|{settings.llm_model}".encode())
    for pattern in SOURCES:
        for p in sorted(BASE.glob(pattern)):
            if p.parent.name == "agent":                  # chat code does not change what gets seeded
                continue
            h.update(p.read_bytes().replace(b"\r\n", b"\n"))
    return h.hexdigest()[:16]
