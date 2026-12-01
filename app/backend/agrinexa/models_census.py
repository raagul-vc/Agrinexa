"""Feature 1 field census: the ground truth needed for pollination / fruit-set work.

Tagged inflorescence (on a palm) -> repeated visits (stage, weevil counts) -> bunch analysis at harvest
(female only, gives measured fruit-set). These are MEASUREMENTS entered by people; nothing here is predicted.

Fruit-set definition stored (raw counts are kept so it can be changed after agronomist review):
    fruit_set_pct = fertile / (fertile + parthenocarpic + aborted) * 100
"""
from datetime import date, datetime

from sqlalchemy import Date, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base
from .models import Palm, User, now

SEXES = ("male", "female", "unknown")
TAG_STATUS = ("active", "harvested", "aborted", "lost")
VISIT_STAGES = ("pre_anthesis", "anthesis", "post_anthesis", "developing_bunch", "ripe_bunch", "rotten_or_aborted")


class InflorescenceTag(Base):
    __tablename__ = "f1_inflorescence_tags"
    __table_args__ = (UniqueConstraint("palm_id", "tag_code"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    palm_id: Mapped[int] = mapped_column(ForeignKey("palms.id"))
    tag_code: Mapped[str] = mapped_column(String(64))
    sex: Mapped[str] = mapped_column(String(8))
    first_seen: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(12), default="active")
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    notes: Mapped[str] = mapped_column(Text, default="")
    palm: Mapped[Palm] = relationship()
    creator: Mapped[User] = relationship()
    visits: Mapped[list["InflorescenceVisit"]] = relationship(back_populates="tag", cascade="all, delete-orphan",
                                                              order_by="InflorescenceVisit.visit_date")
    bunch: Mapped["BunchAnalysis | None"] = relationship(back_populates="tag", cascade="all, delete-orphan", uselist=False)


class InflorescenceVisit(Base):
    __tablename__ = "f1_inflorescence_visits"
    id: Mapped[int] = mapped_column(primary_key=True)
    tag_id: Mapped[int] = mapped_column(ForeignKey("f1_inflorescence_tags.id", ondelete="CASCADE"))
    visit_date: Mapped[date] = mapped_column(Date)
    stage: Mapped[str] = mapped_column(String(20))
    spikelets_sampled: Mapped[int | None] = mapped_column(Integer, nullable=True)
    weevils_counted: Mapped[int | None] = mapped_column(Integer, nullable=True)
    observation_id: Mapped[int | None] = mapped_column(ForeignKey("f1_observations.id"), nullable=True)  # optional photo/video
    recorded_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    tag: Mapped[InflorescenceTag] = relationship(back_populates="visits")
    recorder: Mapped[User] = relationship()

    @property
    def weevils_per_spikelet(self):
        if self.spikelets_sampled and self.weevils_counted is not None:
            return round(self.weevils_counted / self.spikelets_sampled, 2)
        return None


class BunchAnalysis(Base):
    __tablename__ = "f1_bunch_analyses"
    id: Mapped[int] = mapped_column(primary_key=True)
    tag_id: Mapped[int] = mapped_column(ForeignKey("f1_inflorescence_tags.id", ondelete="CASCADE"), unique=True)
    harvest_date: Mapped[date] = mapped_column(Date)
    bunch_weight_kg: Mapped[float | None] = mapped_column(Float, nullable=True)
    fertile_fruits: Mapped[int] = mapped_column(Integer)
    parthenocarpic_fruits: Mapped[int] = mapped_column(Integer)
    aborted_fruits: Mapped[int] = mapped_column(Integer, default=0)
    analysed_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    method_notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    tag: Mapped[InflorescenceTag] = relationship(back_populates="bunch")
    analyst: Mapped[User] = relationship()

    @property
    def fruit_set_pct(self):
        total = self.fertile_fruits + self.parthenocarpic_fruits + self.aborted_fruits
        return round(self.fertile_fruits / total * 100, 1) if total else None
