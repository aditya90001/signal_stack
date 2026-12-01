import asyncio
import hashlib
import json
from typing import Literal, TypeVar

from groq import APIConnectionError, APIStatusError, AsyncGroq
from pydantic import BaseModel, ValidationError

from backend.config import settings
from backend.db import SessionLocal
from backend.models import LLMCache


T = TypeVar("T", bound=BaseModel)
MAX_ATTEMPTS = 3
INITIAL_RETRY_DELAY_SECONDS = 0.5


class LLMConfigurationError(ValueError):
    pass


class LLMOutputError(ValueError):
    pass


class LLMProviderError(RuntimeError):
    def __init__(self, message: str, status_code: int) -> None:
        super().__init__(message)
        self.status_code = status_code


class SmokeTestResponse(BaseModel):
    status: Literal["connected"]


def _client() -> AsyncGroq:
    if not settings.groq_api_key:
        raise LLMConfigurationError("Set GROQ_API_KEY in the project .env file.")
    if not settings.groq_model:
        raise LLMConfigurationError(
            "Set GROQ_MODEL to a currently supported model from your Groq console."
        )
    return AsyncGroq(
        api_key=settings.groq_api_key,
        base_url=settings.groq_sdk_base_url,
        max_retries=0,
    )


def _provider_error(exc: APIStatusError) -> LLMProviderError:
    if exc.status_code == 429:
        return LLMProviderError("Groq rate limit reached; try again later.", 429)
    if exc.status_code == 404:
        return LLMProviderError(
            "Groq returned HTTP 404. Check GROQ_MODEL and the configured API URL.",
            502,
        )
    if exc.status_code == 400 and isinstance(exc.body, dict):
        error = exc.body.get("error")
        if isinstance(error, dict) and error.get("code") == "json_validate_failed":
            return LLMProviderError(
                "Groq could not produce a valid structured response; retry or simplify the research input.",
                502,
            )
    if exc.status_code in (401, 403):
        return LLMProviderError(
            f"Groq authentication failed (HTTP {exc.status_code}); check GROQ_API_KEY.",
            502,
        )
    return LLMProviderError(
        f"Groq API returned HTTP {exc.status_code}. Check its status and configuration.",
        502,
    )


async def _completion(client: AsyncGroq, **kwargs: object):
    for attempt in range(MAX_ATTEMPTS):
        try:
            return await client.chat.completions.create(**kwargs)
        except APIConnectionError as exc:
            if attempt + 1 == MAX_ATTEMPTS:
                raise LLMProviderError("Could not connect to the Groq API.", 502) from exc
        except APIStatusError as exc:
            retryable = exc.status_code == 429 or exc.status_code >= 500
            if not retryable or attempt + 1 == MAX_ATTEMPTS:
                raise _provider_error(exc) from exc
        await asyncio.sleep(INITIAL_RETRY_DELAY_SECONDS * (2**attempt))

    raise RuntimeError("Groq request exhausted its retry attempts.")


def _cache_key(system_prompt: str, user_prompt: str, schema: dict) -> str:
    content = json.dumps(
        {
            "model": settings.groq_model,
            "system": system_prompt,
            "user": user_prompt,
            "schema": schema,
        },
        sort_keys=True,
        ensure_ascii=False,
    )
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def _strict_json_schema(schema: dict) -> dict:
    definitions = schema.get("$defs", {})
    supported_keywords = {
        "type",
        "enum",
        "properties",
        "items",
        "anyOf",
        "required",
        "additionalProperties",
    }

    def normalize(value: object) -> object:
        if isinstance(value, list):
            return [normalize(item) for item in value]
        if not isinstance(value, dict):
            return value

        reference = value.get("$ref")
        if isinstance(reference, str) and reference.startswith("#/$defs/"):
            definition_name = reference.removeprefix("#/$defs/")
            definition = definitions.get(definition_name)
            if definition is None:
                raise LLMOutputError("Could not resolve a JSON schema definition.")
            return normalize(definition)

        result = {}
        for key, item in value.items():
            if key not in supported_keywords:
                continue
            if key == "properties" and isinstance(item, dict):
                result[key] = {
                    name: normalize(property_schema)
                    for name, property_schema in item.items()
                }
            else:
                result[key] = normalize(item)
        properties = result.get("properties")
        if isinstance(properties, dict):
            result["required"] = list(properties)
            result["additionalProperties"] = False
        return result

    normalized = normalize(schema)
    if not isinstance(normalized, dict):
        raise LLMOutputError("The response model did not produce an object schema.")
    return normalized


def _read_cache(prompt_hash: str, response_model: type[T]) -> T | None:
    with SessionLocal() as session:
        cached = session.get(LLMCache, prompt_hash)
        if cached is None:
            return None
        try:
            return response_model.model_validate_json(cached.response)
        except ValidationError as exc:
            raise LLMOutputError(
                "Cached LLM response failed the requested schema validation."
            ) from exc


def _write_cache(prompt_hash: str, response: BaseModel) -> None:
    with SessionLocal() as session:
        session.merge(
            LLMCache(
                prompt_hash=prompt_hash,
                model=settings.groq_model,
                response=response.model_dump_json(),
            )
        )
        session.commit()


async def run_smoke_test() -> str:
    result = await generate_structured_response(
        "You are checking whether the Signal Stack Groq integration works.",
        'Return exactly the JSON object {"status":"connected"}.',
        SmokeTestResponse,
        use_cache=False,
    )
    return result.status


async def generate_structured_response(
    system_prompt: str,
    user_prompt: str,
    response_model: type[T],
    *,
    use_cache: bool = True,
    strict_json: bool = False,
    max_tokens: int = 512,
) -> T:
    schema = response_model.model_json_schema()
    prompt_hash = _cache_key(system_prompt, user_prompt, schema)

    if use_cache:
        cached = _read_cache(prompt_hash, response_model)
        if cached is not None:
            return cached

    if strict_json:
        structured_system_prompt = (
            f"{system_prompt}\n\nReturn only a JSON object matching the requested schema."
        )
    else:
        structured_system_prompt = (
            f"{system_prompt}\n\nReturn only a JSON object matching this schema:\n"
            f"{json.dumps(schema, ensure_ascii=False)}"
        )
    response_format: dict[str, object] = {"type": "json_object"}
    if strict_json:
        response_format = {
            "type": "json_schema",
            "json_schema": {
                "name": response_model.__name__.lower(),
                "strict": True,
                "schema": _strict_json_schema(schema),
            },
        }
    async with _client() as client:
        result = await _completion(
            client,
            model=settings.groq_model,
            messages=[
                {"role": "system", "content": structured_system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            response_format=response_format,
            temperature=0,
            max_tokens=max_tokens,
        )

    content = result.choices[0].message.content
    if not content:
        raise LLMOutputError("Groq returned an empty structured response.")
    try:
        validated = response_model.model_validate_json(content)
    except ValidationError as exc:
        raise LLMOutputError(
            f"Groq response did not match {response_model.__name__}."
        ) from exc

    if use_cache:
        _write_cache(prompt_hash, validated)
    return validated
