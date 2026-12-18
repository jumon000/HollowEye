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
    allowed_origins: str = field(default_factory=lambda: os.environ.get("ALLOWED_ORIGINS", "*"))

    @property
    def tz(self) -> timezone:
        return timezone(timedelta(minutes=self.tz_offset_min))

    @property
    def llm_enabled(self) -> bool:
        return bool(self.google_api_key and self.llm_model)


settings = Settings()
