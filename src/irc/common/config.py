"""Central configuration, loaded from environment variables (and `.env` if present).

Every agent and MCP server imports `get_settings()` instead of reading os.environ directly,
so all config knobs live in one typed place and `.env.example` documents them.
"""

from functools import lru_cache
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # --- Postgres + pgvector (docker-compose) ---
    postgres_user: str = "irc"
    postgres_password: SecretStr = SecretStr("irc")
    postgres_db: str = "irc"
    postgres_host: str = "localhost"
    postgres_port: int = 5432

    # --- Embeddings (local, free) ---
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    reranker_model: str = "cross-encoder/ms-marco-MiniLM-L6-v2"

    # --- LLM provider (switchable) ---
    llm_provider: Literal["anthropic", "bedrock"] = "anthropic"
    anthropic_api_key: SecretStr | None = None
    anthropic_model: str = "claude-sonnet-5-5"
    aws_region: str = "us-east-1"
    bedrock_model_id: str = ""

    # --- Agent ports (A2A servers) ---
    anomaly_agent_port: int = 9101
    runbook_agent_port: int = 9102
    remediation_agent_port: int = 9103

    @property
    def database_url(self) -> str:
        """SQLAlchemy/psycopg-style URL. Built here so the password lives in one field only."""
        pw = self.postgres_password.get_secret_value()
        return (
            f"postgresql://{self.postgres_user}:{pw}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
