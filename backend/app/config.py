"""All thresholds, model names and secrets come from the environment (see .env.example)."""
import os
from dataclasses import dataclass, field
from datetime import timedelta, timezone
from pathlib import Path


def _f(name: str, default: float) -> float:
    return float(os.environ.get(name, default))


@dataclass
class Settings:
    sample_fps: float = field(default_factory=lambda: _f("SAMPLE_FPS", 1))
    sample_max_width: int = field(default_factory=lambda: int(_f("SAMPLE_MAX_WIDTH", 1280)))   # detector works on this resolution
    phash_threshold: int = field(default_factory=lambda: int(_f("PHASH_THRESHOLD", 6)))
    dedup_local: float = field(default_factory=lambda: _f("DEDUP_LOCAL", 14))     # max per-block grey change that still counts as "same frame"
    track_gap_s: int = field(default_factory=lambda: int(_f("TRACK_GAP_S", 900)))        # weak-signature re-ID window
    reid_window_s: int = field(default_factory=lambda: int(_f("REID_WINDOW_S", 86400)))   # strong-signature re-ID window
    visit_gap_s: int = field(default_factory=lambda: int(_f("VISIT_GAP_S", 600)))
    anomaly_threshold: float = field(default_factory=lambda: _f("ANOMALY_THRESHOLD", 2.0))
    tz_offset_min: int = field(default_factory=lambda: int(_f("TZ_OFFSET_MIN", 330)))      # property-local tz (IST)
    night_start: int = 22
    night_end: int = 5
    db_path: str = field(default_factory=lambda: os.environ.get("DB_PATH", ":memory:"))
    database_url: str = field(default_factory=lambda: os.environ.get("DATABASE_URL", ""))   # Postgres + pgvector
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
    # multi-object tracking, behaviour and authorisation (CONTEXT_UPDATE_MOT_CONTEXT.md). All thresholds are tunable.
    tracking_enabled: bool = field(default_factory=lambda: os.environ.get("TRACKING_ENABLED", "off").lower() in ("on", "1", "true"))
    tracking_fps: float = field(default_factory=lambda: _f("TRACKING_FPS", 5))
    tracker_backend: str = field(default_factory=lambda: os.environ.get("TRACKER_BACKEND", "botsort"))
    tracking_confidence: float = field(default_factory=lambda: _f("TRACKING_CONFIDENCE", 0.25))
    track_lost_grace_s: float = field(default_factory=lambda: _f("TRACK_LOST_GRACE_S", 45))
    stationary_score: float = field(default_factory=lambda: _f("STATIONARY_SCORE", 0.15))       # mean movement, box diagonals per sample
    crossing_straightness: float = field(default_factory=lambda: _f("CROSSING_STRAIGHTNESS", 0.75))
    crossing_distance: float = field(default_factory=lambda: _f("CROSSING_DISTANCE", 2.0))      # box diagonals of net travel
    zone_watch_gap_s: int = field(default_factory=lambda: int(_f("ZONE_WATCH_GAP_S", 900)))     # drone away longer than this -> watch restarts
    allowed_origins: str = field(default_factory=lambda: os.environ.get("ALLOWED_ORIGINS", "*"))
    # durable frame images (app/media.py): Supabase Storage. Empty -> frames stay on local disk only.
    supabase_url: str = field(default_factory=lambda: os.environ.get("SUPABASE_URL", ""))
    supabase_service_key: str = field(default_factory=lambda: os.environ.get("SUPABASE_SERVICE_KEY", ""))
    storage_bucket: str = field(default_factory=lambda: os.environ.get("STORAGE_BUCKET", "holloweye"))
    storage_timeout_s: float = field(default_factory=lambda: _f("STORAGE_TIMEOUT_S", 20))
    # object detection (app/cv): auto = YOLO if the ONNX weights exist, else the Gemini/mock describer
    detector: str = field(default_factory=lambda: os.environ.get("DETECTOR", "auto"))           # auto | yolo | vlm | mock
    detector_weights: str = field(default_factory=lambda: os.environ.get(
        "DETECTOR_WEIGHTS", str(Path(__file__).resolve().parent.parent / "models" / "yolo11s.onnx")))
    det_conf: float = field(default_factory=lambda: _f("DET_CONF", 0.35))
    det_conf_night: float = field(default_factory=lambda: _f("DET_CONF_NIGHT", 0.20))
    det_tiles: str = field(default_factory=lambda: os.environ.get("DET_TILES", "auto"))         # auto | on | off
    det_tile_size: int = field(default_factory=lambda: int(_f("DET_TILE_SIZE", 640)))
    det_enrich: str = field(default_factory=lambda: os.environ.get("DET_ENRICH", "auto"))       # auto | on | off (VLM labels the YOLO boxes)
    # LLM provider: gemini (GOOGLE_API_KEY) or any OpenAI-compatible endpoint (OPENAI_API_KEY + OPENAI_BASE_URL)
    llm_provider: str = field(default_factory=lambda: os.environ.get("LLM_PROVIDER", ""))
    openai_api_key: str = field(default_factory=lambda: os.environ.get("OPENAI_API_KEY", ""))
    openai_base_url: str = field(default_factory=lambda: os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1"))
    llm_timeout_s: float = field(default_factory=lambda: _f("LLM_TIMEOUT_S", 30))
    hint_window_s: int = field(default_factory=lambda: int(_f("HINT_WINDOW_S", 90)))
    agent_mode: str = field(default_factory=lambda: os.environ.get("AGENT_MODE", "auto"))       # auto | router | llm
    agent_max_steps: int = field(default_factory=lambda: int(_f("AGENT_MAX_STEPS", 5)))

    @property
    def tz(self) -> timezone:
        return timezone(timedelta(minutes=self.tz_offset_min))

    @property
    def llm_provider_resolved(self) -> str:
        if self.llm_provider in ("gemini", "openai"):
            return self.llm_provider if (self.google_api_key if self.llm_provider == "gemini" else self.openai_api_key) else ""
        return "gemini" if self.google_api_key else "openai" if self.openai_api_key else ""

    @property
    def llm_enabled(self) -> bool:
        return bool(self.llm_provider_resolved and self.llm_model)

    @property
    def vlm_enabled(self) -> bool:
        return bool(self.llm_provider_resolved and self.vlm_model)


settings = Settings()
