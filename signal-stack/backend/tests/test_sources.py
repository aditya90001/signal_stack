import asyncio

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from backend.db import Base
from backend.models import Company, Competitor, Source
from backend.routers import sources as sources_router
from backend.services.discovery import _public_url


def _session_factory():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, expire_on_commit=False), engine


def test_public_url_rejects_private_targets() -> None:
    assert not _public_url("http://127.0.0.1/internal")
    assert not _public_url("ftp://example.com/file")
    assert not _public_url("http://user:pass@example.com")


def test_source_crud_and_approve_all(monkeypatch) -> None:
    factory, engine = _session_factory()
    session = factory()
    company = Company(name="Discovery Test", url="https://example.com")
    session.add(company)
    session.commit()

    source = Source(
        company_id=company.id,
        category="market",
        name="Industry News",
        url="https://news.example.com/rss",
        source_type="rss",
        reason="Tracks the industry.",
        status="discovered",
        robots_ok=True,
        relevance=0.8,
    )
    session.add(source)
    competitor = Competitor(
        company_id=company.id,
        name="Example Competitor",
        url="https://competitor.example.com",
        kind="direct",
        why_relevant="Directly serves the same customer problem.",
    )
    session.add(competitor)
    session.commit()

    listed = sources_router.list_sources(company.id, None, session)
    assert listed[0].url == "https://news.example.com/rss"

    approved = sources_router.approve_all_sources(company.id, session)
    assert len(approved) == 1
    assert approved[0].status == "approved"

    competitors = sources_router.list_competitors(company.id, session)
    assert len(competitors) == 1
    assert competitors[0].kind == "direct"

    session.close()
    engine.dispose()
