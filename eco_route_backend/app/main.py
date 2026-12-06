from contextlib import asynccontextmanager
from fastapi import FastAPI, Depends, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session
from sqlalchemy import select
from app.config import settings
from app.database import Base, engine, get_db
from app.models import RoutingEvent, EcoBudget
from app.schemas import RouteRequest, BudgetUpdate, SimulationRequest
from app.services.providers import ollama_available, list_ollama_models, ProviderError
from app.services.router import route_prompt
from app.services.analytics import get_summary, get_history

@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    yield

app = FastAPI(title=settings.app_name, version="1.0.0", description="Local-first sustainable LLM router", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list or ["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.get("/")
def root():
    return {"name": settings.app_name, "docs": "/docs", "api_prefix": settings.api_prefix}

@app.get(f"{settings.api_prefix}/health")
async def health():
    available = await ollama_available()
    return {
        "status": "ok",
        "ollama_available": available,
        "cloud_configured": bool(settings.cloud_api_key),
        "dataset_configured": bool(settings.dataset_path)
    }

@app.get(f"{settings.api_prefix}/models")
async def models():
    local = await list_ollama_models()
    return {
        "local": [{"name": m, "provider": "ollama"} for m in local],
        "cloud": ([{"name": settings.cloud_model, "provider": "cloud"}] if settings.cloud_api_key else []),
        "default_local_model": settings.ollama_default_model,
        "default_cloud_model": settings.cloud_model
    }

@app.post(f"{settings.api_prefix}/route")
async def route(request: RouteRequest, db: Session = Depends(get_db)):
    try:
        result = await route_prompt(request)
    except ProviderError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    impact = result["environmental_impact"]
    event = RoutingEvent(
        task_type=result["analysis"]["task_type"],
        complexity=result["analysis"]["complexity"],
        execution_mode=result["routing"]["execution_mode"],
        model_name=result["routing"]["model"],
        quality_status=result["quality_guardian"]["status"],
        energy_wh=impact["energy_wh"], carbon_g=impact["carbon_g"],
        water_ml=impact["water_ml"], latency_ms=result["latency_ms"],
        impact_source=impact["source"], prompt_preview=request.prompt[:180]
    )
    db.add(event)
    db.commit()
    db.refresh(event)
    result["request_id"] = event.id
    return result

@app.get(f"{settings.api_prefix}/analytics/summary")
def analytics_summary(db: Session = Depends(get_db)):
    return get_summary(db)

@app.get(f"{settings.api_prefix}/analytics/history")
def analytics_history(limit: int = Query(default=50, ge=1, le=500), db: Session = Depends(get_db)):
    return get_history(db, limit)

def _get_or_create_budget(db: Session):
    budget = db.scalar(select(EcoBudget).limit(1))
    if not budget:
        budget = EcoBudget(
            energy_wh=settings.default_energy_budget_wh,
            carbon_g=settings.default_carbon_budget_g,
            water_ml=settings.default_water_budget_ml
        )
        db.add(budget)
        db.commit()
        db.refresh(budget)
    return budget

@app.get(f"{settings.api_prefix}/budget")
def get_budget(db: Session = Depends(get_db)):
    b = _get_or_create_budget(db)
    summary = get_summary(db)
    return {
        "limits": {"energy_wh": b.energy_wh, "carbon_g": b.carbon_g, "water_ml": b.water_ml},
        "used": {"energy_wh": summary["energy_wh"], "carbon_g": summary["carbon_g"], "water_ml": summary["water_ml"]},
        "remaining": {
            "energy_wh": round(max(0, b.energy_wh - summary["energy_wh"]), 4),
            "carbon_g": round(max(0, b.carbon_g - summary["carbon_g"]), 4),
            "water_ml": round(max(0, b.water_ml - summary["water_ml"]), 4)
        }
    }

@app.put(f"{settings.api_prefix}/budget")
def update_budget(payload: BudgetUpdate, db: Session = Depends(get_db)):
    b = _get_or_create_budget(db)
    b.energy_wh, b.carbon_g, b.water_ml = payload.energy_wh, payload.carbon_g, payload.water_ml
    db.commit()
    return {"message": "Budget mis à jour.", "limits": payload.model_dump()}

@app.post(f"{settings.api_prefix}/simulator")
def simulator(payload: SimulationRequest):
    total_pct = payload.lightweight_pct + payload.medium_pct + payload.powerful_pct
    if abs(total_pct - 100) > 0.01:
        raise HTTPException(status_code=422, detail="Les trois pourcentages doivent totaliser 100%.")
    # Illustrative per-request coefficients, clearly labeled as demo values.
    factors = {"light": (0.7, 0.25, 5.5), "medium": (1.8, 0.7, 14.0), "power": (4.5, 1.8, 36.0)}
    p = {
        "light": payload.lightweight_pct / 100,
        "medium": payload.medium_pct / 100,
        "power": payload.powerful_pct / 100
    }
    per_request = [sum(p[k] * factors[k][i] for k in p) for i in range(3)]
    scenario = {
        "energy_wh": round(per_request[0] * payload.requests_count, 3),
        "carbon_g": round(per_request[1] * payload.requests_count, 3),
        "water_ml": round(per_request[2] * payload.requests_count, 3)
    }
    baseline = {
        "energy_wh": round(factors["power"][0] * payload.requests_count, 3),
        "carbon_g": round(factors["power"][1] * payload.requests_count, 3),
        "water_ml": round(factors["power"][2] * payload.requests_count, 3)
    }
    savings = {k: round(baseline[k] - scenario[k], 3) for k in baseline}
    savings_pct = {k: round((savings[k] / baseline[k] * 100), 2) if baseline[k] else 0 for k in baseline}
    return {
        "requests_count": payload.requests_count,
        "distribution_pct": {
            "lightweight": payload.lightweight_pct, "medium": payload.medium_pct, "powerful": payload.powerful_pct
        },
        "scenario": scenario, "baseline_all_powerful": baseline,
        "estimated_savings": savings, "estimated_savings_pct": savings_pct,
        "source": "illustrative_demo_coefficients",
        "warning": "Simulation illustrative. Remplacez les coefficients par des références validées du dataset avant de présenter des résultats comme mesurés."
    }
