"""Guard authorisation from roster, shift, zone permission and a trusted access event. Never from appearance.
A badge scan is linked to a track only when exactly ONE person track is in that zone at that time; anything ambiguous or
conflicting is `unknown`."""
from __future__ import annotations
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

import yaml

from app.config import settings

ROSTER = Path(__file__).resolve().parent.parent.parent.parent / "inputs" / "roster" / "roster.yaml"
TRUSTED = {"badge_scan", "access_event", "patrol_device", "supervisor"}
LINK_WINDOW_S = 180


@dataclass
class AuthorizationResult:
    status: str = "not_verified"               # verified | not_verified | expired | unknown
    role: Optional[str] = None
    allowed_for_zone: Optional[bool] = None
    valid_at_timestamp: Optional[bool] = None
    evidence: list[str] = field(default_factory=list)
    personnel_id: Optional[str] = None


def _aware(v) -> datetime:
    d = v if isinstance(v, datetime) else datetime.fromisoformat(str(v))
    return d if d.tzinfo else d.replace(tzinfo=settings.tz)


class AuthorizationService:
    def __init__(self, personnel: list[dict] | None = None, observations: list[dict] | None = None, routes: list[dict] | None = None) -> None:
        self.personnel = {p["id"]: p for p in personnel or []}
        self.observations = list(observations or [])
        self.routes = routes or []

    @classmethod
    def load(cls, path: Path = ROSTER) -> "AuthorizationService":
        d = yaml.safe_load(path.read_text(encoding="utf-8")) if path.exists() else {}
        d = d or {}
        return cls(d.get("personnel"), d.get("access_events"), d.get("patrol_routes"))

    def route_zones(self) -> list[list[str]]:
        return [[c["zone"] for c in r.get("checkpoints", [])] for r in self.routes if r.get("active", True)]

    def add_observation(self, personnel_id: str, zone: str, at, evidence_type: str = "badge_scan", video_id: str = "") -> None:
        if evidence_type not in TRUSTED:
            raise ValueError(f"evidence_type must be one of {sorted(TRUSTED)}")
        if personnel_id not in self.personnel:
            raise ValueError(f"unknown personnel {personnel_id!r}")
        self.observations.append({"personnel_id": personnel_id, "zone": zone, "at": at, "type": evidence_type, "video_id": video_id})

    def on_shift(self, person: dict, ts: datetime) -> bool:
        lt = ts.astimezone(settings.tz)
        hhmm = lt.strftime("%H:%M")
        for s in person.get("shifts", []):
            a, b = s["start"], s["end"]
            if (a <= hhmm < b) if a < b else (hhmm >= a or hhmm < b):
                return True
        return False

    def evaluate(self, ts: datetime, zone: str, video_id: str, people_in_zone: int) -> AuthorizationResult:
        near = [o for o in self.observations if o["zone"] == zone and o.get("video_id") in ("", None, video_id)
                and timedelta(seconds=-LINK_WINDOW_S) <= ts - _aware(o["at"]) <= timedelta(seconds=LINK_WINDOW_S)]
        if not near:
            return AuthorizationResult()
        ids = {o["personnel_id"] for o in near}
        if len(ids) != 1 or people_in_zone != 1:
            return AuthorizationResult(status="unknown", evidence=["ambiguous_access_events"])
        pid = ids.pop()
        p = self.personnel.get(pid)
        if p is None or not p.get("active", True):
            return AuthorizationResult(status="unknown", evidence=["inactive_or_unknown_record"])
        shift, allowed = self.on_shift(p, ts), zone in p.get("zones", [])
        ev = [near[0]["type"]] + (["active_shift"] if shift else []) + (["zone_permission"] if allowed else [])
        status = "verified" if shift else "expired"
        return AuthorizationResult(status=status, role=p.get("role"), allowed_for_zone=allowed, valid_at_timestamp=shift, evidence=ev, personnel_id=pid)
