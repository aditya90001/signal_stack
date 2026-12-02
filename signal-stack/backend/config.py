from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str = (
        "postgresql+psycopg://signal_stack:signal_stack@localhost:5432/signal_stack"
    )
    groq_base_url: str = "https://api.groq.com"
    groq_api_key: str = ""
    groq_model: str = ""
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    job_token: str = ""

    @property
    def sqlalchemy_database_url(self) -> str:
        if self.database_url.startswith("postgres://"):
            return self.database_url.replace("postgres://", "postgresql+psycopg://", 1)
        if self.database_url.startswith("postgresql://"):
            return self.database_url.replace(
                "postgresql://", "postgresql+psycopg://", 1
            )
        return self.database_url

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def groq_sdk_base_url(self) -> str:
        base_url = self.groq_base_url.rstrip("/")
        openai_path = "/openai/v1"
        if base_url.endswith(openai_path):
            return base_url[: -len(openai_path)]
        return base_url


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
