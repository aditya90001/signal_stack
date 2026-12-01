from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.models import (
    AuditReport,
    Competitor,
    ProfileField,
    Source,
)
from backend.services.discovery import discover_company_sources


async def reassess_company(
    session: Session,
    company_id: UUID,
) -> dict[str, object]:
    before_profile = list(
        session.scalars(
            select(ProfileField)
            .where(ProfileField.company_id == company_id)
            .order_by(ProfileField.field)
        )
    )
    before_sources = list(
        session.scalars(
            select(Source)
            .where(Source.company_id == company_id)
            .order_by(Source.url)
        )
    )
    before_competitors = list(
        session.scalars(
            select(Competitor)
            .where(Competitor.company_id == company_id)
            .order_by(Competitor.url)
        )
    )
    before_source_urls = {source.url for source in before_sources}
    before_competitor_urls = {competitor.url for competitor in before_competitors}

    profile_terms = {
        term
        for item in before_profile
        for term in item.value.casefold().replace("/", " ").split()
        if len(term) >= 5
    }

    discovery = await discover_company_sources(session, company_id)
    discovery_warnings = discovery.get("warnings", [])
    after_sources = list(
        session.scalars(
            select(Source)
            .where(Source.company_id == company_id)
            .order_by(Source.url)
        )
    )
    after_competitors = list(
        session.scalars(
            select(Competitor)
            .where(Competitor.company_id == company_id)
            .order_by(Competitor.url)
        )
    )
    added_sources = [
        source.url
        for source in after_sources
        if source.url not in before_source_urls
    ]
    removed_source_urls = [
        source.url
        for source in before_sources
        if source.url not in {item.url for item in after_sources}
    ]
    added_competitors = [
        competitor.url
        for competitor in after_competitors
        if competitor.url not in before_competitor_urls
    ]
    inactive_urls: list[str] = []
    current_urls = {source.url for source in after_sources}
    for source in before_sources:
        if source.url in current_urls or source.category == "internal":
            continue
        relevance_text = f"{source.name} {source.reason}".casefold()
        has_profile_overlap = bool(profile_terms & set(relevance_text.split()))
        missing_profile_context = not before_profile
        if source.status in {"approved", "discovered"} and (
            (source.relevance is not None and source.relevance < 0.25)
            or (not missing_profile_context and not has_profile_overlap)
        ):
            source.status = "inactive"
            inactive_urls.append(source.url)
    if inactive_urls:
        session.commit()

    findings = {
        "before": {
            "profile": [
                {"field": item.field, "value": item.value, "status": item.status}
                for item in before_profile
            ],
            "source_urls": sorted(before_source_urls),
            "competitor_urls": sorted(before_competitor_urls),
        },
        "after": {
            "source_urls": sorted({item.url for item in after_sources}),
            "competitor_urls": sorted({item.url for item in after_competitors}),
        },
        "what_changed_and_why": (
            f"Reassessment added {len(added_sources)} source candidates and "
            f"{len(added_competitors)} competitor candidates after using the "
            "latest profile and interview context. "
            f"{len(removed_source_urls)} source URLs are absent from the refreshed set."
        ),
        "added_sources": added_sources,
        "removed_sources": removed_source_urls,
        "added_competitors": added_competitors,
        "inactive_sources": sorted(inactive_urls),
        "warnings": discovery_warnings,
        "assessed_at": datetime.now(timezone.utc).isoformat(),
    }
    report = AuditReport(
        company_id=company_id,
        markdown=(
            "# Context Reassessment\n\n"
            f"{findings['what_changed_and_why']}\n\n"
            f"- Added sources: {len(added_sources)}\n"
            f"- Removed/absent source URLs: {len(removed_source_urls)}\n"
            f"- Added competitors: {len(added_competitors)}\n"
        ),
        findings=findings,
    )
    session.add(report)
    session.commit()
    session.refresh(report)
    return findings
