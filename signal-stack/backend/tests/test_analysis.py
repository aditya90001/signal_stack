import asyncio
import json
import math
from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from backend.db import Base
from backend.models import (
    Company,
    Development,
    Document,
    Failure,
    ProfileField,
    Source,
)
from backend.services import analysis
from backend.services.analysis import DevelopmentAnalysis
from backend.services.ranker import score_signal
from backend.services.triage import TriageBatch, TriageItem


def _session_factory() -> tuple[sessionmaker[Session], object]:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, expire_on_commit=False), engine


def _document(session: Session, company: Company, source: Source, content: str) -> Document:
    document = Document(
        company_id=company.id,
        source_id=source.id,
        url="https://news.example/pricing",
        canonical_url="https://news.example/pricing",
        title="Pricing update",
        content=content,
        content_hash="a" * 64,
        discovered_at=datetime(2026, 3, 5, tzinfo=timezone.utc),
    )
    session.add(document)
    session.commit()
    return document


def test_score_signal_uses_requested_weights_and_recency_decay() -> None:
    now = datetime(2026, 3, 14, tzinfo=timezone.utc)
    score = score_signal(
        relevance=1,
        impact=1,
        urgency=1,
        credibility=1,
        reference_date=datetime(2026, 2, 28, tzinfo=timezone.utc),
        novel=False,
        now=now,
    )

    assert score.recency == pytest.approx(math.exp(-1))
    assert score.final == pytest.approx(0.8 + 0.1 * score.recency)
    assert "25% relevance" in score.explanation


def test_official_domain_check_does_not_accept_suffix_spoofing() -> None:
    company = Company(name="Acme", url="https://acme.example", industry=None)

    assert analysis._domain_matches("https://news.acme.example/story", company.url)
    assert not analysis._domain_matches(
        "https://acme.example.attacker.invalid/story",
        company.url,
    )


def test_analysis_sends_public_context_only_and_checks_verbatim_evidence(
    monkeypatch,
) -> None:
    factory, engine = _session_factory()
    session = factory()
    company = Company(name="Acme", url="https://acme.example", industry="SaaS")
    session.add(company)
    session.flush()
    session.add_all(
        [
            ProfileField(
                company_id=company.id,
                field="business_summary",
                value="Publicly verified billing software.",
                status="verified",
            ),
            ProfileField(
                company_id=company.id,
                field="growth_priorities",
                value="Private founder priority must stay local.",
                status="founder_stated",
            ),
        ]
    )
    source = Source(
        company_id=company.id,
        category="market",
        name="Public news",
        url="https://news.example/",
        source_type="news_query",
        reason="Relevant market coverage.",
        s_credible=0.8,
    )
    session.add(source)
    session.flush()
    document = _document(
        session,
        company,
        source,
        "Acme introduced a new annual plan in its 2026-03-04 pricing update.",
    )
    prompts: list[str] = []

    async def fake_generate(_system_prompt, user_prompt, response_model, **_kwargs):
        prompts.append(user_prompt)
        if response_model is TriageBatch:
            return TriageBatch(
                items=[
                    TriageItem(
                        document_id=document.id,
                        status="relevant",
                        relevance=0.9,
                        reason="The article reports on Acme's SaaS pricing.",
                    )
                ]
            )
        return DevelopmentAnalysis(
            is_development=True,
            what_happened="Acme introduced a new annual plan.",
            event_date=None,
            evidence_snippet="Acme introduced a new annual plan",
            verified_status="verified",
            verification_reason="The model claims this is verified.",
            business_area="Pricing",
            impact_type="revenue",
            relevance=0.9,
            impact=0.7,
            urgency=0.4,
            why_it_matters="A new annual plan may change how customers compare billing options.",
            suggested_action="Compare the published plan terms with current customer renewal dates.",
            source_reliability=0.6,
            evidence_strength=0.8,
            strategic_relevance=0.7,
            named_competitor=None,
        )

    monkeypatch.setattr(analysis, "generate_structured_response", fake_generate)
    monkeypatch.setattr(
        analysis,
        "triage_documents",
        lambda *args: fake_triage(*args, fake_generate=fake_generate),
    )
    result = asyncio.run(analysis.analyze_company_documents(session, company.id))

    development = session.scalar(select(Development))
    assert result["analyzed"] == 1
    assert development is not None
    assert development.verified_status == "single_source"
    assert development.sc_credibility == 0.8
    assert development.event_date is None
    assert development.evidence_snippet in document.content
    assert all("Private founder priority" not in prompt for prompt in prompts)
    session.close()
    engine.dispose()


