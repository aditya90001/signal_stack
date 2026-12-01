from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.models import (
    AuditReport,
    Company,
    Document,
    Source,
    SourceCheck,
)


def run_audit(session: Session, company_id: UUID) -> AuditReport:
    company = session.get(Company, company_id)
    if company is None:
        raise LookupError("Company not found.")

    sources = list(
        session.scalars(
            select(Source).where(Source.company_id == company_id)
        )
    )
    source_ids = [source.id for source in sources]
    dead: list[dict[str, object]] = []
    duplicates: list[dict[str, object]] = []
    declining: list[dict[str, object]] = []
    for source in sources:
        checks = list(
            session.scalars(
                select(SourceCheck)
                .where(SourceCheck.source_id == source.id)
                .order_by(SourceCheck.checked_at.desc())
                .limit(5)
            )
        )
        recent_failures = sum(
            1 for check in checks
            if check.status in {"failed", "blocked", "unavailable", "dead"}
        )
        if recent_failures >= 2:
            dead.append(
                {
                    "source_id": str(source.id),
                    "name": source.name,
                    "url": source.url,
                    "consecutive_or_recent_failures": recent_failures,
                }
            )
        if source.fail_count >= 2:
            dead.append(
                {
                    "source_id": str(source.id),
                    "name": source.name,
                    "url": source.url,
                    "fail_count": source.fail_count,
                }
            )
        if source.relevance is not None and source.relevance < 0.25:
            declining.append(
                {
                    "source_id": str(source.id),
                    "name": source.name,
                    "relevance": source.relevance,
                }
            )

    duplicate_rows = session.execute(
        select(Document.canonical_url, func.count(Document.id))
        .where(
            Document.company_id == company_id,
            Document.source_id.in_(source_ids) if source_ids else Document.id.is_(None),
        )
        .group_by(Document.canonical_url)
        .having(func.count(Document.id) > 1)
    ).all()
    duplicates.extend(
        {"canonical_url": url, "document_versions": count}
        for url, count in duplicate_rows
    )

    add_candidates = [
        source.name
        for source in sources
        if source.status == "discovered"
    ]
    remove_candidates = [
        source.name
        for source in sources
        if source.status in {"dead", "blocked", "inactive"}
        or source.fail_count >= 2
    ]
    findings = {
        "dead_urls": dead,
        "duplicate_documents": duplicates,
        "declining_relevance": declining,
        "inactive_or_failed_sources": remove_candidates,
        "new_discovery_candidates": add_candidates,
        "recommendations": {
            "approve": [
                "Re-run discovery and compare its candidates with the current source list."
                if add_candidates else
                "No newly discovered approval candidates are currently pending."
            ],
            "remove_or_inactivate": (
                [
                    f"Review and inactivate unavailable sources: {', '.join(remove_candidates)}"
                ]
                if remove_candidates else
                ["No source currently meets the automatic removal threshold."]
            ),
        },
    }
    markdown = (
        f"# Source Audit — {company.name}\n\n"
        f"Generated: {datetime.now(timezone.utc).isoformat()}\n\n"
        f"- Dead/unavailable candidates: {len(dead)}\n"
        f"- Duplicate canonical URLs: {len(duplicates)}\n"
        f"- Declining-relevance sources: {len(declining)}\n"
        f"- Discovery candidates pending review: {len(add_candidates)}\n\n"
        f"## Recommendations\n\n"
        f"- Re-run discovery for dynamic candidates.\n"
        f"- Review dead, blocked, or repeatedly failed sources before re-approval.\n"
        f"- Retain duplicate visibility rather than deleting source evidence.\n"
    )
    report = AuditReport(
        company_id=company_id,
        markdown=markdown,
        findings=findings,
    )
    session.add(report)
    session.commit()
    session.refresh(report)
    return report
