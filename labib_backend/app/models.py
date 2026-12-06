from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, Float, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class RoutingEvent(Base):
    __tablename__ = "routing_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc), index=True)
    task_type: Mapped[str] = mapped_column(String(40))
    complexity: Mapped[str] = mapped_column(String(20))
    execution_mode: Mapped[str] = mapped_column(String(20))
    engine: Mapped[str] = mapped_column(String(20), default="")
    model_name: Mapped[str] = mapped_column(String(120))
    catalog_variant: Mapped[str] = mapped_column(String(160), default="")
    tier: Mapped[str | None] = mapped_column(String(20))
    quality_status: Mapped[str] = mapped_column(String(40))
    escalated: Mapped[bool] = mapped_column(Boolean, default=False)
    energy_wh: Mapped[float] = mapped_column(Float, default=0)
    carbon_g: Mapped[float] = mapped_column(Float, default=0)
    water_ml: Mapped[float] = mapped_column(Float, default=0)
    baseline_energy_wh: Mapped[float | None] = mapped_column(Float)
    baseline_carbon_g: Mapped[float] = mapped_column(Float, default=0)
    baseline_water_ml: Mapped[float | None] = mapped_column(Float)
    latency_ms: Mapped[float] = mapped_column(Float, default=0)
    impact_source: Mapped[str] = mapped_column(String(60), default="")
    prompt_preview: Mapped[str] = mapped_column(Text, default="")


class EcoBudget(Base):
    __tablename__ = "eco_budget"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    energy_wh: Mapped[float] = mapped_column(Float)
    carbon_g: Mapped[float] = mapped_column(Float)
    water_ml: Mapped[float] = mapped_column(Float)
