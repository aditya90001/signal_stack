import asyncio
import ipaddress
import json
import logging
import socket
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.parse import urljoin, urlsplit, urlunsplit
from urllib.robotparser import RobotFileParser
from uuid import UUID

import feedparser
import requests
from bs4 import BeautifulSoup
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.db import SessionLocal
from backend.models import (
    Company,
    CrawlRun,
    Document,
    Failure,
    Source,
    SourceCheck,
    utc_now,
)
from backend.services.classifier import classify_documents
from backend.services.dedup import content_hash, find_duplicate, normalize_url


LOGGER = logging.getLogger(__name__)
USER_AGENT = "SignalStackMonitorBot/1.0 (+public-source-monitoring)"
MAX_RESPONSE_BYTES = 2_000_000
MAX_DOCUMENT_TEXT = 50_000
MAX_REDIRECTS = 5
MAX_FEED_ITEMS = 50
MIN_DOMAIN_INTERVAL_SECONDS = 2.0
REQUEST_TIMEOUT = (5, 15)


class CrawlError(RuntimeError):
    pass


class CrawlBlocked(CrawlError):
    pass


@dataclass(frozen=True)
class FetchedItem:
    url: str
    title: str
    content: str
    published_at: datetime | None


@dataclass(frozen=True)
class HttpResult:
    status_code: int
    headers: dict[str, str]
    url: str
    content: bytes


_ROBOTS_CACHE: dict[str, RobotFileParser | None] = {}
_DOMAIN_REQUESTS: dict[str, float] = {}
_DOMAIN_LOCK = threading.Lock()


