"""Message contracts between the decoder, the VLM workers and the ordered consumer."""
from __future__ import annotations
from dataclasses import dataclass
from datetime import datetime
from typing import Optional


@dataclass
class FrameRef:                      # frames queue
    job_id: str
    video_id: str
    seq: int                         # order among KEPT frames: 0..n-1, no gaps
    raw_idx: int                     # sample index in the clip (drives telemetry and the stored frame's seq)
    jpg_path: str
    phash: str
    ts: datetime
    zone: str
    lat: float
    lon: float
    alt_m: float
    tracks: Optional[list] = None     # tracker output for this frame when the MOT stream is on


@dataclass
class IntentMsg:                     # intents stream
    job_id: str
    video_id: str
    seq: int
    frame_ref: FrameRef
    intent: Optional[dict]           # {description, objects[], scene}; None when dead-lettered
    error: Optional[str] = None
    vlm_ms: Optional[int] = None
    cached: bool = False


@dataclass
class EndOfStream:                   # sentinel from the decoder; carries the number of kept frames
    job_id: str
    total: int
