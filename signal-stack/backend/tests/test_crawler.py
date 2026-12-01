import asyncio
import json
from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from backend.db import Base
from backend.models import (
    Company,
    CrawlRun,
    Document,
    Source,
    SourceCheck,
)
from backend.services import classifier
from backend.services import crawler
from backend.services.classifier import ClassificationBatch, ClassifiedDocument
from backend.services.crawler import FetchedItem, HttpResult
from backend.services.dedup import content_hash, normalize_url


def _session_factory() -> tuple[sessionmaker[Session], object]:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, expire_on_commit=False), engine


def test_normalize_url_removes_tracking_and_fragment() -> None:
    assert normalize_url(
        "HTTPS://Example.COM:443/news/?utm_source=mail&id=4#top"
    ) == "https://example.com/news?id=4"


def test_private_destination_is_blocked() -> None:
    with pytest.raises(crawler.CrawlBlocked, match="non-public"):
        crawler._validate_public_url("http://127.0.0.1/private")


def test_redirect_target_is_validated(monkeypatch: pytest.MonkeyPatch) -> None:
    requested: list[str] = []
    validated: list[str] = []

    class FakeResponse:
        def __init__(self, status_code: int, headers: dict[str, str], url: str) -> None:
            self.status_code = status_code
            self.headers = headers
            self.url = url
            self.is_redirect = status_code in {301, 302, 303, 307, 308}
            self.is_permanent_redirect = status_code in {301, 308}

        def close(self) -> None:
            return None

        def iter_content(self, chunk_size: int):
            return iter([b"body"[:chunk_size]])

    class FakeSession:
        def get(self, url: str, **kwargs: object) -> FakeResponse:
            assert kwargs["allow_redirects"] is False
            requested.append(url)
            if len(requested) == 1:
                return FakeResponse(302, {"Location": "https://second.example/"}, url)
            return FakeResponse(200, {"Content-Type": "text/plain"}, url)

    monkeypatch.setattr(crawler, "_validate_public_url", validated.append)
    monkeypatch.setattr(crawler, "_throttle", lambda *_: None)
    monkeypatch.setattr(crawler, "_robots_allowed", lambda *_: (True, 0.0))
    result = crawler._request(FakeSession(), "https://first.example/")

    assert result.status_code == 200
    assert requested == [
        "https://first.example/",
        "https://second.example/",
    ]
    assert validated[0] == requested[0]
    assert validated[-1] == requested[-1]
    assert validated.count(requested[-1]) == 2


