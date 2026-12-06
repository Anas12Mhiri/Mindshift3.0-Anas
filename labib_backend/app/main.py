"""LABIB API — routeur de LLM local / datacenter, piloté par le catalogue issu du clustering."""
import asyncio
import json
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from sqlalchemy import select
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.config import settings
from app.database import engine, get_db, initialize
from app.models import EcoBudget, RoutingEvent
from app.schemas import BudgetUpdate, ClusterFeatures, EstimateRequest, RouteRequest, SimulationRequest
from app.services import analytics, catalog, classification
from app.services.estimation import ImpactEstimator
from app.services.measure import gpu_meter_available
from app.services.providers import ProviderError, freetoken_available, ollama_available
from app.services.router import local_status, route_prompt


@asynccontextmanager
async def lifespan(app: FastAPI):
    initialize(engine)
    catalog.load()
    catalog.clusters()
    classification.load()
    estimator = app.state.estimator = ImpactEstimator()
    try:
        yield
    finally:
        estimator.close()


app = FastAPI(title=settings.app_name, version="2.0.0",
              description="Local-first sustainable LLM router driven by the MindShift clustering catalogue",
              lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins_list, allow_credentials=False,
                   allow_methods=["*"], allow_headers=["*"])
P = settings.api_prefix
ROUTE_STREAM = "application/x-ndjson"


@app.exception_handler(RequestValidationError)
async def validation_error(_request: Request, error: RequestValidationError):
    return JSONResponse(status_code=422, content={"detail": [
        {key: entry[key] for key in ("loc", "msg", "type")} for entry in error.errors()
    ]})


@app.get("/")
def root():
    return {"name": settings.app_name, "docs": "/docs", "api_prefix": P}


