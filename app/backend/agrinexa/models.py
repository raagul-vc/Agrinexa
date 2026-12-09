"""Shared AgriNexa data model.

Common context (all features): User, Session, Estate, Block, Palm, Media, ModelVersion, AuditLog.
Feature 1 (pollination intelligence): Observation, Detection, DetectionReview, ObservationReview.
Every record that carries plantation data has a `data_class` so real, demo and test data never mix.
"""
from datetime import date, datetime, timezone

from sqlalchemy import (JSON, Boolean, Date, DateTime, Float, ForeignKey, Integer, String, Text,
                        UniqueConstraint)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base

DATA_CLASSES = ("real", "demo", "test")
# Four distinct roles. Admin: everything. Manager: plantation manager - reviews M1-M3 solutions, assigns
# inspections to workers, verifies. Agronomist: plant & flower expert - M1 expert review, DRIS / leaf labs,
# conditions thresholds, second-person verification. Worker: assigned tasks, captures, census, field record.
# Older databases store workers as "field"; that value is still read and is normalised to "worker".
ROLES = ("admin", "manager", "agronomist", "worker")
ROLE_ALIASES = {"field": "worker"}
ROLE_LABELS = {"admin": "Admin", "manager": "Manager", "agronomist": "Agronomist", "worker": "Worker", "field": "Worker"}
WORKER_DB_ROLES = ("worker", "field")
# Specialist worker teams (worker role only). Module 3 bundles a block's solutions per team and Module 4 lists only
# that team's workers when assigning. "general" workers are multi-skill and are listed when no team is requested.
WORKER_TEAMS = {"pollination": "Pollination team", "nutrition": "Nutrition & soil team",
                "field_health": "Water & crop health team", "general": "General / all teams"}
CAPTURE_SOURCES = ("upload", "camera", "meta_glasses")
SEX_CLASSES = ("female", "male", "male_dead", "other")


def normalise_role(role: str) -> str:
    r = (role or "").strip().lower()
    return ROLE_ALIASES.get(r, r)
REVIEW_LABELS = ("male_inflorescence", "female_inflorescence", "inflorescence_unsure", "young_bunch",
                 "abnormal_bunch", "dried_or_rotten_inflorescence", "not_inflorescence", "not_sure")
STAGES = ("pre_anthesis", "anthesis", "post_anthesis", "not_sure")


def now():
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True)
    full_name: Mapped[str] = mapped_column(String(128), default="")
    password_hash: Mapped[str] = mapped_column(String(256))
    role: Mapped[str] = mapped_column(String(16))
    team: Mapped[str | None] = mapped_column(String(32), nullable=True)   # WORKER_TEAMS key, workers only
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class SessionToken(Base):
    __tablename__ = "sessions"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    user: Mapped[User] = relationship()


class Estate(Base):
    __tablename__ = "estates"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(128), unique=True)
    region: Mapped[str] = mapped_column(String(128), default="")
    country: Mapped[str] = mapped_column(String(64), default="")
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    data_class: Mapped[str] = mapped_column(String(8), default="real")
    blocks: Mapped[list["Block"]] = relationship(back_populates="estate", cascade="all, delete-orphan")


