import math
from dataclasses import dataclass
from datetime import datetime, timezone


@dataclass(frozen=True)
class SignalScore:
    relevance: float
    impact: float
    urgency: float
    credibility: float
    recency: float
    novelty: float
    final: float
    explanation: str


def _bounded(value: float) -> float:
    return min(1.0, max(0.0, value))


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def score_signal(
    *,
    relevance: float,
    impact: float,
    urgency: float,
    credibility: float,
    reference_date: datetime | None,
    novel: bool,
    now: datetime | None = None,
) -> SignalScore:
    current_time = _as_utc(now or datetime.now(timezone.utc))
    date_basis = _as_utc(reference_date) if reference_date else current_time
    age_days = max(0.0, (current_time - date_basis).total_seconds() / 86_400)
    recency = math.exp(-age_days / 14)

    components = {
        "relevance": _bounded(relevance),
        "impact": _bounded(impact),
        "urgency": _bounded(urgency),
        "credibility": _bounded(credibility),
        "recency": _bounded(recency),
        "novelty": 1.0 if novel else 0.0,
    }
    final = (
        0.25 * components["relevance"]
        + 0.25 * components["impact"]
        + 0.15 * components["urgency"]
        + 0.15 * components["credibility"]
        + 0.10 * components["recency"]
        + 0.10 * components["novelty"]
    )
    explanation = (
        "Score = 25% relevance + 25% impact + 15% urgency + 15% credibility "
        "+ 10% recency + 10% novelty. "
        f"Components: relevance {components['relevance']:.2f}, "
        f"impact {components['impact']:.2f}, urgency {components['urgency']:.2f}, "
        f"credibility {components['credibility']:.2f}, "
        f"recency {components['recency']:.2f} ({age_days:.1f} days), "
        f"novelty {components['novelty']:.0f} "
        f"({'URL and content hash not previously reported' if novel else 'URL or content hash previously reported'})."
    )
    return SignalScore(
        relevance=components["relevance"],
        impact=components["impact"],
        urgency=components["urgency"],
        credibility=components["credibility"],
        recency=components["recency"],
        novelty=components["novelty"],
        final=final,
        explanation=explanation,
    )
