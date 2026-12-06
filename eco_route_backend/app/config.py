from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    app_name: str = "ECO-ROUTE API"
    api_prefix: str = "/api/v1"
    database_url: str = "sqlite:///./eco_route.db"
    cors_origins: str = "http://127.0.0.1:5500,http://localhost:5500,http://127.0.0.1:3000"
    ollama_base_url: str = "http://localhost:11434"
    ollama_default_model: str = "qwen2.5:3b"
    cloud_base_url: str = "https://api.openai.com/v1"
    cloud_api_key: str = ""
    cloud_model: str = "gpt-4o-mini"
    dataset_path: str = ""
    default_energy_budget_wh: float = 500.0
    default_carbon_budget_g: float = 1000.0
    default_water_budget_ml: float = 5000.0

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    @property
    def cors_origins_list(self) -> list[str]:
        return [x.strip() for x in self.cors_origins.split(",") if x.strip()]

@lru_cache
def get_settings() -> Settings:
    return Settings()

settings = get_settings()
