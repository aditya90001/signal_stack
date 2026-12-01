from datetime import datetime, timezone
from uuid import uuid4

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from backend.db import Base
from backend.models import (
    Company,
    Development,
    Document,
    Source,
)
from backend.services.audit import run_audit
from backend.services.brief import generate_brief


def _session_factory() -> tuple[sessionmaker[Session], object]:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, expire_on_commit=False), engine


def test_empty_brief_is_honest_and_has_html_export() -> None:
    factory, engine = _session_factory()
    session = factory()
    company = Company(name="Example Co", url="https://example.co", industry="SaaS")
    session.add(company)
    session.commit()

    brief = generate_brief(session, company.id)

    assert "No significant ranked developments" in brief.markdown
    assert "Fewer than three opportunities" in brief.markdown
    assert "Data Limitations" in brief.markdown
    assert "font-family:Arial" in brief.html
    session.close()
    engine.dispose()


def test_brief_separates_fact_source_and_interpretation() -> None:
    factory, engine = _session_factory()
    session = factory()
    company = Company(name="Evidence Co", url="https://evidence.co", industry="SaaS")
    session.add(company)
    session.flush()
    source = Source(
        company_id=company.id,
        category="competitors",
        name="Official source",
        url="https://official.example/news",
        source_type="web",
        reason="Relevant official news.",
        s_credible=0.9,
    )
    session.add(source)
    session.flush()
    document = Document(
        company_id=company.id,
        source_id=source.id,
        url="https://official.example/news",
        canonical_url="https://official.example/news",
        title="Verified change",
        content="The company launched a verified annual billing plan.",
        content_hash="b" * 64,
        published_at=datetime(2026, 12, 1, tzinfo=timezone.utc),
    )
    session.add(document)
    session.flush()
    development = Development(
        company_id=company.id,
        document_id=document.id,
        category="competitors",
        what_happened="The company launched a verified annual billing plan.",
        event_date=None,
        source_url=document.url,
        evidence_snippet="launched a verified annual billing plan",
        verified_status="verified",
        verification_reason="Official source.",
        why_it_matters="Customers may change renewal behavior.",
        impact_type="revenue",
        urgency=0.6,
        suggested_action="Compare renewal terms with customer cohorts.",
        source_reliability=0.9,
        evidence_strength=0.8,
        strategic_relevance=0.8,
        sc_relevance=0.8,
        sc_impact=0.7,
        sc_urgency=0.6,
        sc_credibility=0.9,
        sc_recency=0.9,
        sc_novelty=1,
        final_score=0.78,
        score_explanation="Test score.",
    )
    session.add(development)
    session.commit()

    brief = generate_brief(session, company.id)

    assert "**Fact:**" in brief.markdown
    assert "**Why it matters:**" in brief.markdown
    assert "[source](https://official.example/news)" in brief.markdown
    assert "“launched a verified annual billing plan”" in brief.markdown
    assert len(brief.html) > 100
    session.close()
    engine.dispose()


def test_audit_persists_dead_duplicate_and_relevance_findings() -> None:
    factory, engine = _session_factory()
    session = factory()
    company = Company(name="Audit Co", url="https://audit.co", industry="B2B")
    session.add(company)
    session.flush()
    source = Source(
        company_id=company.id,
        category="market",
        name="Repeated source",
        url="https://unavailable.example/news",
        source_type="rss",
        reason="Prior market coverage.",
        relevance=0.1,
        fail_count=3,
        status="dead",
    )
    session.add(source)
    session.flush()
    for suffix in ("one", "two"):
        session.add(
            Document(
                company_id=company.id,
                source_id=source.id,
                url=f"https://unavailable.example/{suffix}",
                canonical_url="https://unavailable.example/news",
                title="Duplicate",
                content="The same canonical news item.",
                content_hash=suffix * 64,
            )
        )
    session.commit()

    report = run_audit(session, company_id=company.id)

    findings = report.findings
    assert findings["dead_urls"]
    assert findings["duplicate_documents"]
    assert findings["declining_relevance"]
    assert findings["inactive_or_failed_sources"]
    assert "Source Audit" in report.markdown
    session.close()
    engine.dispose()
