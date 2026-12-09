"""Settings from environment variables (no secrets in code). See app/.env.example."""
import os
from dataclasses import dataclass, field
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]


@dataclass
class Settings:
    data_dir: Path = field(default_factory=lambda: Path(os.getenv("AGRINEXA_DATA_DIR", "C:/AgriNexaData")))
    db_url: str = field(default_factory=lambda: os.getenv("AGRINEXA_DB_URL", ""))
    model_run: Path = field(default_factory=lambda: Path(os.getenv(
        "AGRINEXA_F1_MODEL_RUN", "C:/AgriNexaData/runs/feature1/frcnn_mbv3_v4")))
    sex_model_run: Path = field(default_factory=lambda: Path(os.getenv(
        "AGRINEXA_F1_SEX_RUN", "C:/AgriNexaData/runs/feature1/sex_classifier_v2")))  # Stage-2 male/female (beta)
    # Module 5 (Plantation Network & Edge) is switched off for now; set AGRINEXA_ENABLE_MODULE_5=1 to restore it.
    enable_module_5: bool = field(default_factory=lambda: os.getenv("AGRINEXA_ENABLE_MODULE_5", "0") == "1")
    ml_dir: Path = field(default_factory=lambda: REPO / "ml" / "feature1")
    frontend_dir: Path = field(default_factory=lambda: REPO / "app" / "web" / "dist")  # built React app (npm run build)
    max_upload_mb: int = field(default_factory=lambda: int(os.getenv("AGRINEXA_MAX_UPLOAD_MB", "200")))
    session_hours: int = field(default_factory=lambda: int(os.getenv("AGRINEXA_SESSION_HOURS", "12")))
    video_stride: int = field(default_factory=lambda: int(os.getenv("AGRINEXA_VIDEO_STRIDE", "5")))
    max_video_seconds: int = field(default_factory=lambda: int(os.getenv("AGRINEXA_MAX_VIDEO_SECONDS", "180")))
    # Weather context (Open-Meteo). Sends the estate's latitude/longitude to Open-Meteo - approved by the user 2026-12-01.
    # The free API is for non-commercial use; for commercial use set AGRINEXA_OPENMETEO_API_KEY (paid plan).
    weather_enabled: bool = field(default_factory=lambda: os.getenv("AGRINEXA_WEATHER", "1") == "1")
    openmeteo_api_key: str = field(default_factory=lambda: os.getenv("AGRINEXA_OPENMETEO_API_KEY", ""))
    # Self-learning loop (retraining from expert-verified reviews)
    retrain_data_classes: tuple = field(default_factory=lambda: tuple(os.getenv("AGRINEXA_RETRAIN_DATA_CLASSES", "real").split(",")))
    base_dataset: Path = field(default_factory=lambda: Path(os.getenv("AGRINEXA_F1_BASE_DATASET", "C:/AgriNexaData/datasets/d1_flower_v1")))
    runs_dir: Path = field(default_factory=lambda: Path(os.getenv("AGRINEXA_F1_RUNS_DIR", "C:/AgriNexaData/runs/feature1")))
    d1_videos: Path = field(default_factory=lambda: Path(os.getenv("AGRINEXA_D1_VIDEOS", "C:/PalmVisionData/raw/d1_fruits_kalimantan/videos")))
    d1_video_names: Path = field(default_factory=lambda: REPO / "reports" / "phase1" / "d1_videos.json")
    load_model: bool = field(default_factory=lambda: os.getenv("AGRINEXA_LOAD_MODEL", "1") == "1")  # set 0 on <1GB tiers or tests with fake detector

    def __post_init__(self):
        if not self.db_url:
            self.db_url = f"sqlite:///{(self.data_dir / 'agrinexa.db').as_posix()}"
        self.media_dir = self.data_dir / "media"
        self.crop_dir = self.data_dir / "crops"
