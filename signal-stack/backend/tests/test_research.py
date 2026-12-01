import pytest

from backend.services.research import (
    PageSnapshot,
    ProfileFact,
    ResearchProfile,
    ResearchError,
    _has_supported_evidence,
    _same_domain,
    _validate_public_url,
)
from backend.services.llm import _strict_json_schema


def test_same_domain_accepts_subdomains_but_not_lookalike_hosts() -> None:
    assert _same_domain("www.example.com", "example.com")
    assert _same_domain("docs.example.com", "example.com")
    assert not _same_domain("example.com.attacker.test", "example.com")


def test_private_addresses_are_rejected() -> None:
    with pytest.raises(ResearchError, match="non-public"):
        _validate_public_url("http://127.0.0.1/", "127.0.0.1", False)


def test_verified_fact_requires_quote_from_its_fetched_page() -> None:
    page = PageSnapshot(
        url="https://example.com/about",
        title="About",
        text="We help students find international universities.",
    )
    pages = {page.url: page}

    supported = ProfileFact(
        value="Students find international universities",
        status="verified",
        evidence_url=page.url,
        evidence_quote="We help students find   international universities.",
    )
    unsupported = ProfileFact(
        value="Founded in 2010",
        status="verified",
        evidence_url=page.url,
        evidence_quote="Founded in 2010",
    )
    wrong_page = ProfileFact(
        value="Supports students",
        status="verified",
        evidence_url="https://example.com/other",
        evidence_quote="We help students find international universities.",
    )
    missing_quote = ProfileFact(
        value="Students find international universities",
        status="verified",
        evidence_url=page.url,
        evidence_quote="We provide scholarships to students.",
    )

    assert _has_supported_evidence(supported, pages)
    assert not _has_supported_evidence(unsupported, pages)
    assert not _has_supported_evidence(wrong_page, pages)
    assert not _has_supported_evidence(missing_quote, pages)


def test_evidence_matching_normalizes_wrapping_quotes_and_compatible_dashes() -> None:
    page = PageSnapshot(
        url="https://example.com/about",
        title="About",
        text="We provide end-to-end guidance.",
    )
    fact = ProfileFact(
        value="End-to-end guidance",
        status="verified",
        evidence_url=page.url,
        evidence_quote="\u201cWe provide end\u2011to\u2011end guidance.\u201d",
    )

    assert _has_supported_evidence(fact, {page.url: page})


def test_evidence_must_match_profile_field() -> None:
    page = PageSnapshot(
        url="https://example.com/",
        title="Home",
        text="13+ Years Of Experience. Explore Our Application Process.",
    )
    positioning = ProfileFact(
        value="13+ Years Of Experience.",
        status="verified",
        evidence_url=page.url,
        evidence_quote="13+ Years Of Experience.",
    )

    assert not _has_supported_evidence(
        positioning, {page.url: page}, "positioning"
    )


def test_research_schema_is_compatible_with_strict_json_outputs() -> None:
    schema = _strict_json_schema(ResearchProfile.model_json_schema())
    fact_schema = schema["properties"]["business_summary"]

    assert schema["additionalProperties"] is False
    assert set(schema["required"]) == set(schema["properties"])
    assert fact_schema["additionalProperties"] is False
    assert set(fact_schema["required"]) == set(fact_schema["properties"])
