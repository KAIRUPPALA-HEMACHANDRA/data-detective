"""Small, explicit, reviewable configuration for our first ETL milestone."""
from dataclasses import dataclass
from pathlib import Path
import os


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    location_id: str = "hyderabad"
    latitude: float = 17.3850
    longitude: float = 78.4867
    endpoint: str = "https://api.open-meteo.com/v1/forecast"
    healing_enabled: bool = False
    ai_provider: str = "off"

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            data_dir=Path(os.getenv("DATA_DETECTIVE_DATA_DIR", "data")).resolve(),
            healing_enabled=os.getenv("DD_HEALING", "off").lower() in ("1", "true", "on", "yes"),
            ai_provider=os.getenv("DD_AI_PROVIDER", "off").lower(),
        )

    @property
    def db_path(self) -> Path:
        return self.data_dir / "gold" / "weather.duckdb"
