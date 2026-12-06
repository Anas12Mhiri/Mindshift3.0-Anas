from calendar import monthrange
from datetime import date, datetime, time, timedelta, timezone

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import RoutingEvent
from app.services import catalog, impact

BASELINE_KEYS = tuple(f"baseline_{key}" for key in catalog.IMPACT_KEYS)
AMOUNTS = (*catalog.IMPACT_KEYS, *BASELINE_KEYS)


def today_utc() -> date:
    return datetime.now(timezone.utc).date()


def _period(start: date, end: date):
    return (RoutingEvent.created_at >= datetime.combine(start, time.min),
            RoutingEvent.created_at < datetime.combine(end, time.min))


def _event_tier(event) -> str | None:
    if event.tier in catalog.CLUSTER_TIERS.values():
        return event.tier
    if event.execution_mode == "local":
        return catalog.CLUSTER_TIERS[catalog.LIGHT_CLUSTER]
    profile = catalog.get(event.catalog_variant or event.model_name, 1000)
    return profile["tier"] if profile else None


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
    sources = db.scalars(select(RoutingEvent.impact_source).distinct()).all()
    return {
        "total_requests": total,
        "energy_wh": round(energy, 4), "carbon_g": round(carbon, 4), "water_ml": round(water, 4),
        "baseline_carbon_g": round(base_carbon, 4), "carbon_avoided_g": round(base_carbon - carbon, 4),
        "local_requests": int(local_count or 0),
        "local_share_pct": round(int(local_count or 0) / total * 100, 2) if total else 0,
        "escalations": int(escalations or 0),
        "sources": impact.source_list(*sources), "baseline_source": "dataset_profile" if base_carbon else None,
    }


def get_history(db: Session, limit: int = 50):
    rows = db.scalars(select(RoutingEvent).order_by(RoutingEvent.created_at.desc(), RoutingEvent.id.desc())
                      .limit(limit)).all()
    return [{
        "id": r.id, "created_at": r.created_at.isoformat(), "task_type": r.task_type, "complexity": r.complexity,
        "execution_mode": r.execution_mode, "engine": r.engine, "model": r.model_name, "catalog_variant": r.catalog_variant,
        "quality_status": r.quality_status, "escalated": r.escalated, "latency_ms": r.latency_ms,
        "tier": _event_tier(r), **{key: getattr(r, key) for key in AMOUNTS},
        "impact_source": r.impact_source, "sources": impact.source_list(r.impact_source),
        "baseline_source": "dataset_profile" if r.baseline_energy_wh is not None or r.baseline_carbon_g else None,
        "prompt_preview": r.prompt_preview,
    } for r in rows]


def _period_totals(db: Session, start: date, end: date, *, model: str = "all", daily: bool = False):
    day = func.date(RoutingEvent.created_at).label("date")
    source = RoutingEvent.impact_source
    groups = (day, source) if daily else (source,)
    coverage = (
        RoutingEvent.baseline_energy_wh,
        case((RoutingEvent.baseline_carbon_g > 0, RoutingEvent.baseline_carbon_g)),
        RoutingEvent.baseline_water_ml,
    )
    stmt = select(
        *groups, func.count(RoutingEvent.id).label("count"),
        *(func.coalesce(func.sum(getattr(RoutingEvent, key)), 0).label(key) for key in AMOUNTS),
        *(func.count(col).label(f"coverage_{key}") for key, col in zip(BASELINE_KEYS, coverage)),
    ).where(*_period(start, end)).group_by(*groups)
    if model != "all":
        stmt = stmt.where(RoutingEvent.model_name == model)

    def empty():
        return {"count": 0, **dict.fromkeys(AMOUNTS, 0.0), "sources": [],
                "baseline_counts": dict.fromkeys(BASELINE_KEYS, 0), "baseline_source": None}

    by_day = {(start + timedelta(days=offset)).isoformat(): empty() for offset in range((end - start).days)} if daily else {}
    total = empty()
    for row in db.execute(stmt).mappings():
        buckets = (total, by_day[str(row["date"])]) if daily else (total,)
        for bucket in buckets:
            for key in ("count", *AMOUNTS):
                bucket[key] += row[key]
            for key in BASELINE_KEYS:
                bucket["baseline_counts"][key] += row[f"coverage_{key}"]
            bucket["sources"] = impact.source_list(*bucket["sources"], row["impact_source"])
            if any(bucket["baseline_counts"].values()):
                bucket["baseline_source"] = "dataset_profile"

    for bucket in (total, *by_day.values()):
        for key in AMOUNTS:
            bucket[key] = round(bucket[key], 5)
    return by_day, total


def get_timeseries(db: Session, days: int, model: str):
    end = today_utc() + timedelta(days=1)
    by_day, total = _period_totals(db, end - timedelta(days=days), end, model=model, daily=True)
    series = []
    for key, amounts in by_day.items():
        day = date.fromisoformat(key)
        series.append({"date": key, "label": f"{day:%b} {day.day}", **amounts})
    return {"series": series, "total": total, "baseline_model": settings.baseline_model}


def get_model_usage(db: Session, days: int):
    end = today_utc() + timedelta(days=1)
    keys = (RoutingEvent.tier, RoutingEvent.execution_mode, RoutingEvent.catalog_variant, RoutingEvent.model_name)
    rows = db.execute(select(*keys, func.count(RoutingEvent.id).label("requests"))
                      .where(*_period(end - timedelta(days=days), end)).group_by(*keys))
    tiers = dict.fromkeys(catalog.CLUSTER_TIERS.values(), 0)
    local = total = unclassified = 0
    for row in rows:
        tier = _event_tier(row)
        if tier is None:
            unclassified += row.requests
        else:
            tiers[tier] += row.requests
        if row.execution_mode == "local":
            local += row.requests
        total += row.requests
    return {"tiers": tiers, "local_share_pct": round(local / total * 100, 2) if total else 0,
            "unclassified_requests": unclassified}


def get_models(db: Session):
    return list(db.scalars(select(RoutingEvent.model_name).where(RoutingEvent.model_name != "")
                           .distinct().order_by(RoutingEvent.model_name)))


def get_monthly_budget(db: Session, limits: dict):
    today = today_utc()
    length = monthrange(today.year, today.month)[1]
    _, totals = _period_totals(db, today.replace(day=1), today + timedelta(days=1))
    used = {key: totals[key] for key in limits}
    projection = {key: used[key] / today.day * length for key in limits}
    status = {}
    for key, limit in limits.items():
        if used[key] >= limit:
            status[key] = "over"
        elif projection[key] > limit:
            status[key] = "projected_to_exceed"
        elif used[key] >= 0.8 * limit:
            status[key] = "approaching"
        else:
            status[key] = "ok"
    return {
        "limits": limits, "used": used,
        "remaining": {k: round(max(0, limits[k] - used[k]), 4) for k in limits},
        "used_pct": {k: round(used[k] / limits[k] * 100, 1) for k in limits},
        "alerts": [k for k in limits if used[k] >= 0.8 * limits[k]],
        "period": today.strftime("%Y-%m"), "day_of_month": today.day, "days_in_month": length,
        "projection": {k: round(value, 5) for k, value in projection.items()}, "status": status,
        "sources": totals["sources"],
    }
