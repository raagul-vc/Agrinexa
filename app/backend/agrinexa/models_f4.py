"""Module 4 (Inspection Agent) SQLAlchemy models: worker field reports and controlled inspection tasks.

Lifecycle of a task: open -> in_progress -> completed -> verified (or back to in_progress if the verifier
reopens it); open / in_progress tasks can be cancelled with a reason. The priority reasons are a server-side
snapshot taken when the task is created, so later data changes never rewrite why a task was raised.
"""
from datetime import date, datetime

from sqlalchemy import JSON, Date, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base
from .models import Block, Media, User, now

CATEGORIES = ("pest", "disease", "nutrient", "pollination", "water_drainage", "harvest_quality", "palm_damage", "other")
SEVERITIES = ("low", "medium", "high")
REPORT_STATUS = ("open", "linked", "resolved", "dismissed")
TASK_STATUS = ("open", "in_progress", "completed", "verified", "cancelled")
OUTCOMES = ("issue_confirmed", "solution_applied_ok", "needs_followup", "no_issue", "could_not_access")
# Prescribed solution (set by the manager when assigning) and the action the worker actually executed.
SOLUTIONS = ("assisted_pollination", "fertiliser", "moisture_conservation", "pest_control", "capture_inspection",
             "general_inspection", "crop_health")
# Which worker team carries out each solution (used to filter assignees).
SOLUTION_TEAM = {"assisted_pollination": "pollination", "capture_inspection": "pollination", "fertiliser": "nutrition",
                 "moisture_conservation": "field_health", "pest_control": "field_health", "general_inspection": "field_health",
                 "crop_health": "field_health"}
EXECUTED = ("pollen_spray", "fertiliser", "moisture_pruning", "pest_control", "no_action")
ACTIVE_TASK = ("open", "in_progress", "completed")  # a block may hold only one of these at a time


class FieldReport(Base):
    """A worker's report from the field (what they saw), optionally with one photo. Measured, not predicted."""
    __tablename__ = "m4_reports"

    id: Mapped[int] = mapped_column(primary_key=True)
    estate_id: Mapped[int] = mapped_column(ForeignKey("estates.id", ondelete="CASCADE"), index=True)
    block_id: Mapped[int] = mapped_column(ForeignKey("blocks.id", ondelete="CASCADE"), index=True)
    palm_tag: Mapped[str] = mapped_column(String(64), default="")
    category: Mapped[str] = mapped_column(String(24))
    severity: Mapped[str] = mapped_column(String(8))
    description: Mapped[str] = mapped_column(Text, default="")
    observed_on: Mapped[date] = mapped_column(Date)
    media_id: Mapped[int | None] = mapped_column(ForeignKey("media.id"), nullable=True)
    status: Mapped[str] = mapped_column(String(12), default="open", index=True)
    task_id: Mapped[int | None] = mapped_column(ForeignKey("m4_tasks.id", ondelete="SET NULL"), nullable=True, index=True)
    dismiss_reason: Mapped[str] = mapped_column(Text, default="")
    data_class: Mapped[str] = mapped_column(String(8), default="real")
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, index=True)
    block: Mapped[Block] = relationship()
    media: Mapped[Media | None] = relationship()
    author: Mapped[User] = relationship(foreign_keys=[created_by])


class InspectionTask(Base):
    """A block inspection raised by an agronomist / admin, done by the assignee, verified by a different person."""
    __tablename__ = "m4_tasks"

    id: Mapped[int] = mapped_column(primary_key=True)
    estate_id: Mapped[int] = mapped_column(ForeignKey("estates.id", ondelete="CASCADE"), index=True)
    block_id: Mapped[int] = mapped_column(ForeignKey("blocks.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(12), default="open", index=True)
    priority_score: Mapped[float] = mapped_column(Float, default=0.0)
    priority_band: Mapped[str] = mapped_column(String(8), default="none")
    reasons: Mapped[list] = mapped_column(JSON, default=list)        # server snapshot at creation
    instructions: Mapped[str] = mapped_column(Text, default="")
    due_on: Mapped[date] = mapped_column(Date)
    assigned_to: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, index=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    outcome: Mapped[str | None] = mapped_column(String(20), nullable=True)
    found_categories: Mapped[list] = mapped_column(JSON, default=list)
    palms_checked: Mapped[int | None] = mapped_column(Integer, nullable=True)
    palms_affected: Mapped[int | None] = mapped_column(Integer, nullable=True)
    finding_notes: Mapped[str] = mapped_column(Text, default="")
    recommended_action: Mapped[str] = mapped_column(Text, default="")
    finding_media_id: Mapped[int | None] = mapped_column(ForeignKey("media.id"), nullable=True)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    verified_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    verify_note: Mapped[str] = mapped_column(Text, default="")
    reopen_count: Mapped[int] = mapped_column(Integer, default=0)
    cancel_reason: Mapped[str] = mapped_column(Text, default="")
    data_class: Mapped[str] = mapped_column(String(8), default="real")
    solution_code: Mapped[str] = mapped_column(String(24), default="")
    solution_detail: Mapped[str] = mapped_column(Text, default="")
    solution_executed: Mapped[str | None] = mapped_column(String(24), nullable=True)
    treatment_id: Mapped[int | None] = mapped_column(Integer, nullable=True)  # m2_treatments row logged on verification
    team: Mapped[str | None] = mapped_column(String(32), nullable=True)        # worker team that owns the task
    block: Mapped[Block] = relationship()
    assignee: Mapped[User] = relationship(foreign_keys=[assigned_to])
    creator: Mapped[User] = relationship(foreign_keys=[created_by])
    completer: Mapped[User | None] = relationship(foreign_keys=[completed_by])
    verifier: Mapped[User | None] = relationship(foreign_keys=[verified_by])
