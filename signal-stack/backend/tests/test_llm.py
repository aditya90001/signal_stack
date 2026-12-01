import asyncio
from types import SimpleNamespace

import httpx
import pytest
from pydantic import BaseModel
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.config import settings
from backend.db import Base
from backend.services import llm


class SampleResponse(BaseModel):
    answer: str


class FakeCompletions:
    def __init__(self, content: str) -> None:
        self.content = content
        self.calls = 0

    async def create(self, **_: object) -> SimpleNamespace:
        self.calls += 1
        return SimpleNamespace(
            choices=[
                SimpleNamespace(message=SimpleNamespace(content=self.content))
            ]
        )


class FakeClient:
    def __init__(self, content: str) -> None:
        self.chat = SimpleNamespace(
            completions=FakeCompletions(content),
        )

    async def __aenter__(self) -> "FakeClient":
        return self

    async def __aexit__(self, *_: object) -> None:
        return None


def test_structured_response_is_validated_and_cached(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    test_engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(test_engine)
    test_session = sessionmaker(bind=test_engine, expire_on_commit=False)
    monkeypatch.setattr(llm, "SessionLocal", test_session)
    monkeypatch.setattr(settings, "groq_api_key", "test-key")
    monkeypatch.setattr(settings, "groq_model", "test-model")

    fake_client = FakeClient('{"answer":"validated"}')
    monkeypatch.setattr(llm, "AsyncGroq", lambda **_: fake_client)

    async def generate_twice() -> tuple[SampleResponse, SampleResponse]:
        first = await llm.generate_structured_response(
            "Follow the response schema.", "Return a test value.", SampleResponse
        )
        second = await llm.generate_structured_response(
            "Follow the response schema.", "Return a test value.", SampleResponse
        )
        return first, second

    first, second = asyncio.run(generate_twice())

    assert first.answer == "validated"
    assert second.answer == "validated"
    assert fake_client.chat.completions.calls == 1
    test_engine.dispose()


def test_structured_response_rejects_invalid_schema(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "groq_api_key", "test-key")
    monkeypatch.setattr(settings, "groq_model", "test-model")
    fake_client = FakeClient('{"wrong_field":"value"}')
    monkeypatch.setattr(llm, "AsyncGroq", lambda **_: fake_client)

    with pytest.raises(llm.LLMOutputError, match="did not match"):
        asyncio.run(
            llm.generate_structured_response(
                "Follow the response schema.",
                "Return a test value.",
                SampleResponse,
                use_cache=False,
            )
        )


def test_completion_retries_transient_connection_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FlakyCompletions:
        def __init__(self) -> None:
            self.calls = 0

        async def create(self, **_: object) -> str:
            self.calls += 1
            if self.calls < llm.MAX_ATTEMPTS:
                raise llm.APIConnectionError(
                    request=httpx.Request("POST", "https://api.groq.com")
                )
            return "ok"

    fake = SimpleNamespace(chat=SimpleNamespace(completions=FlakyCompletions()))

    async def no_wait(_: float) -> None:
        return None

    monkeypatch.setattr(llm.asyncio, "sleep", no_wait)
    result = asyncio.run(llm._completion(fake, model="test-model"))

    assert result == "ok"
    assert fake.chat.completions.calls == llm.MAX_ATTEMPTS
