"""Configuration de LABIB (lue depuis .env)."""
import json
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent

# Modèles locaux (nom Ollama / FreeToken) → variante du dataset utilisée comme référence
DEFAULT_LOCAL_MODEL_MAP = {
    "llama3.1:8b": "Llama 3.1 8B",
    "llama3.2:3b": "Llama 3.2 3B",
    "llama3.2:1b": "Llama 3.2 1B",
    "llama3:8b": "Llama 3 8B",
    "mistral-nemo": "Mistral NeMo",
    "llama3.3:70b": "Llama 3.3 70B",
}

# Variantes du dataset → modèle exécutable chez le fournisseur cloud (API compatible OpenAI).
# Valeurs par défaut pour l'API OpenAI : à adapter à votre fournisseur.
DEFAULT_CLOUD_MODEL_MAP = {
    "GPT-4.1 nano": {"model": "gpt-4.1-nano"},
    "GPT-4.1 mini": {"model": "gpt-4.1-mini"},
    "GPT-4.1": {"model": "gpt-4.1"},
    "GPT-4o mini": {"model": "gpt-4o-mini"},
    "GPT-5 nano (minimal)": {"model": "gpt-5-nano", "reasoning_effort": "minimal"},
    "GPT-5 nano (medium)": {"model": "gpt-5-nano", "reasoning_effort": "medium"},
    "GPT-5 mini (minimal)": {"model": "gpt-5-mini", "reasoning_effort": "minimal"},
    "GPT-5 mini (medium)": {"model": "gpt-5-mini", "reasoning_effort": "medium"},
    "GPT-5 (low)": {"model": "gpt-5", "reasoning_effort": "low"},
    "GPT-5 (high)": {"model": "gpt-5", "reasoning_effort": "high"},
    "o4-mini (high)": {"model": "o4-mini", "reasoning_effort": "high"},
    "o3": {"model": "o3"},
}


class Settings(BaseSettings):
    app_name: str = "LABIB API"
    api_prefix: str = "/api/v1"
    database_url: str = "sqlite:///./labib.db"
    # « null » autorise les pages ouvertes en double-cliquant (file://)
    cors_origins: str = "http://127.0.0.1:5500,http://localhost:5500,http://127.0.0.1:3000,null"

    # --- Catalogue issu du clustering (outputs/ du dépôt) ---
    model_profiles_path: str = "data/model_profiles.csv"
    cluster_profiles_path: str = "data/cluster_profiles.csv"
    cluster_assignments_path: str = "data/cluster_assignments.csv"
    clustering_preprocessing_path: str = "data/clustering_preprocessing.joblib"
    clustering_model_path: str = "data/clustering_model.joblib"
    allowed_clusters: dict[Literal["low", "medium", "high"], list[Literal["C1", "C2", "C3", "C4"]]] = {
        "low": ["C1", "C2"],
        "medium": ["C2", "C3"],
        "high": ["C3", "C4"],
    }
    min_retained_days: int = 7            # écarte les modèles mesurés trop peu de jours
    baseline_model: str = "GPT-5 (high)"  # référence « tout au modèle fort »
    quality_threshold_pct: float = 70.0   # % du meilleur score disponible pour une tâche difficile

    estimate_default_variant: str = "Llama 3.1 8B"
    estimate_rate_limit: int = Field(default=60, ge=1)
    estimate_timeout_ms: int = Field(default=250, ge=10, le=5000)
    estimate_workers: int = Field(default=2, ge=1, le=16)
    estimate_model_dir: str = "models"
    efficiency_ranking_path: str = "../outputs/model_efficiency_ranking.csv"
    footprint_families_path: str = "data/footprint_families.json"

    # --- Exécution locale ---
    local_engine: str = "ollama"          # "ollama" ou "freetoken"
    ollama_base_url: str = "http://localhost:11434"
    ollama_default_model: str = "llama3.1:8b"
    freetoken_base_url: str = ""          # URL de l'API compatible OpenAI de FreeToken, ex. http://127.0.0.1:<port>/v1
    freetoken_model: str = ""             # nom du modèle chargé dans FreeToken
    freetoken_reference_variant: str = "" # variante du dataset la plus proche (facultatif)
    local_model_map: str = ""             # JSON pour surcharger DEFAULT_LOCAL_MODEL_MAP
    local_cif_kg_per_kwh: float = 0.0     # intensité carbone de VOTRE électricité ; 0 = médiane du dataset (approximation)
    measure_gpu_energy: bool = True       # mesure réelle via nvidia-smi pendant l'exécution locale
    nvidia_smi_path: str = "nvidia-smi"

    # --- Exécution cloud (API compatible OpenAI) ---
    cloud_base_url: str = "https://api.openai.com/v1"
    cloud_api_key: str = ""
    cloud_model_map: str = ""             # JSON pour surcharger DEFAULT_CLOUD_MODEL_MAP

    # --- Éco-budget par défaut ---
    default_energy_budget_wh: float = 500.0
    default_carbon_budget_g: float = 1000.0
    default_water_budget_ml: float = 5000.0

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    @field_validator("allowed_clusters")
    @classmethod
    def validate_allowed_clusters(cls, clusters):
        if set(clusters) != {"low", "medium", "high"} or not all(clusters.values()):
            raise ValueError("ALLOWED_CLUSTERS needs at least one cluster for low, medium and high")
        return {level: list(dict.fromkeys(ids)) for level, ids in clusters.items()}

    @property
    def cors_origins_list(self) -> list[str]:
        return [x.strip() for x in self.cors_origins.split(",") if x.strip()]

    def path(self, value: str) -> Path:
        p = Path(value)
        return p if p.is_absolute() else BASE_DIR / p

    @property
    def local_map(self) -> dict:
        return {**DEFAULT_LOCAL_MODEL_MAP, **(json.loads(self.local_model_map) if self.local_model_map else {})}

    @property
    def cloud_map(self) -> dict:
        return json.loads(self.cloud_model_map) if self.cloud_model_map else DEFAULT_CLOUD_MODEL_MAP


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
