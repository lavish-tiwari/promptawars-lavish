"""Application configuration loaded from environment variables and .env."""

from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parents[2]
ENV_FILE = ROOT_DIR / ".env"


class Settings(BaseSettings):
    """Runtime settings backed by .env without hardcoding secrets."""

    model_config = SettingsConfigDict(
        env_file=str(ENV_FILE),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Application
    app_env: str = "development"
    app_name: str = "Hyderabad Flood Relief Coordinator"
    database_url: str = "sqlite:///./data/flood_relief.db"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # Gemini API (model name and key come from .env)
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"

    # OpenRouteService
    ors_api_key: str = ""
    ors_base_url: str = "https://api.openrouteservice.org"
    ors_min_interval_seconds: float = 1.6
    route_cache_ttl_seconds: int = 600

    # Open-Meteo
    open_meteo_base_url: str = "https://api.open-meteo.com/v1/forecast"
    weather_poll_interval_seconds: int = 120
    weather_cache_ttl_seconds: int = 300
    hyderabad_lat: float = Field(default=17.3850)
    hyderabad_lon: float = Field(default=78.4867)

    # Simulation
    default_sim_speed: float = 1.0
    sim_tick_interval_seconds: float = 1.0

    @property
    def cors_origin_list(self) -> List[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def has_gemini_key(self) -> bool:
        key = self.gemini_api_key.strip()
        return bool(key) and key != "your_gemini_api_key_here"

    @property
    def has_ors_key(self) -> bool:
        key = self.ors_api_key.strip()
        return bool(key) and key != "your_openrouteservice_api_key_here"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()
