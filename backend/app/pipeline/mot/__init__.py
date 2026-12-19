"""Real multi-object tracking: detections from consecutive frames -> temporary, session-scoped track ids."""
from app.pipeline.mot.models import TrackObservation, TrackSnapshot
from app.pipeline.mot.tracker import MultiObjectTracker, make_tracker

__all__ = ["MultiObjectTracker", "make_tracker", "TrackObservation", "TrackSnapshot"]
