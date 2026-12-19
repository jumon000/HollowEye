from __future__ import annotations
from datetime import datetime
from typing import Any, Optional
from pydantic import BaseModel, Field


class Frame(BaseModel):
    video_id: str
    seq: int
    ts: datetime
    zone: str
    lat: Optional[float] = None
    lon: Optional[float] = None
    alt_m: Optional[float] = None
    image_url: Optional[str] = None
    description: str
    vlm_json: dict[str, Any] = Field(default_factory=dict)
    source: str = "text_sim"
    frame_id: Optional[int] = None


class EventDraft(BaseModel):
    ts: datetime
    frame_id: Optional[int] = None
    video_id: str = ""
    object_type: str
    subtype: Optional[str] = None
    zone: str
    action: Optional[str] = None
    attrs: dict[str, Any] = Field(default_factory=dict)
    track_id: str = ""
    hint: Optional[str] = None          # box-tracker id from the detector (same object across consecutive frames)
    bbox: Optional[list[float]] = None  # normalised x1,y1,x2,y2 when the frame came from the detector


class AlertDraft(BaseModel):
    ts: datetime
    rule_id: Optional[str] = None
    rule_version: Optional[int] = None
    kind: str = "rule"          # rule | anomaly
    severity: str = "low"
    track_id: Optional[str] = None
    frame_id: Optional[int] = None
    zone: Optional[str] = None
    message: str = ""
    recommendation: Optional[str] = None
    reasoning: Optional[str] = None
    reasoning_source: Optional[str] = None   # llm | heuristic
    is_info: bool = False


class TrackView(BaseModel):
    track_id: str
    object_type: str
    zone: str
    action: Optional[str]
    attrs: dict[str, Any]
    dwell_seconds: float
    visits_today: int
    seconds_since_first_seen: float
    is_night: bool
    zone_is_restricted: bool
    hour: int
