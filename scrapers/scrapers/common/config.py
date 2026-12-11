from dataclasses import dataclass
import os
from pathlib import Path


@dataclass(frozen=True)
class ScraperConfig:
    ingest_api_url: str
    ingest_api_token: str
    cache_dir: Path
    images_dir: Path
    timeout_seconds: int
    delay_seconds: float
    user_agent: str
    typesafe_api_key: str = ""
    typesafe_api_url: str = "https://api.typesafe.ai/v1/systemone"
    typesafe_model: str = "jev-latest"
    sentiment_rubric_version: str = "v1"
    sentiment_batch_limit: int = 100

    @classmethod
    def from_env(cls) -> "ScraperConfig":
        return cls(
            ingest_api_url=os.environ.get(
                "INGEST_API_URL", "http://ingest-api:8000"
            ).rstrip("/"),
            ingest_api_token=os.environ.get("INGEST_API_TOKEN", ""),
            cache_dir=Path(
                os.environ.get("SCRAPER_CACHE_DIR", "/data/crawler-cache")
            ),
            images_dir=Path(os.environ.get("SCRAPER_IMAGES_DIR", "/data/images")),
            timeout_seconds=int(os.environ.get("SCRAPER_TIMEOUT_SECONDS", "15")),
            delay_seconds=float(os.environ.get("SCRAPER_DELAY_SECONDS", "0.25")),
            user_agent=os.environ.get(
                "SCRAPER_USER_AGENT",
                "Mozilla/5.0 (compatible; HartaPoliticiiBot/2.0; +https://hartapoliticii.ro)",
            ),
            typesafe_api_key=os.environ.get("TYPESAFE_API_KEY", "").strip(),
            typesafe_api_url=os.environ.get(
                "TYPESAFE_API_URL", "https://api.typesafe.ai/v1/systemone"
            ).strip(),
            typesafe_model=os.environ.get("TYPESAFE_MODEL", "jev-latest").strip(),
            sentiment_rubric_version=os.environ.get(
                "SENTIMENT_RUBRIC_VERSION", "v1"
            ).strip(),
            sentiment_batch_limit=int(
                os.environ.get("SENTIMENT_BATCH_LIMIT", "100")
            ),
        )
