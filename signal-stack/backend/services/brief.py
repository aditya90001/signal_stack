import html
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.models import (
    Brief,
    BriefAction,
    Company,
    CustomerSignal,
    Development,
    Document,
    InternalFinding,
    Source,
)


def _markdown_heading(title: str) -> str:
    return f"## {title}\n\n"


def _category_markdown(title: str, developments: list[Development], checked: int) -> str:
    text = _markdown_heading(title)
    if not developments:
        return text + f"No significant developments this period (checked {checked} sources).\n\n"
    for item in developments:
        text += (
            f"- **{item.what_happened}**\n"
            f"  - Fact: {item.what_happened} "
            f"[Evidence]({item.source_url}) — “{item.evidence_snippet}” "
            f"({item.verified_status.replace('_', ' ')}).\n"
            f"  - Interpretation: {item.why_it_matters}\n"
            f"  - Action: {item.suggested_action}\n"
        )
    return text + "\n"


def _html_from_markdown(markdown: str) -> str:
    escaped = html.escape(markdown)
    paragraphs = []
    list_open = False
    for raw in escaped.splitlines():
        line = raw.strip()
        if not line:
            if list_open:
                paragraphs.append("</ul>")
                list_open = False
            continue
        if line.startswith("## "):
            if list_open:
                paragraphs.append("</ul>")
                list_open = False
            paragraphs.append(
                f'<h2 style="color:#155e75;border-bottom:1px solid #cbd5e1">'
                f"{line[3:]}</h2>"
            )
        elif line.startswith("- "):
            if not list_open:
                paragraphs.append("<ul>")
                list_open = True
            paragraphs.append(f"<li>{line[2:]}</li>")
        elif line.startswith("  - "):
            paragraphs.append(f"<div style=\"margin-left:18px\">{line[4:]}</div>")
        else:
            paragraphs.append(f"<p>{line}</p>")
    if list_open:
        paragraphs.append("</ul>")
    return (
        '<div style="font-family:Arial,sans-serif;max-width:760px;color:#1e293b">'
        + "".join(paragraphs)
        + "</div>"
    )


