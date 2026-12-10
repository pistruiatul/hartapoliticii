from dataclasses import dataclass
import os


@dataclass(frozen=True)
class Settings:
    db_host: str
    db_port: int
    db_user: str
    db_pass: str
    db_name: str
    api_token: str

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            db_host=os.environ.get("DB_HOST", "db"),
            db_port=int(os.environ.get("DB_PORT", "3306")),
            db_user=os.environ.get("DB_USER", "hp_crawler"),
            db_pass=os.environ.get("DB_PASS", ""),
            db_name=os.environ.get("DB_NAME", "hartapoliticii"),
            api_token=os.environ.get("INGEST_API_TOKEN", ""),
        )