@app.get(f"{P}/health")
async def health():
    is_ollama = settings.local_engine == "ollama"
    local, available = await asyncio.gather(local_status(), ollama_available() if is_ollama else freetoken_available())
    return {
        "status": "ok",
        "local_engine": settings.local_engine,
        "ollama_available": available if is_ollama else None,
        "freetoken_available": available if not is_ollama else None,
        "local_model": local["model"],
        "cloud_configured": bool(settings.cloud_api_key),
        "gpu_measurement": gpu_meter_available(),
        "catalog_models": len(catalog.variants()),
        "baseline_model": settings.baseline_model,
        "clustering_model_loaded": classification.load() is not None,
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
    return {"length": length, "count": len(rows), "models": rows, "baseline_model": settings.baseline_model}


@app.get(f"{P}/clusters")
def clusters():
    return catalog.clusters()


@app.post(f"{P}/clusters/classify")
def classify_cluster(payload: ClusterFeatures):
    result = classification.classify(**payload.model_dump())
    if result is None:
        raise HTTPException(503, "The clustering export or its reference profile is unavailable.")
    return result


@app.get("/api/health")
def estimate_health(request: Request):
    estimator = request.app.state.estimator
    return {"status": "ok", "model_loaded": estimator.predictor is not None,
            "tokenizer": "tiktoken" if estimator.tokenizer is not None else "length",
            "clustering_model_loaded": classification.load() is not None}


@app.get("/api/model-info")
def model_info(request: Request):
    return request.app.state.estimator.model_info()


@app.post("/api/estimate")
async def estimate(payload: EstimateRequest, request: Request):
    estimator = request.app.state.estimator
    address = request.client.host if request.client else "local"
    if not estimator.limit.allow(address):
        raise HTTPException(429, "Trop de demandes d’estimation.", headers={"Retry-After": "60"})
    result = await estimator.estimate(payload.prompt, payload.model_variant)
    if result is None:
        raise HTTPException(503, "Estimation indisponible.")
    return result


async def _route_result(payload: RouteRequest, db: Session, estimator: ImpactEstimator, on_selection=None):
    try:
        result = await route_prompt(payload, on_selection=on_selection)
    except ProviderError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from None
    env, routing = result.get("environmental_impact"), result.get("routing") or {}
    if routing.get("catalog_variant"):
        routing["family"] = estimator.family_for_variant(routing["catalog_variant"])
    result["decision"]["family_names"] = {group: estimator.family(group)["nom"] for group in catalog.CLUSTER_TIERS}
    if result.get("executed") and env:
        baseline = result.get("baseline") or {}
        event = RoutingEvent(
            task_type=result["analysis"]["task_type"], complexity=result["analysis"]["complexity"],
            execution_mode=routing["execution_mode"], engine=routing.get("engine", ""), model_name=routing["model"] or "",
            catalog_variant=routing.get("catalog_variant", ""), tier=routing["tier"],
            quality_status=result["quality_guardian"]["status"],
            escalated=routing.get("fallback_used", False), energy_wh=env["energy_wh"], carbon_g=env["carbon_g"],
            water_ml=env["water_ml"], baseline_energy_wh=baseline.get("energy_wh"),
            baseline_carbon_g=baseline.get("carbon_g", 0), baseline_water_ml=baseline.get("water_ml"),
            latency_ms=result["latency_ms"], impact_source=env["source"],
        )
        db.add(event)
        db.commit()
        db.refresh(event)
        result["request_id"] = event.id
    return result


async def _stream_route(payload: RouteRequest, db: Session, estimator: ImpactEstimator):
    def line(event):
        return json.dumps(event, ensure_ascii=False) + "\n"

    selection = asyncio.get_running_loop().create_future()
    task = asyncio.create_task(_route_result(payload, db, estimator, selection.set_result))
    try:
        await asyncio.wait((selection, task), return_when=asyncio.FIRST_COMPLETED)
        if selection.done():
            yield line({"type": "selected", "routing": selection.result()})
        try:
            yield line({"type": "result", "result": await task})
        except HTTPException as exc:
            yield line({"type": "error", "detail": exc.detail})
    finally:
        if not task.done():
            task.cancel()
        await asyncio.gather(task, return_exceptions=True)


@app.post(f"{P}/route")
async def route(payload: RouteRequest, request: Request, db: Session = Depends(get_db)):
    estimator = request.app.state.estimator
    if ROUTE_STREAM in request.headers.get("accept", ""):
        return StreamingResponse(_stream_route(payload, db, estimator), media_type=ROUTE_STREAM,
                                 headers={"X-Accel-Buffering": "no", "Cache-Control": "no-store"})
    return await _route_result(payload, db, estimator)


@app.get(f"{P}/analytics/summary")
def analytics_summary(db: Session = Depends(get_db)):
    return analytics.get_summary(db)


@app.get(f"{P}/analytics/history")
def analytics_history(limit: int = Query(default=50, ge=1, le=500), db: Session = Depends(get_db)):
    return analytics.get_history(db, limit)


@app.get(f"{P}/analytics/timeseries")
def analytics_timeseries(days: Literal["7", "14", "30"] = "30", model: str = "all", db: Session = Depends(get_db)):
    return analytics.get_timeseries(db, int(days), model)


@app.get(f"{P}/analytics/model-usage")
def analytics_model_usage(days: int = Query(default=30, ge=1, le=365), db: Session = Depends(get_db)):
    return analytics.get_model_usage(db, days)


@app.get(f"{P}/analytics/models")
def analytics_models(db: Session = Depends(get_db)):
    return analytics.get_models(db)


def _default_limits() -> dict:
    return {"energy_wh": settings.default_energy_budget_wh, "carbon_g": settings.default_carbon_budget_g,
            "water_ml": settings.default_water_budget_ml}


@app.get(f"{P}/budget")
def get_budget(db: Session = Depends(get_db)):
    saved = db.scalar(select(EcoBudget).order_by(EcoBudget.id).limit(1))
    suggested = _default_limits()
    limits = {key: getattr(saved, key) for key in suggested} if saved else suggested
    return {**analytics.get_monthly_budget(db, limits), "suggested_limits": suggested}


@app.put(f"{P}/budget")
def update_budget(payload: BudgetUpdate, db: Session = Depends(get_db)):
    limits = payload.model_dump()
    if db.get_bind().dialect.name == "sqlite":
        db.execute(sqlite_insert(EcoBudget).values(id=1, **limits)
                   .on_conflict_do_update(index_elements=[EcoBudget.id], set_=limits))
    else:
        db.merge(EcoBudget(id=1, **limits))
    db.commit()
    return {"message": "Budget updated.", "limits": limits}


@app.post(f"{P}/simulator")
def simulator(payload: SimulationRequest):
    """Coefficients = médianes des clusters du dataset (outputs/cluster_profiles.csv).
    Léger = C1 ; moyen = moyenne des médianes C2 et C3 ; puissant = C4."""
    pct = {"light": payload.lightweight_pct, "medium": payload.medium_pct, "powerful": payload.powerful_pct}
    total_pct = sum(pct.values())
    if abs(total_pct - 100) > 0.01:
        raise HTTPException(status_code=422, detail="The three percentages must add up to 100%.")
    length = payload.reply_length
    keys = catalog.IMPACT_KEYS
    cluster_ids = {"light": [catalog.LIGHT_CLUSTER], "medium": ["C2", "C3"], "powerful": ["C4"]}
    tiers = {}
    for tier, ids in cluster_ids.items():
        medians = [catalog.cluster_median(cluster_id, length) for cluster_id in ids]
        if any(not median or not catalog.complete_impact(median) for median in medians):
            raise HTTPException(503, f"Cluster impact data is unavailable for the {tier} tier at {length} tokens.")
        tiers[tier] = {key: sum(median[key] for median in medians) / len(medians) for key in keys}
        tiers[tier].update(cluster_ids=ids, source="cluster_proxy", model_count=sum(m["models"] for m in medians))
    share = {tier: value / total_pct for tier, value in pct.items()}
    count = payload.requests_count
    scenario = {k: round(count * sum(share[t] * tiers[t][k] for t in tiers), 3) for k in keys}
    baseline = {k: round(count * tiers["powerful"][k], 3) for k in keys}
    return {
        "requests_count": count, "reply_length": length, "distribution_pct": {t: share[t] * 100 for t in share},
        "tier_factors_per_request": tiers, "scenario": scenario, "baseline_all_powerful": baseline,
        "estimated_savings": {k: round(baseline[k] - scenario[k], 3) for k in keys},
        "estimated_savings_pct": {k: round((1 - scenario[k] / baseline[k]) * 100, 2) if baseline[k] else 0 for k in keys},
        "source": "cluster_medians_from_dataset", "impact_source": "cluster_proxy",
        "warning": "Estimates from dataset medians; answer quality is not modelled.",
    }
