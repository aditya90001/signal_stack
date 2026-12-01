import ipaddress
import socket
from urllib.parse import quote_plus, urlsplit, urlunsplit
from urllib.robotparser import RobotFileParser
from uuid import UUID

import requests
from ddgs import DDGS
from ddgs.exceptions import DDGSException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.models import (
    Company,
    Competitor,
    InterviewQA,
    ProfileField,
    Source,
)
from backend.services.llm import generate_structured_response
from backend.services.llm import LLMOutputError, LLMProviderError


USER_AGENT = "SignalStackMonitorBot/1.0"
MAX_PAGE_BYTES = 1_000_000


class DiscoveryCompetitor(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    url: str = Field(min_length=1, max_length=2_000)
    kind: str = Field(pattern="^(direct|substitute)$")
    why_relevant: str = Field(min_length=8, max_length=2_000)


class DiscoveryCompetitorSet(BaseModel):
    competitors: list[DiscoveryCompetitor] = Field(max_length=12)


class DiscoverySourceCandidate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    url: str = Field(min_length=1, max_length=2_000)
    category: str = Field(pattern="^(customers|competitors|market|internal)$")
    source_type: str = Field(
        pattern="^(rss|web|reddit|hn|news_query|upload)$"
    )
    reason: str = Field(min_length=8, max_length=2_000)
    s_specific: float = Field(ge=0, le=1)
    s_recent: float = Field(ge=0, le=1)
    s_credible: float = Field(ge=0, le=1)


class DiscoverySourceSet(BaseModel):
    sources: list[DiscoverySourceCandidate] = Field(max_length=40)


class DiscoveryError(RuntimeError):
    pass


def _public_url(url: str) -> bool:
    try:
        parsed = urlsplit(url)
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            return False
        if parsed.username or parsed.password:
            return False
        addresses = socket.getaddrinfo(
            parsed.hostname,
            parsed.port or (443 if parsed.scheme == "https" else 80),
            type=socket.SOCK_STREAM,
        )
        return bool(addresses) and all(
            ipaddress.ip_address(address[4][0].split("%", 1)[0]).is_global
            for address in addresses
        )
    except (OSError, ValueError):
        return False


def _origin(url: str) -> str:
    parsed = urlsplit(url)
    return urlunsplit((parsed.scheme, parsed.netloc, "/", "", ""))


def _robots_allowed(url: str) -> bool:
    try:
        parsed = urlsplit(url)
        robots_url = urlunsplit(
            (parsed.scheme, parsed.netloc, "/robots.txt", "", "")
        )
        parser = RobotFileParser(robots_url)
        response = requests.get(
            robots_url,
            timeout=(4, 8),
            headers={"User-Agent": USER_AGENT},
        )
        if response.status_code == 404:
            return True
        if response.status_code != 200:
            return False
        parser.parse(response.text.splitlines())
        return parser.can_fetch(USER_AGENT, url)
    except requests.RequestException:
        return False


def _search(query: str, limit: int = 5) -> list[dict[str, str]]:
    try:
        with DDGS() as search:
            items = list(search.text(query, max_results=limit))
        return [
            {
                "title": str(item.get("title", ""))[:300],
                "url": str(item.get("href", ""))[:2_000],
                "snippet": str(item.get("body", ""))[:600],
            }
            for item in items
        ]
    except DDGSException:
        return []


def _company_context(
    session: Session,
    company_id: UUID,
) -> tuple[list[ProfileField], list[InterviewQA]]:
    profile = list(
        session.scalars(
            select(ProfileField).where(ProfileField.company_id == company_id)
        )
    )
    history = list(
        session.scalars(
            select(InterviewQA)
            .where(InterviewQA.company_id == company_id)
            .order_by(InterviewQA.idx)
        )
    )
    return profile, history


async def discover_company_sources(
    session: Session,
    company_id: UUID,
) -> dict[str, object]:
    company = session.get(Company, company_id)
    if company is None:
        raise DiscoveryError("Company not found.")

    profile, history = _company_context(session, company_id)
    profile_text = " ".join(
        [
            *(field.value for field in profile),
            *(item.answer or "" for item in history if not item.skipped),
        ]
    )

    competitor_queries = DiscoverySourceSet(sources=[])
    try:
        competitor_queries = await generate_structured_response(
            "Generate concise public search queries for direct competitors and substitutes.",
            f"""
Company: {company.name}
Website: {company.url}
Industry: {company.industry or "unknown"}
Profile and founder context: {profile_text[:8_000]}

Generate 5 competitor or substitute search queries. Return JSON as a list
of objects under a "sources" key. Each object must have name, url, category,
source_type, reason, s_specific, s_recent, and s_credible. Candidate URLs may
be generic domains or search sources; they will be verified in code.
""",
            DiscoverySourceSet,
            strict_json=True,
            use_cache=False,
            max_tokens=1_500,
        )
    except (LLMOutputError, LLMProviderError):
        competitor_queries = DiscoverySourceSet(sources=[])

    search_results: list[dict[str, str]] = []
    queries = [
        f'"{company.name}" competitors',
        f'"{company.name}" alternatives',
        f'"{company.name}" vs',
    ]
    for query in queries:
        search_results.extend(_search(query, 4))

    competitors: list[DiscoveryCompetitor] = []
    seen_competitor_hosts: set[str] = set()
    candidate_rows = [
        row
        for row in competitor_queries.sources
        if _public_url(row.url)
    ]
    for result in search_results:
        url = result["url"]
        if not _public_url(url):
            continue
        name = result["title"].strip() or urlsplit(url).hostname or "Competitor"
        candidate_rows.append(
            DiscoverySourceCandidate(
                name=name[:255],
                url=_origin(url),
                category="competitors",
                source_type="web",
                reason=result["snippet"] or f"Public search result for {company.name}.",
                s_specific=0.7,
                s_recent=0.6,
                s_credible=0.6,
            )
        )

    for candidate in candidate_rows:
        if len(competitors) >= 10:
            break
        try:
            parsed = urlsplit(candidate.url)
            host = (parsed.hostname or "").removeprefix("www.")
        except ValueError:
            continue
        if not host or host in seen_competitor_hosts:
            continue
        if host in (urlsplit(company.url).hostname or "").removeprefix("www."):
            continue
        if not _robots_allowed(candidate.url):
            continue

        try:
            classified = await generate_structured_response(
                "Classify a candidate as a direct competitor or substitute.",
                f"""
Target company: {company.name}
Target context: {profile_text[:5_000]}
Candidate: {candidate.name}
Candidate URL: {candidate.url}
Candidate reason: {candidate.reason}
Return direct/substitute classification and why this candidate is relevant.
""",
                DiscoveryCompetitor,
                strict_json=True,
                use_cache=False,
                max_tokens=500,
            )
        except (LLMOutputError, LLMProviderError):
            classified = DiscoveryCompetitor(
                name=candidate.name,
                url=candidate.url,
                kind="direct",
                why_relevant=candidate.reason,
            )
        competitors.append(classified)
        seen_competitor_hosts.add(host)

    saved_competitors: list[Competitor] = []
    for item in competitors:
        existing = session.scalar(
            select(Competitor).where(
                Competitor.company_id == company_id,
                Competitor.url == item.url,
            )
        )
        if existing is None:
            existing = Competitor(
                company_id=company_id,
                name=item.name,
                url=item.url,
                kind=item.kind,
                why_relevant=item.why_relevant,
            )
            session.add(existing)
        else:
            existing.name = item.name
            existing.kind = item.kind
            existing.why_relevant = item.why_relevant
        saved_competitors.append(existing)
    session.flush()

    source_set = DiscoverySourceSet(sources=[])
    try:
        source_set = await generate_structured_response(
            "Discover a focused intelligence source stack for this company.",
            f"""
Company: {company.name}
Industry: {company.industry or "unknown"}
Context: {profile_text[:8_000]}
Competitors: {[{"name": item.name, "url": item.url} for item in competitors[:10]]}

Return 20-30 high-value sources across customers, competitors, and market.
Include public, approved-source candidates only. Use HTTP/HTTPS URLs.
Customers should use Reddit search RSS URLs when useful.
Competitors should include their web, RSS, or Google News RSS URLs.
Market should include official regulators, industry associations, official
sites, Google News RSS queries, and HN queries. Never include paywalled,
login-required, or social profile URLs.
""",
            DiscoverySourceSet,
            strict_json=True,
            use_cache=False,
            max_tokens=3_500,
        )
    except (LLMOutputError, LLMProviderError):
        source_set = DiscoverySourceSet(sources=[])

    warnings: list[str] = []
    if not search_results:
        warnings.append("Public DDGS searches were unavailable; source discovery used model-generated candidates.")

    source_candidates = list(source_set.sources)

    problem_words = [
        word.strip(".,;:-")
        for word in profile_text.split()
        if len(word.strip(".,;:-")) >= 5
    ]
    unique_problem_terms: list[str] = []
    for word in problem_words:
        normalized = word.casefold()
        if normalized not in unique_problem_terms:
            unique_problem_terms.append(normalized)
        if len(unique_problem_terms) >= 12:
            break
    for term in unique_problem_terms:
        encoded = quote_plus(term)
        source_candidates.append(
            DiscoverySourceCandidate(
                name=f"Reddit discussion: {term}",
                url=f"https://www.reddit.com/search.rss?q={encoded}&sort=new",
                category="customers",
                source_type="reddit",
                reason=f"Monitors public customer language and unmet needs related to {term}.",
                s_specific=0.8,
                s_recent=0.9,
                s_credible=0.5,
            )
        )

    market_queries = [
        f"{company.industry or company.name} regulators",
        f"{company.industry or company.name} industry association",
        f"{company.industry or company.name} market news",
    ]
    for market_query in market_queries:
        for result in _search(market_query, 3):
            if not _public_url(result["url"]):
                continue
            source_candidates.append(
                DiscoverySourceCandidate(
                    name=(result["title"] or market_query)[:255],
                    url=_origin(result["url"]),
                    category="market",
                    source_type="web",
                    reason=result["snippet"] or f"Public market source discovered for {market_query}.",
                    s_specific=0.8,
                    s_recent=0.7,
                    s_credible=0.7,
                )
            )

    for competitor in competitors[:8]:
        encoded = quote_plus(competitor.name)
        source_candidates.append(
            DiscoverySourceCandidate(
                name=f"{competitor.name[:230]} Google News",
                url=f"https://news.google.com/rss/search?q={encoded}&hl=en-US&gl=US&ceid=US:en",
                category="competitors",
                source_type="news_query",
                reason=f"Tracks public news and announcements involving {competitor.name}.",
                s_specific=0.9,
                s_recent=0.9,
                s_credible=0.7,
            )
        )

    keywords = (profile_text[:180] or company.name).split()
    keyword_query = " ".join(keywords[:8]).replace(" ", "+")
    source_candidates.append(
        DiscoverySourceCandidate(
            name=f"{company.name} Google News",
            url=f"https://news.google.com/rss/search?q={keyword_query}&hl=en-US&gl=US&ceid=US:en",
            category="market",
            source_type="news_query",
            reason="Tracks market, industry, and company news for the company's actual context.",
            s_specific=0.8,
            s_recent=0.9,
            s_credible=0.7,
        )
    )
    source_candidates.append(
        DiscoverySourceCandidate(
            name="Hacker News Algolia",
            url=f"https://hn.algolia.com/api/v1/search_by_date?query={keyword_query}",
            category="market",
            source_type="hn",
            reason="Monitors public technology and market discussion matching the company context.",
            s_specific=0.7,
            s_recent=0.9,
            s_credible=0.6,
        )
    )

    saved_sources: list[Source] = []
    seen_urls: set[str] = set()
    for candidate in source_candidates:
        url = candidate.url.strip()
        if url in seen_urls or not _public_url(url):
            continue
        seen_urls.add(url)

        robots_ok = _robots_allowed(url)
        status = "discovered"
        if not robots_ok:
            status = "blocked"
            warnings.append(f"Blocked or robots-unavailable: {url}")

        existing = session.scalar(
            select(Source).where(
                Source.company_id == company_id,
                Source.url == url,
            )
        )
        if existing is None:
            existing = Source(
                company_id=company_id,
                category=candidate.category,
                name=candidate.name,
                url=url,
                source_type=candidate.source_type,
                reason=candidate.reason,
                s_specific=candidate.s_specific,
                s_recent=candidate.s_recent,
                s_credible=candidate.s_credible,
                status=status,
                robots_ok=robots_ok,
                relevance=(candidate.s_specific + candidate.s_recent + candidate.s_credible) / 3,
            )
            session.add(existing)
        else:
            existing.category = candidate.category
            existing.name = candidate.name
            existing.source_type = candidate.source_type
            existing.reason = candidate.reason
            existing.s_specific = candidate.s_specific
            existing.s_recent = candidate.s_recent
            existing.s_credible = candidate.s_credible
            existing.status = status if existing.status == "discovered" else existing.status
            existing.robots_ok = robots_ok
            existing.relevance = (
                candidate.s_specific + candidate.s_recent + candidate.s_credible
            ) / 3
        saved_sources.append(existing)
    session.commit()

    for item in saved_competitors:
        session.refresh(item)
    for item in saved_sources:
        session.refresh(item)

    return {
        "company_id": company_id,
        "competitors": saved_competitors,
        "sources": saved_sources,
        "warnings": warnings,
    }
