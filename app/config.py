"""Application configuration via environment variables."""

from functools import lru_cache
from pathlib import Path
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    """Runtime settings for the Bounded Hackathon Assistant."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Homio Agent"
    data_dir: Path = Field(default=BASE_DIR / "data")
    frontend_dir: Path = Field(default=BASE_DIR / "frontend")

    # Optional external LLM configuration (OpenAI-compatible Chat Completions API)
    llm_api_key: str | None = Field(default=None)
    llm_base_url: str = Field(default="https://api.openai.com/v1")
    llm_model: str = Field(default="gpt-4o-mini")
    llm_timeout_seconds: float = Field(default=20.0, ge=1.0, le=120.0)

    # Default bounded-agent limits
    default_max_steps: int = Field(default=6, ge=1, le=20)
    default_max_tokens: int = Field(default=4000, ge=200, le=32000)
    default_max_tool_calls: int = Field(default=8, ge=1, le=25)
    default_timeout_seconds: float = Field(default=25.0, ge=1.0, le=120.0)

    # MCP transport mode: "stdio" spawns `python -m app.mcp_server`
    mcp_transport: str = Field(default="stdio")


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()
