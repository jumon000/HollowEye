"""Typed query tools: parameterised SQL only (the LLM/router never writes SQL)."""
from __future__ import annotations
from datetime import datetime
from app.config import settings
from app.timeutil import hhmm, to_local


class Tools:
    def __init__(self, store) -> None:
        self.store = store

    def query_events(self, object_type=None, subtype=None, zone=None, start=None, end=None, attrs=None, limit=50):
        return self.store.query_events(object_type=object_type, subtype=subtype, zone=zone, start=start, end=end, attrs=attrs, limit=limit)

    def query_alerts(self, severity=None, start=None, end=None, limit=50):
        return self.store.query_alerts(severity=severity, start=start, end=end, limit=limit)

    def track_history(self, track_id: str):
        return self.store.track_history(track_id)

    def semantic_search(self, text: str, k: int = 10, start=None, end=None):
        return self.store.semantic_search(text, k, start, end)

    def object_counts(self, start=None, end=None):
        return self.store.object_counts(start, end)

    def video_summary(self, video_id: str | None = None):
        return [v for v in self.store.videos() if not video_id or v["video_id"] == video_id]

    def visits(self, events: list[dict]) -> list[list[dict]]:
        """Group a vehicle's events into visits (gap > VISIT_GAP_S starts a new one)."""
        groups: list[list[dict]] = []
        last = None
        for e in sorted(events, key=lambda e: e["ts"]):
            t = datetime.fromisoformat(e["ts"])
            if last is None or (t - last).total_seconds() > settings.visit_gap_s:
                groups.append([])
            groups[-1].append(e)
            last = t
        return groups
