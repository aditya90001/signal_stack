import asyncio
import ipaddress
import json
import re
import socket
import time
import unicodedata
from dataclasses import dataclass
from typing import Literal
from urllib.parse import urldefrag, urljoin, urlsplit, urlunsplit
from urllib.robotparser import RobotFileParser
from uuid import UUID

import requests
from bs4 import BeautifulSoup
from ddgs import DDGS
from ddgs.exceptions import DDGSException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.models import Company, ProfileField
from backend.services.llm import generate_structured_response


USER_AGENT = "SignalStackResearchBot/0.1"
MAX_PAGES = 9
MAX_PAGE_BYTES = 2_000_000
MAX_PAGE_TEXT = 7_000
MAX_REDIRECTS = 5
FIELD_EVIDENCE_TERMS = {
    "business_summary": (
        "founded", "mission", "vision", "company", "born", "agency", "business",
    ),
    "products_services": (
        "service", "application", "visa", "scholarship", "counseling",
        "test preparation", "course search", "support",
    ),
    "customer_segments": (
        "student", "students", "customer", "customers", "clients", "learners",
    ),
    "positioning": (
        "trusted", "leading", "largest", "unique", "why choose", "personalized",
        "expert", "direct", "hassle-free", "one-stop", "top agency",
    ),
    "industry": (
        "education", "study abroad", "consulting", "agency", "edtech",
        "university",
    ),
    "business_model": (
        "revenue", "fee", "fees", "pricing", "price", "subscription",
        "commission", "paid",
    ),
}


class ResearchError(RuntimeError):
    pass


class ProfileFact(BaseModel):
    value: str = Field(min_length=1)
    status: Literal["verified", "assumption"] = "assumption"
    evidence_url: str | None = None
    evidence_quote: str | None = None


class ResearchProfile(BaseModel):
    business_summary: ProfileFact
    products_services: ProfileFact
    customer_segments: ProfileFact
    positioning: ProfileFact
    industry: ProfileFact
    business_model: ProfileFact


@dataclass(frozen=True)
class PageSnapshot:
    url: str
    title: str
    text: str


@dataclass(frozen=True)
class ResearchContext:
    pages: list[PageSnapshot]
    search_results: list[dict[str, str]]
    warnings: list[str]


def _same_domain(first: str, second: str) -> bool:
    first_host = first.lower().removeprefix("www.").rstrip(".")
    second_host = second.lower().removeprefix("www.").rstrip(".")
    return (
        first_host == second_host
        or first_host.endswith(f".{second_host}")
        or second_host.endswith(f".{first_host}")
    )


