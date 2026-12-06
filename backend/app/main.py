"""LABIB API — routeur de LLM local / datacenter, piloté par le catalogue issu du clustering."""
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.database import Base, engine, get_db
from app.models import EcoBudget, RoutingEvent
from app.schemas import BudgetUpdate, RouteRequest, SimulationRequest
from app.services import catalog
from app.services.analytics import get_history, get_summary
from app.services.measure import gpu_meter_available
from app.services.providers import ProviderError, freetoken_available, ollama_available
from app.services.router import local_status, route_prompt


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    catalog.load()          # charge le catalogue une fois au démarrage
    catalog.clusters()
    yield


app = FastAPI(title=settings.app_name, version="2.0.0",
              description="Local-first sustainable LLM router driven by the MindShift clustering catalogue",
              lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins_list or ["*"], allow_credentials=False,
                   allow_methods=["*"], allow_headers=["*"])
P = settings.api_prefix


@app.get("/")
def root():
    return {"name": settings.app_name, "docs": "/docs", "api_prefix": P}


@app.get(f"{P}/health")
async def health():
    local = await local_status()
    return {
        "status": "ok",
        "local_engine": settings.local_engine,
        "ollama_available": await ollama_available() if settings.local_engine == "ollama" else None,
        "freetoken_available": await freetoken_available() if settings.local_engine == "freetoken" else None,
        "local_model": local["model"],
        "cloud_configured": bool(settings.cloud_api_key),
        "gpu_measurement": gpu_meter_available(),
        "catalog_models": len(catalog.variants()),
        "baseline_model": settings.baseline_model,
    }


@app.get(f"{P}/models")
async def models():
    local = await local_status()
    return {
        "local": {"engine": local["engine"], "installed": local["installed"], "selected": local["model"],
                  "dataset_mapping": settings.local_map},
        "cloud": {"configured": bool(settings.cloud_api_key), "executable_variants": settings.cloud_map},
    }


@app.get(f"{P}/catalog")
def catalog_profiles(length: int = Query(default=1000)):
    if length not in catalog.LENGTHS:
        raise HTTPException(422, f"length must be one of {catalog.LENGTHS}")
    rows = sorted(catalog.candidates(length), key=lambda p: p["carbon_g"])
    return {"length": length, "count": len(rows), "models": rows}


@app.get(f"{P}/clusters")
def clusters():
    return catalog.clusters()


@app.post(f"{P}/route")
async def route(request: RouteRequest, db: Session = Depends(get_db)):
    try:
        result = await route_prompt(request)
    except ProviderError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    env, routing = result.get("environmental_impact"), result.get("routing") or {}
    if result.get("executed") and env:
        event = RoutingEvent(
            task_type=result["analysis"]["task_type"], complexity=result["analysis"]["complexity"],
            execution_mode=routing["execution_mode"], engine=routing.get("engine", ""), model_name=routing["model"] or "",
            catalog_variant=routing.get("catalog_variant", ""), quality_status=result["quality_guardian"]["status"],
            escalated=routing.get("fallback_used", False), energy_wh=env["energy_wh"], carbon_g=env["carbon_g"],
            water_ml=env["water_ml"], baseline_carbon_g=(result.get("baseline") or {}).get("carbon_g", 0),
            latency_ms=result["latency_ms"], impact_source=env["source"], prompt_preview=request.prompt[:180],
        )
        db.add(event); db.commit(); db.refresh(event)
        result["request_id"] = event.id
    return result


@app.get(f"{P}/analytics/summary")
def analytics_summary(db: Session = Depends(get_db)):
    return get_summary(db)


@app.get(f"{P}/analytics/history")
def analytics_history(limit: int = Query(default=50, ge=1, le=500), db: Session = Depends(get_db)):
    return get_history(db, limit)


def _get_or_create_budget(db: Session):
    budget = db.scalar(select(EcoBudget).limit(1))
    if not budget:
        budget = EcoBudget(energy_wh=settings.default_energy_budget_wh, carbon_g=settings.default_carbon_budget_g,
                           water_ml=settings.default_water_budget_ml)
        db.add(budget); db.commit(); db.refresh(budget)
    return budget


@app.get(f"{P}/budget")
def get_budget(db: Session = Depends(get_db)):
    b = _get_or_create_budget(db)
    s = get_summary(db)
    limits = {"energy_wh": b.energy_wh, "carbon_g": b.carbon_g, "water_ml": b.water_ml}
    used = {k: s[k] for k in limits}
    return {"limits": limits, "used": used,
            "remaining": {k: round(max(0, limits[k] - used[k]), 4) for k in limits},
            "used_pct": {k: round(used[k] / limits[k] * 100, 1) for k in limits},
            "alerts": [k for k in limits if used[k] >= 0.8 * limits[k]]}


@app.put(f"{P}/budget")
def update_budget(payload: BudgetUpdate, db: Session = Depends(get_db)):
    b = _get_or_create_budget(db)
    b.energy_wh, b.carbon_g, b.water_ml = payload.energy_wh, payload.carbon_g, payload.water_ml
    db.commit()
    return {"message": "Budget updated.", "limits": payload.model_dump()}


@app.post(f"{P}/simulator")
def simulator(payload: SimulationRequest):
    """Coefficients = médianes des clusters du dataset (outputs/cluster_profiles.csv).
    Léger = C1 ; moyen = moyenne des médianes C2 et C3 ; puissant = C4."""
    if abs(payload.lightweight_pct + payload.medium_pct + payload.powerful_pct - 100) > 0.01:
        raise HTTPException(status_code=422, detail="The three percentages must add up to 100%.")
    L = payload.reply_length
    c = {cid: catalog.cluster_median(cid, L) for cid in ("C1", "C2", "C3", "C4")}
    keys = ("energy_wh", "carbon_g", "water_ml")
    tiers = {"light": {k: c["C1"][k] for k in keys},
             "medium": {k: (c["C2"][k] + c["C3"][k]) / 2 for k in keys},
             "powerful": {k: c["C4"][k] for k in keys}}
    share = {"light": payload.lightweight_pct / 100, "medium": payload.medium_pct / 100, "powerful": payload.powerful_pct / 100}
    n = payload.requests_count
    scenario = {k: round(n * sum(share[t] * tiers[t][k] for t in tiers), 3) for k in keys}
    baseline = {k: round(n * tiers["powerful"][k], 3) for k in keys}
    return {
        "requests_count": n, "reply_length": L, "distribution_pct": {t: share[t] * 100 for t in share},
        "tier_factors_per_request": tiers, "scenario": scenario, "baseline_all_powerful": baseline,
        "estimated_savings": {k: round(baseline[k] - scenario[k], 3) for k in keys},
        "estimated_savings_pct": {k: round((1 - scenario[k] / baseline[k]) * 100, 2) for k in keys},
        "source": "cluster_medians_from_dataset",
        "warning": "Estimates from dataset medians; answer quality is not modelled.",
    }
