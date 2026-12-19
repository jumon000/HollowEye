from __future__ import annotations
from typing import Any, Literal, Optional, Union
import yaml
from pydantic import BaseModel, Field, field_validator

ALLOWED_FIELDS = {"dwell_seconds", "visits_today", "seconds_since_first_seen", "is_night", "zone_is_restricted", "action",
                  "behavior_label", "movement_score", "movement_distance", "observation_coverage", "track_confidence",
                  "authorization_status", "authorized_role", "authorized_for_zone", "on_valid_shift", "patrol_route_match",
                  "checkpoint_confirmed", "track_lost", "people_in_zone", "guard_absent_seconds"}
OPS = {"==", "!=", ">", ">=", "<", "<=", "in"}


class Condition(BaseModel):
    field: str
    op: str
    value: Any

    @field_validator("op")
    @classmethod
    def _op(cls, v: str) -> str:
        if v not in OPS:
            raise ValueError(f"unknown operator {v!r}")
        return v

    @field_validator("field")
    @classmethod
    def _field(cls, v: str) -> str:
        if v not in ALLOWED_FIELDS and not v.startswith("attrs."):
            raise ValueError(f"unknown condition field {v!r}")
        return v


class On(BaseModel):
    object_type: str = "*"
    zone: Union[str, list[str]] = "*"
    subtype: Optional[str] = None


class Context(BaseModel):
    model_config = {"extra": "forbid"}
    exclude_if: Optional[Literal["verified_authorized_guard"]] = None


class Rule(BaseModel):
    id: str
    name: str = ""
    type: Literal["presence", "absence"] = "presence"
    on: On
    active: Optional[str] = None                 # "22:00-05:00" (local), default all day
    when: list[Condition] = Field(default_factory=list)
    severity: Literal["low", "medium", "high", "critical"] = "medium"
    severity_night: Optional[Literal["low", "medium", "high", "critical"]] = None
    cooldown_s: int = 600
    expect_within_s: Optional[int] = None         # absence rules
    require_observed: bool = False                # absence: only time the zone was actually being watched counts
    context: Context = Field(default_factory=Context)
    message: str
    recommendation: str = ""
    requires: list[str] = Field(default_factory=list)
    version: int = 1
    status: str = "active"

    def zones(self) -> list[str]:
        return self.on.zone if isinstance(self.on.zone, list) else [self.on.zone]

    def hours(self) -> set[int]:
        """Hours (0-23, property-local) in which this rule is active."""
        if not self.active:
            return set(range(24))
        a, b = self.active.split("-")
        h1, h2 = int(a.split(":")[0]), int(b.split(":")[0])
        if h1 == h2:
            return set(range(24))
        return set(range(h1, h2)) if h1 < h2 else set(range(h1, 24)) | set(range(0, h2))


def normalize_spec(r: dict) -> dict:
    """YAML 1.1 parses a bare `on:` key as boolean True - map it back."""
    r = dict(r)
    if True in r:
        r["on"] = r.pop(True)
    return r


def load_rules(path: str) -> list[Rule]:
    with open(path, encoding="utf-8") as fh:
        data = yaml.safe_load(fh) or []
    return [Rule(**normalize_spec(r)) for r in data]
