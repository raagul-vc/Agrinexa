"""Module 5 (Plantation Network) SQLAlchemy models: registered edge nodes and federated Ridge rounds.

Edge-node telemetry (heartbeat time, latency, FPS, offline queue) is only ever what a device or operator
reported through the API; nothing is generated. A node that never reported has `last_heartbeat_at = None`.
"""
from datetime import datetime

from sqlalchemy import JSON, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base
from .models import Block, Estate, ModelVersion, User, now

DEVICE_TIERS = ("jetson_nano", "rpi_cpu", "android_field", "camera_gateway")
NODE_FEATURES = ("feature1", "feature2")
NODE_STATUS = ("registered", "online", "stale", "offline")
ROUND_STATUS = ("previewed", "promoted")


class EdgeNode(Base):
    __tablename__ = "m5_edge_nodes"
    __table_args__ = (UniqueConstraint("estate_id", "node_code"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    estate_id: Mapped[int] = mapped_column(ForeignKey("estates.id", ondelete="CASCADE"), index=True)
    block_id: Mapped[int | None] = mapped_column(ForeignKey("blocks.id", ondelete="SET NULL"), nullable=True)
    node_code: Mapped[str] = mapped_column(String(64))
    device_tier: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(12), default="registered")
    assigned_feature: Mapped[str | None] = mapped_column(String(12), nullable=True)
    assigned_model_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    assigned_model_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    assigned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    assigned_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    last_heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reported_latency_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    reported_fps: Mapped[float | None] = mapped_column(Float, nullable=True)
    reported_model_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    offline_queue_count: Mapped[int] = mapped_column(Integer, default=0)
    heartbeat_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    notes: Mapped[str] = mapped_column(Text, default="")
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    estate: Mapped[Estate] = relationship()
    block: Mapped[Block | None] = relationship()
    assigner: Mapped[User | None] = relationship(foreign_keys=[assigned_by])
    reporter: Mapped[User | None] = relationship(foreign_keys=[heartbeat_by])


class FederatedSyncRound(Base):
    """One FedRidge round: only per-estate sufficient statistics were combined; raw rows never left an estate."""
    __tablename__ = "m5_fed_rounds"

    id: Mapped[int] = mapped_column(primary_key=True)
    round_name: Mapped[str] = mapped_column(String(128))
    schema_mode: Mapped[str] = mapped_column(String(20), default="monthly_ridge")
    estate_ids: Mapped[list] = mapped_column(JSON, default=list)
    total_samples: Mapped[int] = mapped_column(Integer, default=0)
    alpha: Mapped[float] = mapped_column(Float)
    weights_sha256: Mapped[str] = mapped_column(String(64))
    max_diff_vs_pooled: Mapped[float | None] = mapped_column(Float, nullable=True)
    metrics: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(12), default="previewed")
    model_version_id: Mapped[int | None] = mapped_column(ForeignKey("model_versions.id", ondelete="SET NULL"), nullable=True)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    notes: Mapped[str] = mapped_column(Text, default="")
    model_version: Mapped[ModelVersion | None] = relationship()
    creator: Mapped[User | None] = relationship()