def _validate_public_url(url: str) -> None:
    parsed = urlsplit(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise CrawlBlocked("Only absolute HTTP and HTTPS source URLs are allowed.")
    if parsed.username or parsed.password:
        raise CrawlBlocked("Source URLs with embedded credentials are blocked.")
    try:
        addresses = socket.getaddrinfo(
            parsed.hostname,
            parsed.port or (443 if parsed.scheme == "https" else 80),
            type=socket.SOCK_STREAM,
        )
    except (OSError, ValueError) as exc:
        raise CrawlError("The source hostname could not be resolved.") from exc
    if not addresses:
        raise CrawlBlocked("The source hostname did not resolve to a public address.")
    for address in addresses:
        try:
            ip = ipaddress.ip_address(address[4][0].split("%", 1)[0])
        except ValueError as exc:
            raise CrawlBlocked("The source resolved to an invalid IP address.") from exc
        if not ip.is_global:
            raise CrawlBlocked("Private and non-public network destinations are blocked.")


def _throttle(host: str, delay: float = 0.0) -> None:
    required_interval = max(MIN_DOMAIN_INTERVAL_SECONDS, delay)
    with _DOMAIN_LOCK:
        previous = _DOMAIN_REQUESTS.get(host)
        if previous is not None:
            pause = required_interval - (time.monotonic() - previous)
            if pause > 0:
                time.sleep(pause)
        _DOMAIN_REQUESTS[host] = time.monotonic()


def _request(
    session: requests.Session,
    url: str,
    *,
    robots_delay: float = 0.0,
    follow_redirects: bool = True,
) -> HttpResult:
    current_url = url
    for _ in range(MAX_REDIRECTS + 1):
        _validate_public_url(current_url)
        parsed = urlsplit(current_url)
        _throttle(parsed.hostname or "", robots_delay)
        try:
            response = session.get(
                current_url,
                timeout=REQUEST_TIMEOUT,
                allow_redirects=False,
                stream=True,
            )
        except requests.RequestException as exc:
            raise CrawlError(f"Source request failed ({type(exc).__name__}).") from exc

        if response.is_redirect or response.is_permanent_redirect:
            location = response.headers.get("Location")
            redirect_status = response.status_code
            redirect_headers = {
                str(key): str(value) for key, value in response.headers.items()
            }
            response.close()
            if not location:
                raise CrawlError("Source returned a redirect without a target.")
            redirect_url = urljoin(current_url, location)
            if not follow_redirects:
                return HttpResult(
                    status_code=redirect_status,
                    headers=redirect_headers,
                    url=current_url,
                    content=b"",
                )
            previous_host = urlsplit(current_url).hostname
            current_url = redirect_url
            if (urlsplit(current_url).hostname or "").casefold() != (
                previous_host or ""
            ).casefold():
                _validate_public_url(current_url)
                redirect_allowed, redirect_delay = _robots_allowed(
                    session,
                    current_url,
                )
                if not redirect_allowed:
                    raise CrawlBlocked(
                        "Redirect target disallows crawling in its robots.txt."
                    )
                robots_delay = max(robots_delay, redirect_delay)
            continue

        headers = {str(key): str(value) for key, value in response.headers.items()}
        declared_size = headers.get("Content-Length", "")
        if declared_size.isdigit() and int(declared_size) > MAX_RESPONSE_BYTES:
            response.close()
            raise CrawlBlocked("Source response exceeds the configured size limit.")

        chunks: list[bytes] = []
        total_size = 0
        try:
            for chunk in response.iter_content(chunk_size=16_384):
                if not chunk:
                    continue
                total_size += len(chunk)
                if total_size > MAX_RESPONSE_BYTES:
                    raise CrawlBlocked(
                        "Source response exceeds the configured size limit."
                    )
                chunks.append(chunk)
            return HttpResult(
                status_code=response.status_code,
                headers=headers,
                url=response.url,
                content=b"".join(chunks),
            )
        finally:
            response.close()
    raise CrawlBlocked("Source exceeded the redirect limit.")


def _robots_allowed(
    session: requests.Session,
    url: str,
) -> tuple[bool, float]:
    parsed = urlsplit(url)
    host = parsed.hostname or ""
    origin = urlunsplit((parsed.scheme, parsed.netloc, "", "", ""))
    if host not in _ROBOTS_CACHE:
        robots_url = urljoin(origin + "/", "robots.txt")
        try:
            result = _request(
                session,
                robots_url,
                follow_redirects=False,
            )
        except CrawlError:
            _ROBOTS_CACHE[host] = None
            return False, 0.0
        if result.status_code in {404, 410}:
            parser = RobotFileParser(robots_url)
            parser.parse(["User-agent: *", "Allow: /"])
            _ROBOTS_CACHE[host] = parser
        elif result.status_code == 200:
            parser = RobotFileParser(result.url)
            parser.parse(result.content.decode("utf-8", errors="replace").splitlines())
            _ROBOTS_CACHE[host] = parser
        else:
            _ROBOTS_CACHE[host] = None

    parser = _ROBOTS_CACHE[host]
    if parser is None:
        return False, 0.0
    delay = parser.crawl_delay(USER_AGENT) or parser.crawl_delay("*") or 0
    return parser.can_fetch(USER_AGENT, url), float(delay)


def _decode_content(content: bytes, headers: dict[str, str]) -> str:
    content_type = headers.get("Content-Type", "")
    charset = "utf-8"
    for part in content_type.split(";")[1:]:
        name, separator, value = part.strip().partition("=")
        if separator and name.casefold() == "charset":
            charset = value.strip('"\' ')
            break
    try:
        return content.decode(charset, errors="replace")
    except LookupError:
        return content.decode("utf-8", errors="replace")


def _check_response(result: HttpResult) -> None:
    if result.status_code in {401, 402, 403, 407, 429}:
        raise CrawlBlocked(f"Source denied access (HTTP {result.status_code}).")
    if result.status_code < 200 or result.status_code >= 300:
        raise CrawlError(f"Source returned HTTP {result.status_code}.")


def _is_restricted_page(url: str, soup: BeautifulSoup) -> bool:
    path = urlsplit(url).path.casefold().split("/")
    if any(segment in {"login", "signin", "sign-in", "captcha", "subscribe"} for segment in path):
        return True
    if soup.select_one('input[type="password"]'):
        return True
    text = soup.get_text(" ", strip=True).casefold()
    markers = (
        "verify you are human",
        "complete the captcha",
        "subscribe to continue reading",
        "sign in to continue reading",
        "log in to continue reading",
        "this content is for subscribers",
    )
    return any(marker in text for marker in markers)


def _published_date(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = parsedate_to_datetime(value)
    except (TypeError, ValueError, OverflowError):
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _entry_date(entry: Any) -> datetime | None:
    date_value = entry.get("published") or entry.get("updated")
    parsed = _published_date(str(date_value)) if date_value else None
    if parsed:
        return parsed
    parsed_struct = entry.get("published_parsed") or entry.get("updated_parsed")
    if parsed_struct:
        try:
            return datetime(*parsed_struct[:6], tzinfo=timezone.utc)
        except (TypeError, ValueError):
            return None
    return None


def _entry_text(entry: Any) -> str:
    value = entry.get("summary") or entry.get("description") or ""
    contents = entry.get("content") or []
    if contents:
        value = " ".join(
            [value, *(str(item.get("value", "")) for item in contents)]
        )
    return BeautifulSoup(str(value), "lxml").get_text(" ", strip=True)[:MAX_DOCUMENT_TEXT]


def _last_success_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _fetch_feed(
    source: Source,
    content: bytes,
    last_success: datetime | None,
) -> tuple[list[FetchedItem], int]:
    parsed = feedparser.parse(content)
    published_after = _last_success_utc(last_success)
    items: list[FetchedItem] = []
    for entry in parsed.entries[:MAX_FEED_ITEMS]:
        link = str(entry.get("link", "")).strip()
        text = _entry_text(entry)
        if not link or not text:
            continue
        published = _entry_date(entry)
        if published_after and published and published <= published_after:
            continue
        items.append(
            FetchedItem(
                url=link,
                title=str(entry.get("title", source.name))[:1_000],
                content=text,
                published_at=published,
            )
        )
    return items, len(parsed.entries)


def _fetch_hn(content: bytes) -> tuple[list[FetchedItem], int]:
    try:
        payload = json.loads(content)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise CrawlError("Hacker News endpoint returned invalid JSON.") from exc
    hits = payload.get("hits", []) if isinstance(payload, dict) else []
    items: list[FetchedItem] = []
    for hit in hits[:MAX_FEED_ITEMS]:
        if not isinstance(hit, dict):
            continue
        object_id = str(hit.get("objectID", ""))
        if not object_id:
            continue
        item_url = str(hit.get("url") or f"https://news.ycombinator.com/item?id={object_id}")
        title = str(hit.get("title") or hit.get("story_title") or "Hacker News discussion")
        text = str(hit.get("story_text") or hit.get("comment_text") or title)
        text = BeautifulSoup(text, "lxml").get_text(" ", strip=True)
        published = _published_date(str(hit.get("created_at", "")))
        if text:
            items.append(
                FetchedItem(
                    url=item_url,
                    title=title[:1_000],
                    content=text[:MAX_DOCUMENT_TEXT],
                    published_at=published,
                )
            )
    return items, len(hits)


def _fetch_web(result: HttpResult) -> list[FetchedItem]:
    content_type = result.headers.get("Content-Type", "").casefold()
    if "html" not in content_type and "xhtml" not in content_type:
        raise CrawlError("Web source did not return HTML.")
    html = _decode_content(result.content, result.headers)
    soup = BeautifulSoup(html, "lxml")
    if _is_restricted_page(result.url, soup):
        raise CrawlBlocked("Source appears to require login, subscription, or captcha.")

    title = soup.title.get_text(" ", strip=True) if soup.title else result.url
    published = _published_date(result.headers.get("Last-Modified"))
    for selector in (
        'meta[property="article:published_time"]',
        'meta[name="date"]',
        'meta[name="pubdate"]',
    ):
        meta = soup.select_one(selector)
        if meta and meta.get("content"):
            published = _published_date(str(meta["content"])) or published
            if published:
                break

    if soup.head:
        soup.head.decompose()
    for tag in soup(["script", "style", "noscript", "svg", "form", "nav", "footer"]):
        tag.decompose()
    text = " ".join(soup.get_text(" ", strip=True).split())
    if not text:
        return []
    return [
        FetchedItem(
            url=result.url,
            title=title[:1_000],
            content=text[:MAX_DOCUMENT_TEXT],
            published_at=published,
        )
    ]


def _fetch_source(
    source: Source,
    last_success: datetime | None,
) -> tuple[list[FetchedItem], int, int]:
    if source.source_type == "upload":
        raise CrawlBlocked("Internal uploads are managed through the upload workflow.")
    with requests.Session() as session:
        session.headers.update(
            {
                "User-Agent": USER_AGENT,
                "Accept": "text/html,application/xhtml+xml,application/rss+xml,application/atom+xml,application/json;q=0.9,*/*;q=0.5",
            }
        )
        allowed, crawl_delay = _robots_allowed(session, source.url)
        if not allowed:
            raise CrawlBlocked("robots.txt disallows crawling or could not be verified.")
        result = _request(session, source.url, robots_delay=crawl_delay)
        _check_response(result)
        if source.source_type in {"rss", "reddit", "news_query"}:
            items, found = _fetch_feed(
                source,
                result.content,
                last_success,
            )
        elif source.source_type == "hn":
            items, found = _fetch_hn(result.content)
        elif source.source_type == "web":
            items = _fetch_web(result)
            found = len(items)
        else:
            raise CrawlError(f"Unsupported source type: {source.source_type}")

        permitted_items: list[FetchedItem] = []
        for item in items:
            try:
                _validate_public_url(item.url)
                normalize_url(item.url)
            except (CrawlBlocked, ValueError):
                continue
            permitted_items.append(item)
        return permitted_items, result.status_code, found


def _record_document(
    session: Session,
    company_id: UUID,
    source_id: UUID,
    item: FetchedItem,
) -> tuple[Document | None, bool]:
    canonical_url = normalize_url(item.url)
    digest = content_hash(item.content)
    existing, duplicate = find_duplicate(
        session,
        company_id,
        canonical_url,
        digest,
    )
    if existing is not None:
        return None, False
    document = Document(
        company_id=company_id,
        source_id=source_id,
        url=item.url,
        canonical_url=canonical_url,
        title=item.title,
        content=item.content,
        content_hash=digest,
        published_at=item.published_at,
        duplicate_of=duplicate.id if duplicate is not None else None,
    )
    session.add(document)
    session.flush()
    return document, True


def run_company_crawl(
    session: Session,
    company_id: UUID,
    run_id: UUID,
) -> CrawlRun:
    run = session.get(CrawlRun, run_id)
    if run is None or run.company_id != company_id:
        raise LookupError("Crawl run not found for this company.")
    if session.get(Company, company_id) is None:
        raise LookupError("Company not found.")

    run.status = "running"
    run.started_at = utc_now()
    run.errors = []
    session.commit()

    sources = list(
        session.scalars(
            select(Source)
            .where(
                Source.company_id == company_id,
                Source.status == "approved",
            )
            .order_by(Source.category, Source.name)
        )
    )
    documents_to_classify: list[Document] = []
    errors: list[dict[str, str]] = []
    successful_sources = 0
    new_documents = 0

    for source in sources:
        source_checked_at = utc_now()
        source.last_checked = source_checked_at
        if source.source_type == "upload":
            session.add(
                SourceCheck(
                    source_id=source.id,
                    checked_at=source_checked_at,
                    status="skipped",
                    items_found=0,
                    new_items=0,
                    error="Internal sources are handled by the upload workflow.",
                )
            )
            run.sources_checked += 1
            session.commit()
            continue
        try:
            items, http_status, items_found = _fetch_source(source, source.last_success)
            inserted = 0
            for item in items:
                document, was_inserted = _record_document(
                    session,
                    company_id,
                    source.id,
                    item,
                )
                if was_inserted and document is not None:
                    inserted += 1
                    if document.duplicate_of is None:
                        documents_to_classify.append(document)
            source.fail_count = 0
            source.last_success = source_checked_at
            source.robots_ok = True
            successful_sources += 1
            new_documents += inserted
            session.add(
                SourceCheck(
                    source_id=source.id,
                    checked_at=source_checked_at,
                    status="success" if inserted else "unchanged",
                    http_status=http_status,
                    items_found=items_found,
                    new_items=inserted,
                )
            )
        except CrawlBlocked as exc:
            source.status = "blocked"
            source.robots_ok = False
            source.fail_count += 1
            message = str(exc)
            errors.append({"source_id": str(source.id), "name": source.name, "error": message})
            session.add(
                SourceCheck(
                    source_id=source.id,
                    checked_at=source_checked_at,
                    status="blocked",
                    items_found=0,
                    new_items=0,
                    error=message,
                )
            )
            session.add(
                Failure(
                    job="crawl",
                    company_id=company_id,
                    error=f"{source.name}: {message}",
                    created_at=source_checked_at,
                )
            )
        except CrawlError as exc:
            source.fail_count += 1
            message = str(exc)
            errors.append({"source_id": str(source.id), "name": source.name, "error": message})
            session.add(
                SourceCheck(
                    source_id=source.id,
                    checked_at=source_checked_at,
                    status="failed",
                    items_found=0,
                    new_items=0,
                    error=message,
                )
            )
            session.add(
                Failure(
                    job="crawl",
                    company_id=company_id,
                    error=f"{source.name}: {message}",
                    created_at=source_checked_at,
                )
            )
        run.sources_checked += 1
        run.new_docs = new_documents
        session.commit()

    classification_error = None
    if documents_to_classify:
        _, classification_error = asyncio.run(
            classify_documents(session, documents_to_classify)
        )
        if classification_error:
            errors.append(
                {"source_id": "", "name": "classification", "error": classification_error}
            )
            session.add(
                Failure(
                    job="classification",
                    company_id=company_id,
                    error=classification_error,
                )
            )

    run.sources_checked = len(sources)
    run.new_docs = new_documents
    run.errors = errors
    if not errors:
        run.status = "completed"
    elif successful_sources:
        run.status = "partial"
    else:
        run.status = "failed"
    run.finished_at = utc_now()
    session.commit()
    session.refresh(run)
    return run


def execute_crawl_run(company_id: UUID, run_id: UUID) -> None:
    with SessionLocal() as session:
        try:
            run_company_crawl(session, company_id, run_id)
        except Exception as exc:
            LOGGER.exception("Crawl run %s failed unexpectedly", run_id)
            run = session.get(CrawlRun, run_id)
            if run is not None:
                run.status = "failed"
                run.finished_at = utc_now()
                run.errors = [
                    {"source_id": "", "name": "crawl", "error": type(exc).__name__}
                ]
                session.add(
                    Failure(
                        job="crawl",
                        company_id=company_id,
                        error=f"Unexpected crawl failure ({type(exc).__name__}).",
                    )
                )
                session.commit()
