"""Statistical layer: how rare is this object type in this zone at this hour, given the baseline."""
from __future__ import annotations
import math
from app.config import settings
from app.models import EventDraft
from app.pipeline.tracker import local
from app.zones import OBJECT_TYPES


class AnomalyScorer:
    def __init__(self, store, threshold: float | None = None) -> None:
        self.store = store
        self.threshold = settings.anomaly_threshold if threshold is None else threshold
        self._cache: dict[tuple[str, int], dict[str, int]] = {}

    def _counts(self, zone: str, hour: int) -> dict[str, int]:
        k = (zone, hour)
        if k not in self._cache:
            self._cache[k] = self.store.baseline_counts(zone, hour)
        return self._cache[k]

    def rarity(self, ev: EventDraft) -> tuple[float, int, int]:
        h = local(ev.ts).hour
        counts = self._counts(ev.zone, h)
        total = sum(counts.values())
        c = counts.get(ev.object_type, 0)
        return -math.log((c + 1) / (total + len(OBJECT_TYPES))), c, total

    def is_anomalous(self, ev: EventDraft) -> tuple[bool, float]:
        r, c, total = self.rarity(ev)
        # only flag types never (or almost never) seen at this zone-hour, and only where the baseline has history
        return (c == 0 and total > 0 and r > self.threshold), r

    def invalidate(self) -> None:
        self._cache.clear()
