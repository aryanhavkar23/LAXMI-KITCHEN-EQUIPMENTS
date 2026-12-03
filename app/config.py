"""Centralized application configuration for the quotation prototype."""

from dataclasses import dataclass
import os
from pathlib import Path


BASE_DIR: Path = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH: Path = BASE_DIR / "laxmi_prototype.db"
DEFAULT_GENERATED_DIR: Path = BASE_DIR / "generated_quotations"


def load_env_file(env_path: Path | None = None) -> None:
    """Load key=value pairs from a local .env file without overriding existing env vars."""
    target = env_path or (BASE_DIR / ".env")
    if not target.is_file():
        return

    for raw_line in target.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].strip()
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if not key:
            continue
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ('"', "'"):
            value = value[1:-1]
        os.environ.setdefault(key, value)


load_env_file()


@dataclass(frozen=True)
class Settings:
    """Application settings loaded from environment variables with local defaults."""

    app_name: str = "Laxmi Kitchen Equipments — Quotation Prototype"
    app_version: str = "0.1.0"
    database_url: str = os.getenv(
        "DATABASE_URL",
        f"sqlite:///{DEFAULT_DB_PATH.as_posix()}",
    )
    generated_quotations_dir: Path = Path(
        os.getenv("GENERATED_QUOTATIONS_DIR", str(DEFAULT_GENERATED_DIR))
    )
    sql_echo: bool = os.getenv("SQL_ECHO", "false").lower() == "true"


settings = Settings()