def test_robots_rules_are_cached_by_domain(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = []
    monkeypatch.setattr(crawler, "_ROBOTS_CACHE", {})

    def fake_request(session, url, **kwargs):
        assert session is not None
        assert kwargs["follow_redirects"] is False
        calls.append(url)
        return HttpResult(
            status_code=200,
            headers={"Content-Type": "text/plain"},
            url=url,
            content=b"User-agent: *\nDisallow: /private\nCrawl-delay: 3\n",
        )

    monkeypatch.setattr(crawler, "_request", fake_request)
    session = object()

    assert crawler._robots_allowed(session, "https://robots.example/public") == (
        True,
        3.0,
    )
    assert crawler._robots_allowed(session, "https://robots.example/private") == (
        False,
        3.0,
    )
    assert len(calls) == 1


def test_feed_only_returns_items_newer_than_last_success() -> None:
    feed = b"""<?xml version="1.0"?>
    <rss version="2.0"><channel><title>Customer feed</title>
      <item><title>Older complaint</title><link>https://feed.example/old</link>
        <description>Old issue.</description><pubDate>Mon, 01 Jan 2024 00:00:00 GMT</pubDate></item>
      <item><title>New complaint</title><link>https://feed.example/new</link>
        <description>We still need clearer pricing.</description><pubDate>Mon, 01 Jan 2026 00:00:00 GMT</pubDate></item>
    </channel></rss>"""
    source = Source(
        company_id="00000000-0000-0000-0000-000000000001",
        category="customers",
        name="Public customer feed",
        url="https://feed.example/rss",
        source_type="reddit",
        reason="Test feed.",
    )

    items, found = crawler._fetch_feed(
        source,
        feed,
        datetime(2025, 1, 1, tzinfo=timezone.utc),
    )

    assert found == 2
    assert len(items) == 1
    assert items[0].content == "We still need clearer pricing."
    assert items[0].published_at == datetime(2026, 1, 1, tzinfo=timezone.utc)


def test_hacker_news_public_text_is_preserved() -> None:
    items, found = crawler._fetch_hn(
        json.dumps(
            {
                "hits": [
                    {
                        "objectID": "42",
                        "title": "Customer discussion",
                        "comment_text": "<p>We need faster reporting.</p>",
                        "created_at": "2026-01-02T03:04:05Z",
                    }
                ]
            }
        ).encode()
    )

    assert found == 1
    assert items[0].content == "We need faster reporting."
    assert items[0].url == "https://news.ycombinator.com/item?id=42"


def test_web_extraction_keeps_source_date_and_rejects_restricted_pages() -> None:
    page = HttpResult(
        status_code=200,
        headers={"Content-Type": "text/html; charset=utf-8"},
        url="https://public.example/article",
        content=(
            b"<html><head><title>Pricing update</title>"
            b'<meta property="article:published_time" content="2026-03-04T10:00:00Z">'
            b"</head><body><nav>Menu</nav><article>We changed pricing.</article></body></html>"
        ),
    )
    items = crawler._fetch_web(page)

    assert len(items) == 1
    assert items[0].title == "Pricing update"
    assert items[0].content == "We changed pricing."
    assert items[0].published_at == datetime(2026, 3, 4, 10, 0, tzinfo=timezone.utc)

    restricted = HttpResult(
        status_code=200,
        headers={"Content-Type": "text/html; charset=utf-8"},
        url="https://public.example/article",
        content=(
            b"<html><body><p>Sign in to continue reading this article.</p>"
            b"<input type='password'></body></html>"
        ),
    )
    with pytest.raises(crawler.CrawlBlocked, match="login"):
        crawler._fetch_web(restricted)


def test_classifier_persists_structured_tags(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    factory, engine = _session_factory()
    session = factory()
    company = Company(name="Classifier test", url="https://company.example")
    session.add(company)
    session.flush()
    source = Source(
        company_id=company.id,
        category="market",
        name="Public source",
        url="https://public.example/",
        source_type="web",
        reason="Test source.",
    )
    session.add(source)
    session.flush()
    document = Document(
        company_id=company.id,
        source_id=source.id,
        url=source.url,
        canonical_url=source.url,
        title="Company launches a new product",
        content="The company launched a new product this week.",
        content_hash=content_hash("The company launched a new product this week."),
    )
    session.add(document)
    session.flush()

    async def fake_generate(*args: object, **kwargs: object):
        response_model = kwargs.get("response_model", args[2])
        assert response_model is ClassificationBatch
        return ClassificationBatch(
            items=[
                ClassifiedDocument(
                    document_id=document.id,
                    tags=["launch", "product_update"],
                )
            ]
        )

    monkeypatch.setattr(classifier, "generate_structured_response", fake_generate)
    count, error = asyncio.run(classifier.classify_documents(session, [document]))

    assert count == 1
    assert error is None
    assert document.classification_tags == ["launch", "product_update"]

    session.close()
    engine.dispose()


def test_changed_page_creates_version_and_cross_url_duplicate_is_linked() -> None:
    factory, engine = _session_factory()
    session = factory()
    company = Company(name="Dedup test", url="https://company.example")
    session.add(company)
    session.flush()
    source = Source(
        company_id=company.id,
        category="market",
        name="Public page",
        url="https://public.example/",
        source_type="web",
        reason="Test source.",
    )
    session.add(source)
    session.commit()

    original, created = crawler._record_document(
        session,
        company.id,
        source.id,
        FetchedItem(
            url="https://public.example/article?utm_medium=email",
            title="Article",
            content="Original page content.",
            published_at=None,
        ),
    )
    assert created and original is not None

    changed, created = crawler._record_document(
        session,
        company.id,
        source.id,
        FetchedItem(
            url="https://public.example/article",
            title="Article",
            content="Updated page content.",
            published_at=None,
        ),
    )
    assert created and changed is not None
    assert changed.canonical_url == original.canonical_url
    assert changed.content_hash != original.content_hash
    assert changed.duplicate_of is None

    duplicate, created = crawler._record_document(
        session,
        company.id,
        source.id,
        FetchedItem(
            url="https://mirror.example/article",
            title="Mirrored article",
            content="Original page content.",
            published_at=None,
        ),
    )
    assert created and duplicate is not None
    assert duplicate.duplicate_of == original.id

    session.close()
    engine.dispose()


def test_crawl_persists_documents_checks_failures_and_deduplicates(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    factory, engine = _session_factory()
    session = factory()
    company = Company(name="Crawler test", url="https://company.example")
    session.add(company)
    session.flush()
    source = Source(
        company_id=company.id,
        category="market",
        name="Public RSS",
        url="https://feed.example/rss",
        source_type="rss",
        reason="Test source.",
        status="approved",
    )
    run = CrawlRun(
        company_id=company.id,
        run_type="manual",
        status="queued",
        sources_checked=0,
        new_docs=0,
        errors=[],
    )
    session.add_all([source, run])
    session.commit()

    item = FetchedItem(
        url="https://feed.example/post?utm_source=test",
        title="Public announcement",
        content="An announcement with a stable text body.",
        published_at=datetime(2026, 1, 2, tzinfo=timezone.utc),
    )

    def fake_fetch(source_row: Source, last_success: datetime | None):
        assert source_row.status == "approved"
        assert last_success is None or isinstance(last_success, datetime)
        return [item], 200, 1

    async def fake_classify(session_arg: Session, docs: list[Document]):
        assert session_arg.is_active
        for doc in docs:
            doc.classification_tags = ["launch"]
        return len(docs), None

    monkeypatch.setattr(crawler, "_fetch_source", fake_fetch)
    monkeypatch.setattr(crawler, "classify_documents", fake_classify)

    first = crawler.run_company_crawl(session, company.id, run.id)
    assert first.status == "completed"
    assert first.new_docs == 1
    document = session.scalar(select(Document))
    assert document is not None
    assert document.canonical_url == "https://feed.example/post"
    assert document.content_hash == content_hash(item.content)
    assert document.classification_tags == ["launch"]

    second_run = CrawlRun(
        company_id=company.id,
        run_type="manual",
        status="queued",
        sources_checked=0,
        new_docs=0,
        errors=[],
    )
    session.add(second_run)
    session.commit()
    second = crawler.run_company_crawl(session, company.id, second_run.id)
    assert second.status == "completed"
    assert second.new_docs == 0
    assert len(list(session.scalars(select(Document)))) == 1
    check = session.scalar(
        select(SourceCheck)
        .where(SourceCheck.source_id == source.id)
        .order_by(SourceCheck.checked_at.desc())
    )
    assert check is not None
    assert check.status == "unchanged"
    assert check.items_found == 1
    assert check.new_items == 0

    session.close()
    engine.dispose()


def test_blocked_and_internal_sources_are_recorded_without_crawling(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    factory, engine = _session_factory()
    session = factory()
    company = Company(name="Blocked source test", url="https://company.example")
    session.add(company)
    session.flush()
    blocked_source = Source(
        company_id=company.id,
        category="market",
        name="Restricted source",
        url="https://restricted.example/",
        source_type="web",
        reason="Test blocked source.",
        status="approved",
    )
    upload_source = Source(
        company_id=company.id,
        category="internal",
        name="Internal upload",
        url="https://uploads.example/",
        source_type="upload",
        reason="Handled by upload workflow.",
        status="approved",
    )
    run = CrawlRun(
        company_id=company.id,
        run_type="manual",
        status="queued",
        sources_checked=0,
        new_docs=0,
        errors=[],
    )
    session.add_all([blocked_source, upload_source, run])
    session.commit()

    def blocked_fetch(_source: Source, _last_success: datetime | None):
        assert _source.status == "approved"
        assert _last_success is None
        raise crawler.CrawlBlocked("robots.txt disallows crawling.")

    async def no_classification(_session: Session, _documents: list[Document]):
        assert _session.is_active
        assert not _documents
        return 0, None

    monkeypatch.setattr(crawler, "_fetch_source", blocked_fetch)
    monkeypatch.setattr(crawler, "classify_documents", no_classification)

    result = crawler.run_company_crawl(session, company.id, run.id)
    assert result.status == "failed"
    assert result.sources_checked == 2
    assert result.new_docs == 0
    assert session.get(Source, blocked_source.id).status == "blocked"
    assert session.get(Source, upload_source.id).status == "approved"

    checks = list(
        session.scalars(
            select(SourceCheck).order_by(SourceCheck.source_id, SourceCheck.checked_at)
        )
    )
    assert sorted(check.status for check in checks) == ["blocked", "skipped"]
    assert len(result.errors) == 1

    session.close()
    engine.dispose()
