from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from backend.db import Base
from backend.models import Company, CustomerSignal, Document, Source
from backend.services.internal_intel import (
    InternalExtractionError,
    extract_findings,
    extract_upload_text,
    rebuild_customer_signals,
)


def _session_factory() -> tuple[sessionmaker[Session], object]:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, expire_on_commit=False), engine


def test_internal_text_extraction_and_theme_quotes_are_local() -> None:
    content = (
        "Customers said the subscription is too expensive for small teams. "
        "Buyers raised a pricing concern about the subscription. "
        "Several accounts reported a price concern during renewal."
    )

    text = extract_upload_text("sales-notes.txt", content.encode())
    findings = extract_findings(text)

    pricing = next(item for item in findings if item["kind"] == "objection")
    assert pricing["text"] == "Pricing and affordability"
    assert pricing["frequency"] == 3
    assert len(pricing["quotes"]) == 3
    assert pricing["quotes"][0] in content


def test_upload_type_is_validated() -> None:
    try:
        extract_upload_text("notes.exe", b"private content")
    except InternalExtractionError as exc:
        assert "Supported uploads" in str(exc)
    else:
        raise AssertionError("Unsupported file types must be rejected.")


def test_customer_signals_group_public_customer_problems_with_quotes() -> None:
    factory, engine = _session_factory()
    session = factory()
    company = Company(name="Acme", url="https://acme.example", industry="SaaS")
    session.add(company)
    session.flush()
    source = Source(
        company_id=company.id,
        category="customers",
        name="Public forum",
        url="https://forum.example/",
        source_type="reddit",
        reason="Public customer discussions.",
    )
    session.add(source)
    session.flush()
    session.add_all(
        [
            Document(
                company_id=company.id,
                source_id=source.id,
                url="https://forum.example/one",
                canonical_url="https://forum.example/one",
                title="Slow reports",
                content="Users say loading is slow during peak periods.",
                content_hash="1" * 64,
            ),
            Document(
                company_id=company.id,
                source_id=source.id,
                url="https://forum.example/two",
                canonical_url="https://forum.example/two",
                title="Report speed",
                content="Customers report slow performance while their reports load.",
                content_hash="2" * 64,
            ),
        ]
    )
    session.commit()

    assert rebuild_customer_signals(session, company.id) == 1
    signal = session.scalar(select(CustomerSignal))
    assert signal is not None
    assert signal.theme == "Performance and speed"
    assert signal.frequency == 2
    assert len(signal.quotes) == 2
    assert len(signal.source_urls) == 2
    session.close()
    engine.dispose()
