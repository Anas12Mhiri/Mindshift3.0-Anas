from typing import Literal
from pydantic import BaseModel, Field

TaskType = Literal["auto", "general", "coding", "summarization", "translation", "reasoning", "classification"]
ExecutionPreference = Literal["auto", "local", "cloud"]

class RouteRequest(BaseModel):
    prompt: str = Field(min_length=1, max_length=20000)
    task_type: TaskType = "auto"
    execution_preference: ExecutionPreference = "auto"
    local_model: str | None = None
    cloud_model: str | None = None
    quality_threshold: float = Field(default=0.65, ge=0, le=1)
    allow_fallback: bool = True

class BudgetUpdate(BaseModel):
    energy_wh: float = Field(gt=0)
    carbon_g: float = Field(gt=0)
    water_ml: float = Field(gt=0)

class SimulationRequest(BaseModel):
    requests_count: int = Field(default=1000, ge=1, le=10000000)
    lightweight_pct: float = Field(default=60, ge=0, le=100)
    medium_pct: float = Field(default=30, ge=0, le=100)
    powerful_pct: float = Field(default=10, ge=0, le=100)
    baseline_strategy: Literal["all_powerful"] = "all_powerful"
