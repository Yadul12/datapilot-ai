from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Centralized environment-backed settings for DataPilot AI."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "DataPilot AI"
    APP_ENV: str = "development"
    APP_VERSION: str = "1.0.0"
    DEMO_MODE: bool = True
    DATASET_LABEL: str = "Synthetic Enterprise Retail Demo Dataset (Seed: 42)"

    # Database URLs: separate admin (migrations/audit) and dedicated read-only (BI/MCP queries)
    DATABASE_ADMIN_URL: str = (
        "postgresql+psycopg://datapilot_admin:datapilot_admin_pass@localhost:5455/datapilot_dw"
    )
    DATABASE_READONLY_URL: str = (
        "postgresql+psycopg://datapilot_readonly:datapilot_readonly_pass@localhost:5455/datapilot_dw"
    )

    # SQL Security & Governance
    SQL_QUERY_TIMEOUT_MS: int = 5000
    SQL_MAX_ROWS: int = 500
    SQL_DEFAULT_ROWS: int = 100
    SQL_MAX_JOINS: int = 6
    SQL_MAX_SUBQUERY_DEPTH: int = 4
    SQL_MAX_EXPLAIN_COST: float = 500000.0

    # Security, API Key Protection & Rate Limiting
    API_KEY_HEADER: str = "X-DataPilot-Key"
    DEFAULT_API_KEY: str = "dp-enterprise-demo-key-2026"
    REQUIRE_API_KEY: bool = False
    RATE_LIMIT_PER_MINUTE: int = 120
    TOKEN_BUDGET_PER_SESSION: int = 50000

    # LLM Provider Configuration
    # Supported: "deterministic_demo", "openai", "gemini"
    LLM_PROVIDER: Literal["deterministic_demo", "openai", "gemini"] = "deterministic_demo"
    OPENAI_API_KEY: str = ""
    OPENAI_MODEL: str = "gpt-4o"
    OPENAI_BASE_URL: str = "https://api.openai.com/v1"
    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-4-hydrogen"

    # Official MCP Server Transport
    MCP_TRANSPORT: Literal["stdio", "streamable-http", "sse"] = "stdio"

    # Reference date for reproducible synthetic data & relative date windows
    REFERENCE_DATE: str = "2026-11-28"


@lru_cache
def get_settings() -> Settings:
    return Settings()
