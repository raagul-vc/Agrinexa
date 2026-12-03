"""Feature 2 (Self-Learning Intelligence) SQLAlchemy models.

Stores measured block-month yields, foliar & soil lab events with DRIS scores,
monthly climate history, fertiliser/biological treatments, and verified field feedback.
"""
from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, Float, ForeignKey, Integer, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base
from .models import Block, Estate, User, now


class BlockYieldRecord(Base):
    __tablename__ = "m2_block_yields"
    __table_args__ = (UniqueConstraint("block_id", "year", "month"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    estate_id: Mapped[int] = mapped_column(ForeignKey("estates.id", ondelete="CASCADE"), index=True)
    block_id: Mapped[int] = mapped_column(ForeignKey("blocks.id", ondelete="CASCADE"), index=True)
    year: Mapped[int] = mapped_column(Integer, index=True)
    month: Mapped[int] = mapped_column(Integer)
    plant_age_years: Mapped[int | None] = mapped_column(Integer, nullable=True)
    plant_status: Mapped[str] = mapped_column(String(24), default="TM-Utama")
    area_ha: Mapped[float | None] = mapped_column(Float, nullable=True)
    palms_per_ha: Mapped[float | None] = mapped_column(Float, nullable=True)
    seed_type: Mapped[str] = mapped_column(String(32), default="Unknown")
    yield_t_ha: Mapped[float] = mapped_column(Float)
    ffb_t: Mapped[float | None] = mapped_column(Float, nullable=True)
    data_source: Mapped[str] = mapped_column(String(24), default="manual")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

    block: Mapped[Block] = relationship()


class LeafSampleRecord(Base):
    __tablename__ = "m2_leaf_samples"

    id: Mapped[int] = mapped_column(primary_key=True)
    estate_id: Mapped[int] = mapped_column(ForeignKey("estates.id", ondelete="CASCADE"), index=True)
    block_id: Mapped[int] = mapped_column(ForeignKey("blocks.id", ondelete="CASCADE"), index=True)
    sampled_on: Mapped[date] = mapped_column(Date)
    sampling_year: Mapped[int] = mapped_column(Integer, index=True)
    event_code: Mapped[str] = mapped_column(String(64), default="")
    n_pct: Mapped[float] = mapped_column(Float)
    p_pct: Mapped[float] = mapped_column(Float)
    k_pct: Mapped[float] = mapped_column(Float)
    ca_pct: Mapped[float] = mapped_column(Float)
    mg_pct: Mapped[float] = mapped_column(Float)
    b_ppm: Mapped[float | None] = mapped_column(Float, nullable=True)
    dris_nbi: Mapped[float] = mapped_column(Float)
    most_limiting: Mapped[str] = mapped_column(String(8))
    dris_indices: Mapped[dict] = mapped_column(JSON, default=dict)
    notes: Mapped[str] = mapped_column(Text, default="")
    recorded_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

    block: Mapped[Block] = relationship()


class SoilSampleRecord(Base):
    __tablename__ = "m2_soil_samples"

    id: Mapped[int] = mapped_column(primary_key=True)
    estate_id: Mapped[int] = mapped_column(ForeignKey("estates.id", ondelete="CASCADE"), index=True)
    block_id: Mapped[int] = mapped_column(ForeignKey("blocks.id", ondelete="CASCADE"), index=True)
    sampled_on: Mapped[date] = mapped_column(Date)
    sampling_year: Mapped[int] = mapped_column(Integer, index=True)
    event_code: Mapped[str] = mapped_column(String(64), default="")
    ph_h2o: Mapped[float | None] = mapped_column(Float, nullable=True)
    c_org_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    n_total_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    p_avail_ppm: Mapped[float | None] = mapped_column(Float, nullable=True)
    k_exch: Mapped[float | None] = mapped_column(Float, nullable=True)
    ca_exch: Mapped[float | None] = mapped_column(Float, nullable=True)
    mg_exch: Mapped[float | None] = mapped_column(Float, nullable=True)
    cec: Mapped[float | None] = mapped_column(Float, nullable=True)
    base_sat_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    anomalies: Mapped[list] = mapped_column(JSON, default=list)
    notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class EstateWeatherMonthly(Base):
    __tablename__ = "m2_weather_monthly"
    __table_args__ = (UniqueConstraint("estate_id", "year", "month"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    estate_id: Mapped[int] = mapped_column(ForeignKey("estates.id", ondelete="CASCADE"), index=True)
    year: Mapped[int] = mapped_column(Integer)
    month: Mapped[int] = mapped_column(Integer)
    rain_mm_month: Mapped[float] = mapped_column(Float)
    temp_c: Mapped[float] = mapped_column(Float)
    rh_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    solar_mj_m2_day: Mapped[float] = mapped_column(Float)
    wind_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    source: Mapped[str] = mapped_column(String(40), default="nasa-power")


class TreatmentLog(Base):
    __tablename__ = "m2_treatments"

    id: Mapped[int] = mapped_column(primary_key=True)
    estate_id: Mapped[int] = mapped_column(ForeignKey("estates.id", ondelete="CASCADE"), index=True)
    block_id: Mapped[int] = mapped_column(ForeignKey("blocks.id", ondelete="CASCADE"), index=True)
    applied_on: Mapped[date] = mapped_column(Date, index=True)
    category: Mapped[str] = mapped_column(String(24))  # fertiliser | biological | ameliorant | other
    product_name: Mapped[str] = mapped_column(String(120))
    nutrient_focus: Mapped[str] = mapped_column(String(32), default="NPK")
    dose_kg_per_palm: Mapped[float | None] = mapped_column(Float, nullable=True)
    area_treated_ha: Mapped[float | None] = mapped_column(Float, nullable=True)
    notes: Mapped[str] = mapped_column(Text, default="")
    recorded_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

    block: Mapped[Block] = relationship()
    recorder: Mapped[User] = relationship()


class FieldFeedbackLog(Base):
    __tablename__ = "m2_feedback"

    id: Mapped[int] = mapped_column(primary_key=True)
    estate_id: Mapped[int] = mapped_column(ForeignKey("estates.id", ondelete="CASCADE"), index=True)
    block_id: Mapped[int] = mapped_column(ForeignKey("blocks.id", ondelete="CASCADE"), index=True)
    observed_on: Mapped[date] = mapped_column(Date, index=True)
    treatment_id: Mapped[int | None] = mapped_column(ForeignKey("m2_treatments.id", ondelete="SET NULL"), nullable=True)
    issue_category: Mapped[str] = mapped_column(String(32))  # pollination_deficit | nutrient_imbalance | moisture_stress | pest_disease | other
    recommended_action: Mapped[str] = mapped_column(String(200), default="")
    action_taken: Mapped[str] = mapped_column(String(200), default="")
    outcome_status: Mapped[str] = mapped_column(String(16), default="pending")  # pending | improved | no_change | declined
    verified_yield_t_ha: Mapped[float | None] = mapped_column(Float, nullable=True)
    recommendation_helpful: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    notes: Mapped[str] = mapped_column(Text, default="")
    recorded_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

    block: Mapped[Block] = relationship()
    recorder: Mapped[User] = relationship()


class CohortAnnualMetric(Base):
    """Annual block/cohort production & agronomic panel (e.g., PHC Yaligimba actuals)."""
    __tablename__ = "m2_cohort_annual"
    __table_args__ = (UniqueConstraint("block_id", "year"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    estate_id: Mapped[int] = mapped_column(ForeignKey("estates.id", ondelete="CASCADE"), index=True)
    block_id: Mapped[int] = mapped_column(ForeignKey("blocks.id", ondelete="CASCADE"), index=True)
    year: Mapped[int] = mapped_column(Integer, index=True)
    plant_age_years: Mapped[int | None] = mapped_column(Integer, nullable=True)
    area_ha: Mapped[float | None] = mapped_column(Float, nullable=True)
    sph: Mapped[float | None] = mapped_column(Float, nullable=True)
    abw_kg: Mapped[float | None] = mapped_column(Float, nullable=True)
    bunch_no_per_palm: Mapped[float | None] = mapped_column(Float, nullable=True)
    yield_t_ha: Mapped[float] = mapped_column(Float)
    production_t: Mapped[float | None] = mapped_column(Float, nullable=True)
    fert_kg_per_palm: Mapped[float | None] = mapped_column(Float, nullable=True)
    water_deficit_mm: Mapped[float | None] = mapped_column(Float, nullable=True)
    is_budget: Mapped[bool] = mapped_column(Boolean, default=False)
    data_source: Mapped[str] = mapped_column(String(32), default="phc_yaligimba")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

    block: Mapped[Block] = relationship()
