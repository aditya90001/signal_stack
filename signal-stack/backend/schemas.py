from datetime import date, datetime, time
from typing import Any, Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    HttpUrl,
    field_validator,
    model_validator,
)


InterviewTopic = Literal[
    "business_lines_revenue",
    "top_customer_segments",
    "customer_problems",
    "why_customers_choose_you",
    "competitors_substitutes",
    "market_changes",
    "material_risks",
    "growth_priorities",
    "internal_data",
    "decisions_to_support",
]

InterviewFactField = Literal[
    "business_summary",
    "products_services",
    "customer_segments",
    "positioning",
    "industry",
    "business_model",
    "customer_problems",
    "competitors_substitutes",
    "market_changes",
    "material_risks",
    "growth_priorities",
    "internal_data",
    "decisions_to_support",
]


class CompanyCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    url: HttpUrl

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Company name cannot be blank.")
        return cleaned


class CompanyRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    url: str
    industry: str | None
    created_at: datetime


class ProfileFieldRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    company_id: UUID
    field: str
    value: str
    status: Literal["verified", "assumption", "founder_stated", "skipped"]
    evidence_url: str | None
    evidence_quote: str | None
    updated_at: datetime


class ProfileFieldUpdate(BaseModel):
    value: str = Field(min_length=1)

    @field_validator("value")
    @classmethod
    def clean_value(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Profile value cannot be blank.")
        return cleaned


class ResearchResponse(BaseModel):
    company_id: UUID
    pages_crawled: int
    search_results: int
    verified_fields: int
    warnings: list[str]
    profile: list[ProfileFieldRead]


class InterviewQuestionCandidate(BaseModel):
    question: str = Field(min_length=8, max_length=1_000)
    topic: InterviewTopic
    why_asking: str = Field(min_length=8, max_length=1_000)
    is_followup: bool = False


class InterviewHistoryItem(BaseModel):
    id: UUID
    idx: int
    topic: InterviewTopic
    question: str
    why_asking: str | None
    answer: str | None
    skipped: bool
    is_followup: bool


class InterviewNextResponse(BaseModel):
    question_id: UUID | None
    question: str | None
    topic: InterviewTopic | None
    why_asking: str | None
    is_followup: bool
    core_completed: int
    core_total: int
    complete: bool
    history: list[InterviewHistoryItem]


class InterviewHistoryResponse(BaseModel):
    company_id: UUID
    core_completed: int
    core_total: int
    items: list[InterviewHistoryItem]


class InterviewAnswerRequest(BaseModel):
    question_id: UUID
    answer: str | None = None
    skip: bool = False

    @field_validator("answer")
    @classmethod
    def clean_answer(cls, value: str | None) -> str | None:
        return value.strip() if value is not None else None

    @model_validator(mode="after")
    def validate_answer_or_skip(self) -> "InterviewAnswerRequest":
        if self.skip and self.answer:
            raise ValueError("A skipped question cannot also have an answer.")
        if not self.skip and not self.answer:
            raise ValueError("Provide an answer or skip the question.")
        return self


class InterviewExtractedFact(BaseModel):
    field: InterviewFactField
    value: str = Field(min_length=1, max_length=2_000)


class InterviewExtractedFacts(BaseModel):
    facts: list[InterviewExtractedFact] = Field(max_length=12)


class InterviewAnswerResponse(BaseModel):
    question_id: UUID
    answer: str | None
    skipped: bool
    extracted_facts: list[InterviewExtractedFact]


class CompetitorRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    company_id: UUID
    name: str
    url: str
    kind: Literal["direct", "substitute"]
    why_relevant: str


class SourceRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    company_id: UUID
    category: Literal["customers", "competitors", "market", "internal"]
    name: str
    url: str
    source_type: Literal["rss", "web", "reddit", "hn", "news_query", "upload"]
    reason: str
    s_specific: float | None
    s_recent: float | None
    s_credible: float | None
    status: Literal[
        "discovered",
        "approved",
        "rejected",
        "inactive",
        "dead",
        "blocked",
    ]
    robots_ok: bool | None
    last_checked: datetime | None
    last_success: datetime | None
    fail_count: int
    relevance: float | None
    created_at: datetime


class SourceCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    url: str = Field(min_length=1, max_length=2_000)
    category: Literal["customers", "competitors", "market", "internal"]
    source_type: Literal["rss", "web", "reddit", "hn", "news_query", "upload"]
    reason: str = Field(min_length=1, max_length=2_000)


class SourceStatusUpdate(BaseModel):
    status: Literal["approved", "rejected", "inactive"]


class DiscoveryResponse(BaseModel):
    company_id: UUID
    competitors: list[CompetitorRead]
    sources: list[SourceRead]
    warnings: list[str]


class CrawlRunRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    company_id: UUID
    run_type: str
    started_at: datetime
    finished_at: datetime | None
    status: str
    sources_checked: int
    new_docs: int
    errors: list[dict[str, Any]]


class CrawlStartResponse(BaseModel):
    run_id: UUID
    status: str


class SourceCheckRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    source_id: UUID
    checked_at: datetime
    status: str
    http_status: int | None
    items_found: int
    new_items: int
    error: str | None


class AnalysisRunResponse(BaseModel):
    company_id: UUID
    triaged_relevant: int
    triaged_uncertain: int
    analyzed: int
    rejected: int
    remaining: int
    customer_signals: int
    warnings: list[str]
    completed_at: datetime


class DevelopmentFeedRead(BaseModel):
    id: UUID
    document_id: UUID
    title: str | None
    category: Literal["customers", "competitors", "market", "internal"]
    competitor_id: UUID | None
    competitor_name: str | None
    what_happened: str
    event_date: datetime | None
    published_at: datetime | None
    source_url: str
    evidence_snippet: str
    verified_status: Literal["verified", "single_source"]
    verification_reason: str | None
    why_it_matters: str
    business_area: str | None
    impact_type: str
    urgency: float
    suggested_action: str
    source_reliability: float
    evidence_strength: float
    strategic_relevance: float
    relevance_score: float
    impact_score: float
    urgency_score: float
    credibility_score: float
    recency_score: float
    novelty_score: float
    final_score: float
    score_explanation: str
    triage_status: Literal["relevant", "uncertain"]
    triage_score: float | None
    triage_reason: str | None


class TriageReviewRead(BaseModel):
    id: UUID
    title: str | None
    url: str
    source_category: str
    triage_status: Literal["relevant", "uncertain"]
    triage_score: float | None
    triage_reason: str | None
    discovered_at: datetime


class CustomerSignalRead(BaseModel):
    id: UUID
    theme: str
    frequency: int
    quotes: list[str]
    source_urls: list[str]


class InternalUploadRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    filename: str
    type: str
    uploaded_at: datetime
    is_synthetic: bool


class InternalFindingRead(BaseModel):
    id: UUID
    upload_id: UUID
    filename: str
    kind: Literal["objection", "lost_deal", "request", "pattern", "risk"]
    text: str
    frequency: int
    quotes: list[str]
    is_synthetic: bool


class InternalUploadResponse(BaseModel):
    upload: InternalUploadRead
    findings: list[InternalFindingRead]


class BriefActionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    brief_id: UUID
    action: str
    owner: str | None
    priority: Literal["low", "medium", "high"]
    status: Literal["open", "in_progress", "done"]


class BriefActionUpdate(BaseModel):
    owner: str | None = Field(default=None, max_length=255)
    priority: Literal["low", "medium", "high"] | None = None
    status: Literal["open", "in_progress", "done"] | None = None


class BriefRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    company_id: UUID
    period_start: date
    period_end: date
    markdown: str
    html: str
    created_at: datetime


class BriefGenerateResponse(BaseModel):
    brief: BriefRead
    actions: list[BriefActionRead]


class SettingsRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    company_id: UUID
    brief_day: Literal["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
    brief_time: time
    timezone: str
    monitor_freq_hours: int
    refresh_freq_days: int
    audit_enabled: bool


class SettingsUpdate(BaseModel):
    brief_day: Literal["mon", "tue", "wed", "thu", "fri", "sat", "sun"] | None = None
    brief_time: time | None = None
    timezone: str | None = Field(default=None, min_length=1, max_length=64)
    monitor_freq_hours: int | None = Field(default=None, ge=1, le=168)
    refresh_freq_days: int | None = Field(default=None, ge=1, le=90)
    audit_enabled: bool | None = None


class AuditReportRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    company_id: UUID
    created_at: datetime
    markdown: str
    findings: dict[str, Any]


class FailureRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    job: str
    company_id: UUID | None
    error: str
    created_at: datetime


class JobResponse(BaseModel):
    status: str
    crawl_run_id: str | None = None
    brief_id: str | None = None
    audit_report_id: str | None = None
    analysis: dict[str, Any] | None = None
    error: str | None = None


class ReassessResponse(BaseModel):
    before: dict[str, Any]
    after: dict[str, Any]
    what_changed_and_why: str
    added_sources: list[str]
    removed_sources: list[str]
    added_competitors: list[str]
    inactive_sources: list[str] = []
    warnings: list[str]
    assessed_at: str
