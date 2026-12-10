"""Module 3 (Scenario Simulator) SQLAlchemy models: saved counterfactual scenarios."""
from datetime import datetime

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base
from .models import now


class ScenarioRun(Base):
    """A saved what-if scenario. `summary` is always recomputed server-side from `params`, never client-supplied."""
    __tablename__ = "m3_scenarios"

    id: Mapped[int] = mapped_column(primary_key=True)
    estate_id: Mapped[int] = mapped_column(ForeignKey("estates.id", ondelete="CASCADE"), index=True)
    block_id: Mapped[int | None] = mapped_column(ForeignKey("blocks.id", ondelete="CASCADE"), nullable=True, index=True)
    name: Mapped[str] = mapped_column(String(120))
    horizon_months: Mapped[int] = mapped_column(Integer, default=1)
    params: Mapped[dict] = mapped_column(JSON, default=dict)
    summary: Mapped[dict] = mapped_column(JSON, default=dict)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, index=True)


CONSULT_STATUS = ("pending", "answered")
CONSULT_DECISIONS = ("confirmed", "adjusted")


class Consultation(Base):
    """'Ask Agronomist': a manager's question about a Block Solutions recommendation and the agronomist's reply."""
    __tablename__ = "m3_consultations"

    id: Mapped[int] = mapped_column(primary_key=True)
    estate_id: Mapped[int] = mapped_column(ForeignKey("estates.id", ondelete="CASCADE"), index=True)
    block_id: Mapped[int] = mapped_column(ForeignKey("blocks.id", ondelete="CASCADE"), index=True)
    solution_code: Mapped[str] = mapped_column(String(40), default="")
    solution_title: Mapped[str] = mapped_column(String(200), default="")
    question: Mapped[str] = mapped_column(String(2000), default="")
    status: Mapped[str] = mapped_column(String(12), default="pending", index=True)
    asked_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    asked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, index=True)
    reply: Mapped[str] = mapped_column(String(2000), default="")
    decision: Mapped[str | None] = mapped_column(String(12), nullable=True)
    answered_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    answered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
