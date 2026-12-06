from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.models import RoutingEvent


def get_summary(db: Session):
    row = db.execute(select(
        func.count(RoutingEvent.id),
        func.coalesce(func.sum(RoutingEvent.energy_wh), 0),
        func.coalesce(func.sum(RoutingEvent.carbon_g), 0),
        func.coalesce(func.sum(RoutingEvent.water_ml), 0),
        func.coalesce(func.sum(RoutingEvent.baseline_carbon_g), 0),
        func.sum(case((RoutingEvent.execution_mode == "local", 1), else_=0)),
        func.sum(case((RoutingEvent.escalated.is_(True), 1), else_=0)),
    )).one()
    total, energy, carbon, water, base_carbon, local_count, escalations = row
    total = int(total or 0)
    return {
        "total_requests": total,
        "energy_wh": round(float(energy), 4), "carbon_g": round(float(carbon), 4), "water_ml": round(float(water), 4),
        "baseline_carbon_g": round(float(base_carbon), 4),
        "carbon_avoided_g": round(float(base_carbon) - float(carbon), 4),
        "local_requests": int(local_count or 0),
        "local_share_pct": round(int(local_count or 0) / total * 100, 2) if total else 0,
        "escalations": int(escalations or 0),
    }


def get_history(db: Session, limit: int = 50):
    rows = db.scalars(select(RoutingEvent).order_by(RoutingEvent.created_at.desc()).limit(limit)).all()
    return [{
        "id": r.id, "created_at": r.created_at.isoformat(), "task_type": r.task_type, "complexity": r.complexity,
        "execution_mode": r.execution_mode, "engine": r.engine, "model": r.model_name, "catalog_variant": r.catalog_variant,
        "quality_status": r.quality_status, "escalated": r.escalated, "energy_wh": r.energy_wh, "carbon_g": r.carbon_g,
        "water_ml": r.water_ml, "baseline_carbon_g": r.baseline_carbon_g, "latency_ms": r.latency_ms,
        "impact_source": r.impact_source, "prompt_preview": r.prompt_preview,
    } for r in rows]