def generate_brief(
    session: Session,
    company_id: UUID,
    *,
    period_days: int = 7,
) -> Brief:
    company = session.get(Company, company_id)
    if company is None:
        raise LookupError("Company not found.")

    period_end = date.today()
    period_start = period_end - timedelta(days=period_days)
    developments = list(
        session.scalars(
            select(Development)
            .where(Development.company_id == company_id)
            .order_by(Development.final_score.desc(), Development.created_at.desc())
        )
    )
    signals = list(
        session.scalars(
            select(CustomerSignal)
            .where(CustomerSignal.company_id == company_id)
            .order_by(CustomerSignal.frequency.desc())
        )
    )
    internal = list(
        session.scalars(
            select(InternalFinding)
            .where(InternalFinding.company_id == company_id)
            .order_by(InternalFinding.frequency.desc())
        )
    )
    source_count = session.scalar(
        select(func.count(Source.id)).where(
            Source.company_id == company_id
        )
    ) or 0

    top = developments[:5]
    markdown = f"# {company.name} — Executive Intelligence Brief\n\n"
    markdown += f"**Period:** {period_start.isoformat()} to {period_end.isoformat()}  \n"
    markdown += f"**Sources checked:** {source_count}\n\n"

    markdown += _markdown_heading("Executive Summary")
    if top:
        for item in top:
            markdown += (
                f"- **Fact:** {item.what_happened} "
                f"[source]({item.source_url}) — “{item.evidence_snippet}” "
                f"({item.verified_status.replace('_', ' ')}).\n"
                f"- **Why it matters:** {item.why_it_matters}\n"
                f"- **Suggested next step:** {item.suggested_action}\n"
            )
    else:
        markdown += "No significant ranked developments are available this period. This is a data limitation, not evidence that no events occurred.\n"

    customer_developments = [item for item in developments if item.category == "customers"]
    competitor_developments = [item for item in developments if item.category == "competitors"]
    market_developments = [item for item in developments if item.category == "market"]
    internal_developments = [item for item in developments if item.category == "internal"]

    markdown += _category_markdown("Customer Intelligence", customer_developments, source_count)
    if signals:
        markdown += "### Repeated customer themes\n\n"
        for signal in signals[:10]:
            markdown += f"- **{signal.theme}** — {signal.frequency} mention(s)\n"
            for quote in signal.quotes[:3]:
                markdown += f"  - Verbatim customer language: “{quote}”\n"
    markdown += _category_markdown("Competitor Intelligence", competitor_developments, source_count)
    markdown += _category_markdown("Market Intelligence", market_developments, source_count)
    markdown += _category_markdown("Internal Intelligence", internal_developments, source_count)
    if internal:
        markdown += "### Internal findings\n\n"
        for finding in internal[:20]:
            labels = "SYNTHETIC — " if finding.quote and "[synthetic]" in finding.quote.casefold() else ""
            markdown += f"- {labels}{finding.kind}: {finding.text} (frequency {finding.frequency})\n"

    markdown += _markdown_heading("Opportunities")
    opportunity_developments = [
        item for item in developments if item.impact_type in {"revenue", "customer", "product", "competitive"}
    ]
    if len(opportunity_developments) >= 3:
        for item in opportunity_developments[:3]:
            markdown += (
                f"- **Opportunity:** {item.what_happened}\n"
                f"  - Evidence: [source]({item.source_url}) — “{item.evidence_snippet}”\n"
                f"  - Impact: {item.why_it_matters}\n"
                f"  - Next step: {item.suggested_action}\n"
                f"  - Priority: {'high' if item.final_score >= 0.7 else 'medium' if item.final_score >= 0.45 else 'low'}\n"
            )
    else:
        markdown += (
            f"Fewer than three opportunities are supported by the current evidence "
            f"({len(opportunity_developments)} found). This limitation is disclosed rather than fabricated.\n"
        )

    markdown += _markdown_heading("Risks")
    risk_items = [item for item in developments if item.impact_type in {"regulatory", "operational", "reputational", "cost"}]
    if risk_items:
        for item in risk_items[:10]:
            markdown += f"- **Fact:** {item.what_happened} [source]({item.source_url})\n"
            markdown += f"  - Interpretation: {item.why_it_matters}\n"
    else:
        markdown += "No significant evidence-backed risks are currently ranked.\n"

    markdown += _markdown_heading("Recommended Actions")
    if top:
        for index, item in enumerate(top, 1):
            markdown += (
                f"{index}. **{item.suggested_action}** — "
                f"{item.why_it_matters} Priority: "
                f"{'high' if item.final_score >= 0.7 else 'medium' if item.final_score >= 0.45 else 'low'}.\n"
            )
    else:
        markdown += "No evidence-backed recommended action is available until ranked developments exist.\n"

    markdown += _markdown_heading("What to Watch")
    for item in developments[5:10]:
        markdown += f"- {item.what_happened} [source]({item.source_url})\n"
    if len(developments) <= 5:
        markdown += "- No additional ranked developments currently available for monitoring.\n"

    markdown += _markdown_heading("Source Appendix")
    seen_sources: dict[str, Development] = {}
    for item in developments:
        seen_sources.setdefault(item.source_url, item)
    if seen_sources:
        for url, item in seen_sources.items():
            document = session.get(Document, item.document_id)
            publication = (
                document.published_at.isoformat()
                if document and document.published_at
                else "Not provided"
            )
            discovery = (
                document.discovered_at.isoformat()
                if document
                else "Not available"
            )
            markdown += (
                f"- [{url}]({url}) — published: {publication}; discovered: {discovery}; "
                f"verification: {item.verified_status}; snippet: “{item.evidence_snippet}”\n"
            )
    else:
        markdown += "- No ranked source appendix entries are available.\n"

    markdown += _markdown_heading("Data Limitations")
    markdown += (
        "- The brief may contain incomplete coverage because live crawling, provider availability, source restrictions, "
        "and first-run history affect available evidence.\n"
        "- Internal findings come only from uploaded files and are not external news.\n"
    )
    if len(developments) < 3:
        markdown += "- Ranked history is thin; low counts and missing categories are not evidence of absence.\n"

    brief = Brief(
        company_id=company_id,
        period_start=period_start,
        period_end=period_end,
        markdown=markdown,
        html=_html_from_markdown(markdown),
    )
    session.add(brief)
    session.flush()
    for index, item in enumerate(top[:5], 1):
        session.add(
            BriefAction(
                brief_id=brief.id,
                action=item.suggested_action,
                owner=None,
                priority=(
                    "high" if item.final_score >= 0.7
                    else "medium" if item.final_score >= 0.45
                    else "low"
                ),
                status="open",
            )
        )
    session.commit()
    session.refresh(brief)
    return brief
