"""Central application settings loaded from environment / .env file."""

from functools import lru_cache
from typing import Literal

from pydantic import Field, computed_field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # LLM
    groq_api_key: str = Field(default="", alias="GROQ_API_KEY")
    google_api_key: str = Field(default="", alias="GOOGLE_API_KEY")
    openai_api_key: str = Field(default="", alias="OPENAI_API_KEY")
    anthropic_api_key: str = Field(default="", alias="ANTHROPIC_API_KEY")
    llm_model: str = Field(default="gemini-1.5-flash", alias="LLM_MODEL")
    vision_model: str = Field(default="gemini-1.5-flash", alias="VISION_MODEL")

    @computed_field  # type: ignore[misc]
    @property
    def provider(self) -> str:
        """Auto-detect which LLM provider is configured."""
        if self.groq_api_key:
            return "groq"
        if self.google_api_key:
            return "google"
        if self.openai_api_key:
            return "openai"
        if self.anthropic_api_key:
            return "anthropic"
        return "none"

    # Database
    postgres_user: str = Field(default="mulai", alias="POSTGRES_USER")
    postgres_password: str = Field(default="mulai_secret", alias="POSTGRES_PASSWORD")
    postgres_db: str = Field(default="mulai_db", alias="POSTGRES_DB")
    postgres_host: str = Field(default="db", alias="POSTGRES_HOST")
    postgres_port: int = Field(default=5432, alias="POSTGRES_PORT")
    database_url_env: str = Field(default="", alias="DATABASE_URL")

    # Security
    api_key: str = Field(default="change-me-in-production", alias="API_KEY")

    # App
    app_env: Literal["development", "production", "test"] = Field(
        default="development", alias="APP_ENV"
    )
    log_level: str = Field(default="INFO", alias="LOG_LEVEL")

    @computed_field  # type: ignore[misc]
    @property
    def database_url(self) -> str:
        if self.database_url_env:
            url = self.database_url_env
            if url.startswith("postgres://"):
                url = url.replace("postgres://", "postgresql://", 1)
            return url
        return (
            f"postgresql://{self.postgres_user}:{self.postgres_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