def test_non_verbatim_evidence_is_rejected_and_recorded(monkeypatch) -> None:
    factory, engine = _session_factory()
    session = factory()
    company = Company(name="Acme", url="https://acme.example", industry="SaaS")
    session.add(company)
    session.flush()
    source = Source(
        company_id=company.id,
        category="market",
        name="Public news",
        url="https://news.example/",
        source_type="news_query",
        reason="Relevant market coverage.",
    )
    session.add(source)
    session.flush()
    document = _document(session, company, source, "The company changed its annual plan.")

    async def fake_generate(_system_prompt, _user_prompt, response_model, **_kwargs):
        if response_model is TriageBatch:
            return TriageBatch(
                items=[
                    TriageItem(
                        document_id=document.id,
                        status="relevant",
                        relevance=0.8,
                        reason="The page discusses a plan change.",
                    )
                ]
            )
        return DevelopmentAnalysis(
            is_development=True,
            what_happened="The company launched new billing.",
            event_date=None,
            evidence_snippet="This phrase does not exist on the page.",
            verified_status="verified",
            verification_reason="Generated status ignored by code.",
            business_area="Pricing",
            impact_type="revenue",
            relevance=0.8,
            impact=0.5,
            urgency=0.4,
            why_it_matters="A plan change may affect customer billing choices.",
            suggested_action="Compare the published plan terms with customer renewals.",
            source_reliability=0.5,
            evidence_strength=0.5,
            strategic_relevance=0.5,
            named_competitor=None,
        )

    async def fake_triage(*args):
        documents = args[2]
        for item in documents:
            item.triage_status = "relevant"
            item.triage_score = 0.8
        return 1, 0, []

    monkeypatch.setattr(analysis, "generate_structured_response", fake_generate)
    monkeypatch.setattr(analysis, "triage_documents", fake_triage)
    result = asyncio.run(analysis.analyze_company_documents(session, company.id))

    assert result["analyzed"] == 0
    assert result["rejected"] == 1
    assert session.scalar(select(Development)) is None
    assert session.scalar(select(Failure)).job == "analysis-validation"
    session.close()
    engine.dispose()


def test_non_development_is_retained_for_review_not_stored(monkeypatch) -> None:
    factory, engine = _session_factory()
    session = factory()
    company = Company(name="Acme", url="https://acme.example", industry="SaaS")
    session.add(company)
    session.flush()
    source = Source(
        company_id=company.id,
        category="market",
        name="Public news",
        url="https://news.example/",
        source_type="news_query",
        reason="Relevant market coverage.",
    )
    session.add(source)
    session.flush()
    document = _document(
        session,
        company,
        source,
        "A general market page with no concrete company development.",
    )

    async def fake_generate(_system_prompt, _user_prompt, response_model, **_kwargs):
        if response_model is TriageBatch:
            return TriageBatch(
                items=[
                    TriageItem(
                        document_id=document.id,
                        status="relevant",
                        relevance=0.5,
                        reason="The document discusses the company's broad market.",
                    )
                ]
            )
        return DevelopmentAnalysis(
            is_development=False,
            what_happened="No concrete development.",
            event_date=None,
            evidence_snippet="A general market page",
            verified_status="single_source",
            verification_reason="This is one public source.",
            business_area=None,
            impact_type="other",
            relevance=0.3,
            impact=0.1,
            urgency=0.1,
            why_it_matters="No specific business impact can be established.",
            suggested_action="Review the source for company-specific developments.",
            source_reliability=0.5,
            evidence_strength=0.3,
            strategic_relevance=0.2,
            named_competitor=None,
        )

    async def fake_triage(*args):
        _, _, documents = args
        documents[0].triage_status = "relevant"
        documents[0].triage_score = 0.5
        session.commit()
        return 1, 0, []

    monkeypatch.setattr(analysis, "generate_structured_response", fake_generate)
    monkeypatch.setattr(analysis, "triage_documents", fake_triage)
    result = asyncio.run(analysis.analyze_company_documents(session, company.id))

    assert result["analyzed"] == 0
    assert result["remaining"] == 1
    assert session.scalar(select(Development)) is None
    session.refresh(document)
    assert document.triage_status == "uncertain"
    assert "no concrete" in document.triage_reason.casefold()
    session.close()
    engine.dispose()


async def fake_triage(*args, fake_generate):
    session, _company_id, documents = args
    response = await fake_generate(
        "triage",
        json.dumps({"documents": [str(item.id) for item in documents]}),
        TriageBatch,
    )
    for item in documents:
        item.triage_status = response.items[0].status
        item.triage_score = response.items[0].relevance
    session.commit()
    return 1, 0, []
