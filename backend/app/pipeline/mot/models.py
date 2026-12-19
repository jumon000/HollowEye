from __future__ import annotations
from datetime import datetime
from typing import Optional
from pydantic import BaseModel


class TrackObservation(BaseModel):
    camera_id: str
    tracking_session_id: str
    tracker_id: str                         # local to (camera, session): NOT a person's identity
    object_type: str
    subtype: Optional[str] = None
    bbox: list[float]                       # normalised x1,y1,x2,y2
    center: list[float]
    confidence: float
    ts: datetime
    frame_seq: int                          # tracking_seq: independent of the VLM stream's seq
    disp: Optional[list[float]] = None      # camera-compensated movement since the last frame, in box diagonals

    @property
    def track_key(self) -> str:
        return f"{self.camera_id}:{self.tracking_session_id}:{self.tracker_id}"


class TrackSnapshot(BaseModel):
    track_key: str
    tracker_id: str
    object_type: str
    subtype: Optional[str] = None
    first_seen: datetime
    last_seen: datetime
    observations: int = 1
    status: str = "active"                  # active | lost | expired
