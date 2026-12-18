"""All thresholds, model names and secrets come from the environment (see .env.example)."""
import os
from dataclasses import dataclass, field
from datetime import timedelta, timezone


def _f(name: str, default: float) -> float:
    return float(os.environ.get(name, default))


@dataclass
class Settings:
    sample_fps: float = field(default_factory=lambda: _f("SAMPLE_FPS", 1))
    phash_threshold: int = field(default_factory=lambda: int(_f("PHASH_THRESHOLD", 6)))
    track_gap_s: int = field(default_factory=lambda: int(_f("TRACK_GAP_S", 900)))        # weak-signature re-ID window
    reid_window_s: int = field(default_factory=lambda: int(_f("REID_WINDOW_S", 86400)))   # strong-signature re-ID window
    visit_gap_s: int = field(default_factory=lambda: int(_f("VISIT_GAP_S", 600)))
    anomaly_threshold: float = field(default_factory=lambda: _f("ANOMALY_THRESHOLD", 2.0))
    tz_offset_min: int = field(default_factory=lambda: int(_f("TZ_OFFSET_MIN", 330)))      # property-local tz (IST)
    night_start: int = 22
    night_end: int = 5
    db_path: str = field(default_factory=lambda: os.environ.get("DB_PATH", ":memory:"))
    google_api_key: str = field(default_factory=lambda: os.environ.get("GOOGLE_API_KEY", ""))
    vlm_model: str = field(default_factory=lambda: os.environ.get("VLM_MODEL", ""))
    llm_model: str = field(default_factory=lambda: os.environ.get("LLM_MODEL", ""))
    embed_model: str = field(default_factory=lambda: os.environ.get("EMBED_MODEL", ""))
    # streaming ingest (STREAMING_INGEST.md)
    vlm_concurrency: int = field(default_factory=lambda: int(_f("VLM_CONCURRENCY", 6)))
    frames_queue_max: int = field(default_factory=lambda: int(_f("FRAMES_QUEUE_MAX", 16)))
    queue_backend: str = field(default_factory=lambda: os.environ.get("QUEUE_BACKEND", "asyncio"))
    redis_url: str = field(default_factory=lambda: os.environ.get("REDIS_URL", ""))
    reorder_timeout_s: float = field(default_factory=lambda: _f("REORDER_TIMEOUT_S", 10))
    motion_threshold: float = field(default_factory=lambda: _f("MOTION_THRESHOLD", 0))     # 0 = motion gate off
    vlm_max_retries: int = field(default_factory=lambda: int(_f("VLM_MAX_RETRIES", 3)))
    vlm_backoff_s: float = field(default_factory=lambda: _f("VLM_BACKOFF_S", 0.3))
    side_task_concurrency: int = field(default_factory=lambda: int(_f("SIDE_TASK_CONCURRENCY", 8)))
    max_active_jobs: int = field(default_factory=lambda: int(_f("MAX_ACTIVE_JOBS", 2)))
    max_upload_mb: int = field(default_factory=lambda: int(_f("MAX_UPLOAD_MB", 50)))
    max_clip_seconds: int = field(default_factory=lambda: int(_f("MAX_CLIP_SECONDS", 120)))
    allowed_origins: str = field(default_factory=lambda: os.environ.get("ALLOWED_ORIGINS", "*"))

    @property
    def tz(self) -> timezone:
        return timezone(timedelta(minutes=self.tz_offset_min))

    @property
    def llm_enabled(self) -> bool:
        return bool(self.google_api_key and self.llm_model)


settings = Settings()
