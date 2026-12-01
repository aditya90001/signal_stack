import asyncio

import httpx
import pytest
from sqlalchemy import create_engine, inspect

from backend.config import Settings, settings
from backend.db import Base
from backend.main import app
from backend.services.llm import LLMConfigurationError, run_smoke_test


def test_health_endpoint() -> None:
    async def get_health() -> httpx.Response:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://test",
        ) as client:
            return await client.get("/health")

    response = asyncio.run(get_health())

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_neon_postgres_url_uses_psycopg_driver() -> None:
    settings = Settings(database_url="postgresql://user:pass@host/db?sslmode=require")

    assert settings.sqlalchemy_database_url == (
        "postgresql+psycopg://user:pass@host/db?sslmode=require"
    )


def test_groq_base_url_normalizes_openai_compatible_path() -> None:
    config = Settings(groq_base_url="https://api.groq.com/openai/v1/")

    assert config.groq_sdk_base_url == "https://api.groq.com"


def test_models_create_all_project_tables() -> None:
    test_engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(test_engine)

    table_names = set(inspect(test_engine).get_table_names())
    assert {"companies", "sources", "documents", "developments", "llm_cache"} <= table_names


def test_groq_smoke_test_requires_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "groq_api_key", "")

    with pytest.raises(LLMConfigurationError, match="GROQ_API_KEY"):
        asyncio.run(run_smoke_test())