def _validate_public_url(url: str, allowed_host: str, require_https: bool) -> None:
    parsed = urlsplit(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ResearchError("Research URLs must use HTTP or HTTPS.")
    if parsed.username or parsed.password:
        raise ResearchError("URLs containing embedded credentials are not allowed.")
    if require_https and parsed.scheme != "https":
        raise ResearchError("HTTPS redirects to HTTP are not allowed.")
    if not _same_domain(parsed.hostname, allowed_host):
        raise ResearchError("Research is limited to the company's own domain.")

    try:
        addresses = socket.getaddrinfo(
            parsed.hostname,
            parsed.port or (443 if parsed.scheme == "https" else 80),
            type=socket.SOCK_STREAM,
        )
    except OSError as exc:
        raise ResearchError("Could not resolve the company website host.") from exc

    if not addresses:
        raise ResearchError("The company website host has no public IP addresses.")
    for address in addresses:
        ip = ipaddress.ip_address(address[4][0].split("%", 1)[0])
        if not ip.is_global:
            raise ResearchError("Private and non-public network addresses are not allowed.")


def _fetch_text(
    session: requests.Session,
    url: str,
    allowed_host: str,
    require_https: bool,
) -> tuple[int, str, str, str]:
    current_url = url
    for _ in range(MAX_REDIRECTS + 1):
        _validate_public_url(current_url, allowed_host, require_https)
        try:
            response = session.get(
                current_url,
                timeout=(4, 12),
                allow_redirects=False,
                stream=True,
            )
        except requests.RequestException as exc:
            raise ResearchError(
                f"Could not fetch a company page ({type(exc).__name__})."
            ) from exc

        if response.is_redirect or response.is_permanent_redirect:
            location = response.headers.get("Location")
            response.close()
            if not location:
                raise ResearchError("The website returned a redirect without a target.")
            current_url = urljoin(current_url, location)
            continue

        content_type = response.headers.get("Content-Type", "").lower()
        declared_size = response.headers.get("Content-Length")
        if declared_size and declared_size.isdigit() and int(declared_size) > MAX_PAGE_BYTES:
            response.close()
            raise ResearchError("The company page exceeds the allowed response size.")

        chunks: list[bytes] = []
        size = 0
        try:
            for chunk in response.iter_content(chunk_size=16_384):
                size += len(chunk)
                if size > MAX_PAGE_BYTES:
                    raise ResearchError("The company page exceeds the allowed response size.")
                chunks.append(chunk)
            encoding = response.encoding or "utf-8"
            content = b"".join(chunks).decode(encoding, errors="replace")
            return response.status_code, content_type, response.url, content
        finally:
            response.close()

    raise ResearchError("The company website exceeded the redirect limit.")


def _robots_parser(
    session: requests.Session,
    site_url: str,
    site_host: str,
    require_https: bool,
    warnings: list[str],
) -> RobotFileParser:
    parsed = urlsplit(site_url)
    robots_url = urlunsplit((parsed.scheme, parsed.netloc, "/robots.txt", "", ""))
    parser = RobotFileParser(robots_url)
    try:
        status, _, final_url, body = _fetch_text(
            session, robots_url, site_host, require_https
        )
    except ResearchError as exc:
        warnings.append(f"Could not verify robots.txt; crawling was blocked: {exc}")
        parser.parse(["User-agent: *", "Disallow: /"])
        return parser

    if status in (404, 410):
        parser.parse(["User-agent: *", "Allow: /"])
    elif status == 200:
        parser.set_url(final_url)
        parser.parse(body.splitlines())
    else:
        warnings.append(
            f"robots.txt returned HTTP {status}; crawling was blocked for safety."
        )
        parser.parse(["User-agent: *", "Disallow: /"])
    return parser


def _page_snapshot(
    session: requests.Session,
    url: str,
    site_host: str,
    require_https: bool,
) -> tuple[PageSnapshot, list[tuple[int, str, str]]]:
    status, content_type, final_url, body = _fetch_text(
        session, url, site_host, require_https
    )
    if status < 200 or status >= 300:
        raise ResearchError(f"Page returned HTTP {status}.")
    if "text/html" not in content_type and "application/xhtml+xml" not in content_type:
        raise ResearchError("Page did not return HTML content.")

    soup = BeautifulSoup(body, "lxml")
    title = soup.title.get_text(" ", strip=True) if soup.title else ""
    links: list[tuple[int, str, str]] = []
    for anchor in soup.select("a[href]"):
        label = anchor.get_text(" ", strip=True)
        candidate = urldefrag(urljoin(final_url, anchor["href"]))[0]
        candidate_parts = urlsplit(candidate)
        if (
            candidate_parts.scheme not in ("http", "https")
            or not candidate_parts.hostname
            or not _same_domain(candidate_parts.hostname, site_host)
        ):
            continue
        path = candidate_parts.path.lower()
        keywords = (
            "about",
            "product",
            "service",
            "solution",
            "pricing",
            "price",
            "fee",
            "course",
            "program",
            "admission",
            "faq",
            "blog",
            "company",
        )
        score = sum(
            1 for keyword in keywords if keyword in path or keyword in label.lower()
        )
        if score:
            clean_url = urlunsplit(
                (candidate_parts.scheme, candidate_parts.netloc, candidate_parts.path, "", "")
            )
            links.append((score, clean_url, label))

    for tag in soup(["script", "style", "noscript", "svg", "form"]):
        tag.decompose()
    text = re.sub(r"\s+", " ", soup.get_text(" ", strip=True)).strip()
    return PageSnapshot(final_url, title, text[:MAX_PAGE_TEXT]), links


def _search_public_context(company_name: str, warnings: list[str]) -> list[dict[str, str]]:
    queries = [
        f'"{company_name}" reviews',
        f'"{company_name}" competitors',
        f'"{company_name}" news',
        f'"{company_name}" alternatives',
        f'"{company_name}" vs',
    ]
    results: list[dict[str, str]] = []
    with DDGS() as search:
        for query in queries:
            try:
                for item in search.text(query, max_results=3):
                    results.append(
                        {
                            "query": query,
                            "title": str(item.get("title", ""))[:300],
                            "url": str(item.get("href", ""))[:2_000],
                            "snippet": str(item.get("body", ""))[:600],
                        }
                    )
            except DDGSException as exc:
                warnings.append(
                    f"Public search failed for {query!r} ({type(exc).__name__})."
                )
    return results


def collect_company_context(company_url: str, company_name: str) -> ResearchContext:
    parsed = urlsplit(company_url)
    if not parsed.hostname:
        raise ResearchError("Company website must include a valid hostname.")
    site_host = parsed.hostname
    require_https = parsed.scheme == "https"
    start_url = urldefrag(company_url)[0]
    warnings: list[str] = []
    pages: list[PageSnapshot] = []

    with requests.Session() as session:
        session.headers.update(
            {
                "User-Agent": USER_AGENT,
                "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.1",
            }
        )
        robots = _robots_parser(
            session, start_url, site_host, require_https, warnings
        )
        candidates: list[tuple[str, str]] = []
        if robots.can_fetch(USER_AGENT, start_url):
            try:
                homepage, links = _page_snapshot(
                    session, start_url, site_host, require_https
                )
                pages.append(homepage)
                candidates = [
                    (url, label)
                    for _, url, label in sorted(
                        links, key=lambda item: (-item[0], item[1])
                    )
                ]
            except ResearchError as exc:
                warnings.append(f"Homepage was not included: {exc}")
        else:
            warnings.append("robots.txt disallows crawling the company homepage.")

        crawl_delay = robots.crawl_delay(USER_AGENT)
        delay_seconds = max(1.0, float(crawl_delay or 0))
        page_urls: set[str] = {page.url for page in pages}
        last_request = time.monotonic()
        for page_url, _ in candidates:
            if len(pages) >= MAX_PAGES:
                break
            if page_url in page_urls or not robots.can_fetch(USER_AGENT, page_url):
                continue
            if delay_seconds > 15:
                warnings.append(
                    "The site's crawl-delay exceeds 15 seconds; additional pages were skipped."
                )
                break
            pause = delay_seconds - (time.monotonic() - last_request)
            if pause > 0:
                time.sleep(pause)
            try:
                page, _ = _page_snapshot(
                    session, page_url, site_host, require_https
                )
                pages.append(page)
                page_urls.add(page.url)
            except ResearchError as exc:
                warnings.append(f"Page was skipped ({page_url}): {exc}")
            last_request = time.monotonic()

    search_results = _search_public_context(company_name, warnings)
    if not pages and not search_results:
        raise ResearchError(
            "No accessible website text or public search results were found."
        )
    return ResearchContext(pages, search_results, warnings)


def _normalize_quote(value: str) -> str:
    normalized = unicodedata.normalize("NFKC", value)
    normalized = normalized.translate(
        str.maketrans(
            {
                "\u2010": "-",
                "\u2011": "-",
                "\u2012": "-",
                "\u2013": "-",
                "\u2014": "-",
                "\u2015": "-",
                "\u2212": "-",
            }
        )
    )
    return re.sub(r"\s+", " ", normalized).strip().casefold()


def _clean_evidence_quote(value: str) -> str:
    quote = value.strip()
    closing_quote = {'"': '"', "'": "'", "“": "”", "‘": "’"}.get(quote[:1])
    if len(quote) >= 2 and closing_quote == quote[-1]:
        quote = quote[1:-1].strip()
    return re.sub(r"\s+", " ", quote)


def _has_supported_evidence(
    fact: ProfileFact,
    pages_by_url: dict[str, PageSnapshot],
    field_name: str | None = None,
) -> bool:
    if not fact.evidence_url or not fact.evidence_quote:
        return False
    page = pages_by_url.get(fact.evidence_url)
    if page is None:
        return False
    quote = _normalize_quote(_clean_evidence_quote(fact.evidence_quote))
    if not quote or quote not in _normalize_quote(page.text):
        return False
    if field_name is None:
        return True
    return any(
        re.search(rf"(?<!\w){re.escape(term)}(?!\w)", quote)
        for term in FIELD_EVIDENCE_TERMS.get(field_name, ())
    )


async def research_company(
    session: Session,
    company_id: UUID,
    company_name: str,
    company_url: str,
) -> dict[str, object]:
    context = await asyncio.to_thread(
        collect_company_context, company_url, company_name
    )
    if not context.pages and not context.search_results:
        raise ResearchError("No public research material is available for this company.")

    page_payload = [
        {"url": page.url, "title": page.title, "text": page.text}
        for page in context.pages
    ]
    search_payload = context.search_results
    profile = await generate_structured_response(
        "Create a concise, accurate company profile. Use assumptions when unsupported. "
        "Return JSON only.",
        json.dumps(
            {
                "company_name": company_name,
                "company_website": company_url,
                "fetched_pages": page_payload,
                "public_search_results": search_payload,
            },
            ensure_ascii=False,
        ),
        ResearchProfile,
        strict_json=True,
        max_tokens=1200,
    )

    pages_by_url = {page.url: page for page in context.pages}
    verified_count = 0
    for field_name, fact in profile:
        if fact.status == "verified" and _has_supported_evidence(
            fact, pages_by_url, field_name
        ):
            verified_count += 1
            status = "verified"
            evidence_url = fact.evidence_url
            evidence_quote = _clean_evidence_quote(fact.evidence_quote)
            value = evidence_quote
        else:
            status = "assumption"
            evidence_url = None
            evidence_quote = None
            value = fact.value
            if fact.status == "verified":
                context.warnings.append(
                    f"{field_name} was labeled an assumption because its citation "
                    "could not be verified against fetched page text."
                )

        saved = session.scalar(
            select(ProfileField).where(
                ProfileField.company_id == company_id,
                ProfileField.field == field_name,
            )
        )
        if saved is None:
            saved = ProfileField(
                company_id=company_id,
                field=field_name,
                value=value,
                status=status,
                evidence_url=evidence_url,
                evidence_quote=evidence_quote,
            )
            session.add(saved)
        else:
            saved.value = value
            saved.status = status
            saved.evidence_url = evidence_url
            saved.evidence_quote = evidence_quote

        if field_name == "industry":
            company = session.get(Company, company_id)
            if company is not None:
                company.industry = value

    session.commit()
    profile_fields = list(
        session.scalars(
            select(ProfileField)
            .where(ProfileField.company_id == company_id)
            .order_by(ProfileField.field)
        )
    )
    return {
        "company_id": company_id,
        "pages_crawled": len(context.pages),
        "search_results": len(context.search_results),
        "verified_fields": verified_count,
        "warnings": context.warnings,
        "profile": profile_fields,
    }
