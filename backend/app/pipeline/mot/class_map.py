"""Detector class names -> the project's OBJECT_TYPES / subtype vocabulary. Unsupported classes are logged once and dropped."""
from __future__ import annotations
import logging
from typing import Optional

log = logging.getLogger("mot")
CLASS_MAP: dict[str, tuple[str, Optional[str]]] = {
    "person": ("person", None), "car": ("vehicle", "car"), "truck": ("vehicle", "truck"), "bus": ("vehicle", "bus"),
    "motorcycle": ("vehicle", "motorcycle"), "bicycle": ("vehicle", "bicycle"), "boat": ("vehicle", "boat"),
    "bird": ("animal", "bird"), "cat": ("animal", "cat"), "dog": ("animal", "dog"),
    "backpack": ("package", "backpack"), "handbag": ("package", "handbag"), "suitcase": ("package", "suitcase"),
}
_seen: set[str] = set()


def map_class(name: str) -> Optional[tuple[str, Optional[str]]]:
    hit = CLASS_MAP.get(name)
    if hit is None and name not in _seen:
        _seen.add(name)
        log.info("unsupported detector class %r ignored", name)
    return hit
