from typing import Annotated, Literal

from pydantic import BaseModel, Field, FiniteFloat, StringConstraints

TaskType = Literal["auto", "general", "coding", "summarization", "translation", "reasoning", "classification"]
ExecutionPreference = Literal["auto", "local", "cloud"]
Priority = Literal["eco", "balanced", "quality"]
ReplyLength = Literal["auto", "300", "1000", "1500", "2000"]


class RouteRequest(BaseModel):
    prompt: str = Field(min_length=1, max_length=20000)
    task_type: TaskType = "auto"
    execution_preference: ExecutionPreference = "auto"
    priority: Priority = "eco"
    reply_length: ReplyLength = "auto"
    local_model: str | None = None
    quality_threshold: float = Field(default=0.75, ge=0, le=1)
    allow_fallback: bool = True
    dry_run: bool = False   # True : décision et impact estimé, sans appeler de LLM


class BudgetUpdate(BaseModel):
    energy_wh: FiniteFloat = Field(gt=0)
    carbon_g: FiniteFloat = Field(gt=0)
    water_ml: FiniteFloat = Field(gt=0)


class SimulationRequest(BaseModel):
    requests_count: int = Field(default=1000, ge=0, le=100_000_000)
    lightweight_pct: float = Field(default=50, ge=0, le=100)
    medium_pct: float = Field(default=40, ge=0, le=100)
    powerful_pct: float = Field(default=10, ge=0, le=100)
    reply_length: Literal[300, 1000, 1500, 2000] = 1000


class ClusterFeatures(BaseModel):
    energy_wh: FiniteFloat = Field(gt=0)
    intelligence_index: FiniteFloat | None = Field(default=None, ge=0)
    ttft_s: FiniteFloat = Field(gt=0)
    tokens_per_s: FiniteFloat = Field(gt=0)


class EstimateRequest(BaseModel):
    prompt: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20000)]
    model_variant: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