class Block(Base):
    __tablename__ = "blocks"
    __table_args__ = (UniqueConstraint("estate_id", "code"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    estate_id: Mapped[int] = mapped_column(ForeignKey("estates.id", ondelete="CASCADE"))
    code: Mapped[str] = mapped_column(String(64))
    planting_year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    area_ha: Mapped[float | None] = mapped_column(Float, nullable=True)
    estate: Mapped[Estate] = relationship(back_populates="blocks")


class Palm(Base):
    __tablename__ = "palms"
    __table_args__ = (UniqueConstraint("block_id", "tag"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    block_id: Mapped[int] = mapped_column(ForeignKey("blocks.id", ondelete="CASCADE"))
    tag: Mapped[str] = mapped_column(String(64))
    block: Mapped[Block] = relationship()


class Media(Base):
    __tablename__ = "media"
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(8))  # image | video
    original_name: Mapped[str] = mapped_column(String(256))
    path: Mapped[str] = mapped_column(String(512))  # relative to data_dir
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    size_bytes: Mapped[int] = mapped_column(Integer)
    width: Mapped[int] = mapped_column(Integer)
    height: Mapped[int] = mapped_column(Integer)
    duration_s: Mapped[float | None] = mapped_column(Float, nullable=True)
    frames: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class ModelVersion(Base):
    __tablename__ = "model_versions"
    id: Mapped[int] = mapped_column(primary_key=True)
    feature: Mapped[str] = mapped_column(String(32))
    name: Mapped[str] = mapped_column(String(128), unique=True)
    status: Mapped[str] = mapped_column(String(16), default="prototype")  # prototype | validated | retired
    checkpoint_sha256: Mapped[str] = mapped_column(String(64))
    settings: Mapped[dict] = mapped_column(JSON, default=dict)  # thresholds, tracker params
    metrics: Mapped[dict] = mapped_column(JSON, default=dict)   # measured test metrics
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    run_dir: Mapped[str | None] = mapped_column(String(512), nullable=True)   # folder with best.pt + evaluation files
    lifecycle: Mapped[str] = mapped_column(String(12), default="active")      # candidate | active | retired
    activated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    activated_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    notes: Mapped[str] = mapped_column(Text, default="")


class TrainingJob(Base):
    """A retraining run started by an admin from expert-verified data. Produces a CANDIDATE model only."""
    __tablename__ = "training_jobs"
    id: Mapped[int] = mapped_column(primary_key=True)
    feature: Mapped[str] = mapped_column(String(32), default="feature1")
    status: Mapped[str] = mapped_column(String(12), default="queued")  # queued | running | done | failed
    stage: Mapped[str] = mapped_column(String(40), default="")
    run_name: Mapped[str] = mapped_column(String(128))
    local_dataset: Mapped[str] = mapped_column(String(512))
    data_summary: Mapped[dict] = mapped_column(JSON, default=dict)
    recipe: Mapped[dict] = mapped_column(JSON, default=dict)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    model_version_id: Mapped[int | None] = mapped_column(ForeignKey("model_versions.id"), nullable=True)


class Observation(Base):
    __tablename__ = "f1_observations"
    id: Mapped[int] = mapped_column(primary_key=True)
    estate_id: Mapped[int] = mapped_column(ForeignKey("estates.id"))
    block_id: Mapped[int] = mapped_column(ForeignKey("blocks.id"))
    palm_id: Mapped[int | None] = mapped_column(ForeignKey("palms.id"), nullable=True)
    observed_on: Mapped[date] = mapped_column(Date)
    media_id: Mapped[int] = mapped_column(ForeignKey("media.id"))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    model_version_id: Mapped[int | None] = mapped_column(ForeignKey("model_versions.id"), nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="queued")  # queued | processing | done | failed
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    flower_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    processing_seconds: Mapped[float | None] = mapped_column(Float, nullable=True)
    data_class: Mapped[str] = mapped_column(String(8), default="real")
    notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    source: Mapped[str] = mapped_column(String(16), default="upload")  # upload | camera | meta_glasses
    device_id: Mapped[str] = mapped_column(String(64), default="")
    female_count: Mapped[int | None] = mapped_column(Integer, nullable=True)     # Stage-2 AI counts (persisted)
    male_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    male_dead_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    sex_model: Mapped[str | None] = mapped_column(String(80), nullable=True)
    media: Mapped[Media] = relationship()
    estate: Mapped[Estate] = relationship()
    block: Mapped[Block] = relationship()
    palm: Mapped[Palm | None] = relationship()
    user: Mapped[User] = relationship()
    model_version: Mapped[ModelVersion | None] = relationship()
    detections: Mapped[list["Detection"]] = relationship(back_populates="observation", cascade="all, delete-orphan",
                                                         order_by="Detection.id")


class Detection(Base):
    __tablename__ = "f1_detections"
    id: Mapped[int] = mapped_column(primary_key=True)
    observation_id: Mapped[int] = mapped_column(ForeignKey("f1_observations.id", ondelete="CASCADE"))
    frame_index: Mapped[int] = mapped_column(Integer, default=0)  # 0 for images; video frame for videos
    track_hits: Mapped[int | None] = mapped_column(Integer, nullable=True)  # video: sampled frames in track
    x1: Mapped[float] = mapped_column(Float)
    y1: Mapped[float] = mapped_column(Float)
    x2: Mapped[float] = mapped_column(Float)
    y2: Mapped[float] = mapped_column(Float)
    score: Mapped[float] = mapped_column(Float)
    crop_path: Mapped[str] = mapped_column(String(512))
    predicted_sex: Mapped[str | None] = mapped_column(String(12), nullable=True)   # female | male | male_dead | other
    predicted_sex_prob: Mapped[float | None] = mapped_column(Float, nullable=True)
    whole_frame: Mapped[bool] = mapped_column(Boolean, default=False)  # Stage-2 close-up fallback (no Stage-1 box)
    observation: Mapped[Observation] = relationship(back_populates="detections")
    reviews: Mapped[list["DetectionReview"]] = relationship(cascade="all, delete-orphan")


class DetectionReview(Base):
    __tablename__ = "f1_detection_reviews"
    __table_args__ = (UniqueConstraint("detection_id", "reviewer_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    detection_id: Mapped[int] = mapped_column(ForeignKey("f1_detections.id", ondelete="CASCADE"))
    reviewer_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    label: Mapped[str] = mapped_column(String(40))
    stage: Mapped[str | None] = mapped_column(String(20), nullable=True)
    image_clear: Mapped[bool] = mapped_column(Boolean, default=True)
    notes: Mapped[str] = mapped_column(Text, default="")
    reviewed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    reviewer: Mapped[User] = relationship()


class ObservationReview(Base):
    __tablename__ = "f1_observation_reviews"
    __table_args__ = (UniqueConstraint("observation_id", "reviewer_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    observation_id: Mapped[int] = mapped_column(ForeignKey("f1_observations.id", ondelete="CASCADE"))
    reviewer_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    missed_inflorescences: Mapped[int] = mapped_column(Integer, default=0)
    verified_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    comment: Mapped[str] = mapped_column(Text, default="")
    reviewed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class WeatherDaily(Base):
    """Daily gridded weather per estate (Open-Meteo). Reanalysis / model data for the estate point - NOT a rain gauge."""
    __tablename__ = "weather_daily"
    __table_args__ = (UniqueConstraint("estate_id", "day"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    estate_id: Mapped[int] = mapped_column(ForeignKey("estates.id", ondelete="CASCADE"))
    day: Mapped[date] = mapped_column(Date)
    precipitation_mm: Mapped[float | None] = mapped_column(Float, nullable=True)
    temp_mean_c: Mapped[float | None] = mapped_column(Float, nullable=True)
    temp_max_c: Mapped[float | None] = mapped_column(Float, nullable=True)
    rh_mean_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    source: Mapped[str] = mapped_column(String(24))  # open-meteo-archive | open-meteo-forecast
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class AppSetting(Base):
    """Key/value settings edited in the app (e.g. agronomist-set pollination thresholds). Every change is audited."""
    __tablename__ = "app_settings"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[dict] = mapped_column(JSON, default=dict)
    updated_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class AuditLog(Base):
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    action: Mapped[str] = mapped_column(String(64))
    entity: Mapped[str] = mapped_column(String(64))
    entity_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    detail: Mapped[dict] = mapped_column(JSON, default=dict)
