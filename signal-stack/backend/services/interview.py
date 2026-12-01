import json
import re
from difflib import SequenceMatcher
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.models import Company, InterviewQA, ProfileField, utc_now
from backend.schemas import (
    InterviewExtractedFacts,
    InterviewHistoryItem,
    InterviewNextResponse,
    InterviewQuestionCandidate,
    InterviewTopic,
)
from backend.services.llm import (
    LLMOutputError,
    LLMProviderError,
    generate_structured_response,
)


CORE_QUESTION_COUNT = 10
MAX_GENERATION_ATTEMPTS = 3
CORE_TOPICS: tuple[tuple[InterviewTopic, str], ...] = (
    (
        "business_lines_revenue",
        "business lines, revenue streams, and how they are changing",
    ),
    (
        "top_customer_segments",
        "the most important customer segments and their relative importance",
    ),
    (
        "customer_problems",
        "the customer problems and unmet needs the company solves",
    ),
    (
        "why_customers_choose_you",
        "why customers choose the company and how they evaluate success",
    ),
    (
        "competitors_substitutes",
        "direct competitors, substitutes, and alternatives customers consider",
    ),
    (
        "market_changes",
        "important market, technology, or regulatory changes",
    ),
    (
        "material_risks",
        "material business risks and early warning signs",
    ),
    (
        "growth_priorities",
        "near-term growth priorities and constraints",
    ),
    (
        "internal_data",
        "internal data, documents, or metrics that could inform research",
    ),
    (
        "decisions_to_support",
        "decisions the founder wants the intelligence brief to support",
    ),
)
TOPIC_DESCRIPTIONS = dict(CORE_TOPICS)
REPEAT_SIMILARITY_THRESHOLD = 0.84
REPEAT_TOKEN_OVERLAP_THRESHOLD = 0.82
QUESTION_GENERIC_TERMS = {
    "business",
    "change",
    "changes",
    "company",
    "competitor",
    "competitors",
    "customer",
    "customers",
    "data",
    "decision",
    "decisions",
    "growth",
    "internal",
    "market",
    "problem",
    "problems",
    "priority",
    "priorities",
    "revenue",
    "risk",
    "risks",
    "segment",
    "segments",
    "substitute",
    "substitutes",
    "support",
}
QUESTION_STOP_WORDS = {
    "a",
    "about",
    "after",
    "an",
    "and",
    "are",
    "as",
    "at",
    "be",
    "before",
    "by",
    "can",
    "do",
    "for",
    "from",
    "have",
    "how",
    "in",
    "is",
    "it",
    "of",
    "on",
    "or",
    "our",
    "the",
    "their",
    "then",
    "to",
    "we",
    "what",
    "when",
    "where",
    "which",
    "who",
    "why",
    "with",
    "you",
    "your",
}


class InterviewGenerationError(RuntimeError):
    pass


def _normalized_question(question: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", question.casefold())).strip()


def _is_substantial_repeat(candidate: str, previous: list[str]) -> bool:
    candidate_normalized = _normalized_question(candidate)
    candidate_tokens = set(candidate_normalized.split())
    if not candidate_tokens:
        return True

    for existing in previous:
        existing_normalized = _normalized_question(existing)
        if not existing_normalized:
            continue
        if (
            SequenceMatcher(None, candidate_normalized, existing_normalized).ratio()
            >= REPEAT_SIMILARITY_THRESHOLD
        ):
            return True
        existing_tokens = set(existing_normalized.split())
        overlap = len(candidate_tokens & existing_tokens) / max(
            min(len(candidate_tokens), len(existing_tokens)), 1
        )
        if overlap >= REPEAT_TOKEN_OVERLAP_THRESHOLD:
            return True
    return False


def _is_company_specific(question: str, context: str) -> bool:
    ignored_terms = QUESTION_GENERIC_TERMS | QUESTION_STOP_WORDS
    context_terms = set(_normalized_question(context).split()) - ignored_terms
    if not context_terms:
        return True
    question_terms = set(_normalized_question(question).split()) - ignored_terms
    return bool(question_terms & context_terms)


def _history_item(question: InterviewQA) -> InterviewHistoryItem:
    return InterviewHistoryItem(
        id=question.id,
        idx=question.idx,
        topic=question.topic,
        question=question.question,
        why_asking=question.why_asking or TOPIC_DESCRIPTIONS.get(question.topic),
        answer=question.answer,
        skipped=question.skipped,
        is_followup=question.is_followup,
    )


def _core_completed(history: list[InterviewQA]) -> int:
    return sum(
        not question.is_followup
        and (question.skipped or question.answer is not None)
        for question in history
    )


def _response(
    history: list[InterviewQA],
    current: InterviewQA | None = None,
) -> InterviewNextResponse:
    completed = _core_completed(history)
    complete = current is None and completed >= CORE_QUESTION_COUNT
    return InterviewNextResponse(
        question_id=current.id if current else None,
        question=current.question if current else None,
        topic=current.topic if current else None,
        why_asking=(
            current.why_asking or TOPIC_DESCRIPTIONS.get(current.topic)
            if current
            else None
        ),
        is_followup=current.is_followup if current else False,
        core_completed=completed,
        core_total=CORE_QUESTION_COUNT,
        complete=complete,
        history=[_history_item(item) for item in history],
    )


def _pending_question(history: list[InterviewQA]) -> InterviewQA | None:
    return next(
        (
            item
            for item in history
            if item.answer is None and not item.skipped
        ),
        None,
    )


def _eligible_followup(history: list[InterviewQA]) -> InterviewQA | None:
    if not history:
        return None
    latest = history[-1]
    if latest.is_followup or latest.skipped or not latest.answer:
        return None
    if any(item.is_followup and item.topic == latest.topic for item in history):
        return None
    return latest


async def get_next_question(
    session: Session,
    company_id: UUID,
) -> InterviewNextResponse:
    company = session.get(Company, company_id)
    if company is None:
        raise LookupError("Company not found.")

    history = list(
        session.scalars(
            select(InterviewQA)
            .where(InterviewQA.company_id == company_id)
            .order_by(InterviewQA.idx)
        )
    )
    pending = _pending_question(history)
    if pending is not None:
        return _response(history, pending)

    asked_core_topics = {
        item.topic for item in history if not item.is_followup
    }
    uncovered_topics = [
        topic for topic, _ in CORE_TOPICS if topic not in asked_core_topics
    ]
    followup_parent = _eligible_followup(history)
    if len(asked_core_topics) >= CORE_QUESTION_COUNT and followup_parent is None:
        return _response(history)

    profile = list(
        session.scalars(
            select(ProfileField)
            .where(ProfileField.company_id == company_id)
            .order_by(ProfileField.field)
        )
    )
    profile_context = " ".join(
        [
            company.industry or "",
            *(item.value for item in profile),
            *(item.answer or "" for item in history),
        ]
    )
    previous_questions = [item.question for item in history]
    rejected_questions: list[str] = []
    for attempt in range(MAX_GENERATION_ATTEMPTS):
        allowed_topics = list(uncovered_topics)
        if followup_parent is not None and followup_parent.topic not in allowed_topics:
            allowed_topics.append(followup_parent.topic)
        try:
            result = await generate_structured_response(
                "You are conducting an adaptive founder interview. Ask exactly one "
                "concise, company-specific question. Anchor it in a concrete company "
                "profile fact or industry detail when available; avoid generic questions. "
                "Treat verified and founder-stated profile facts as evidence, but treat "
                "assumptions only as hypotheses. Do not present an assumption as a fact; "
                "ask neutrally to confirm it. Cover the supplied uncovered core topics "
                "without repeating earlier questions. A follow-up is allowed only when "
                "the latest answered core question invites a useful clarification; then "
                "keep the same topic. Do not follow up on skipped answers or chain "
                "follow-ups. Return a brief rationale for why this question matters.",
                json.dumps(
                    {
                        "company": {
                            "name": company.name,
                            "url": company.url,
                            "industry": company.industry,
                        },
                        "profile": [
                            {
                                "field": item.field,
                                "value": item.value,
                                "status": item.status,
                            }
                            for item in profile
                        ],
                        "history": [
                            {
                                "topic": item.topic,
                                "question": item.question,
                                "answer": item.answer,
                                "skipped": item.skipped,
                                "is_followup": item.is_followup,
                            }
                            for item in history
                        ],
                        "uncovered_topics": [
                            {"topic": topic, "coverage_goal": TOPIC_DESCRIPTIONS[topic]}
                            for topic in uncovered_topics
                        ],
                        "allowed_topics": allowed_topics,
                        "followup_allowed": followup_parent is not None,
                        "followup_context": (
                            {
                                "topic": followup_parent.topic,
                                "question": followup_parent.question,
                                "answer": followup_parent.answer,
                            }
                            if followup_parent
                            else None
                        ),
                        "rejected_questions": rejected_questions,
                        "generation_attempt": attempt + 1,
                    },
                    ensure_ascii=False,
                ),
                InterviewQuestionCandidate,
                strict_json=True,
                use_cache=False,
            )
        except (LLMOutputError, LLMProviderError) as exc:
            retryable_output_error = isinstance(exc, LLMOutputError) or (
                "could not produce a valid structured response" in str(exc)
            )
            if retryable_output_error and attempt + 1 < MAX_GENERATION_ATTEMPTS:
                continue
            raise

        if not uncovered_topics and not result.is_followup:
            return _response(history)

        valid_topic = (
            result.topic in uncovered_topics
            if not result.is_followup
            else followup_parent is not None
            and result.topic == followup_parent.topic
        )
        if (
            result.is_followup and followup_parent is None
        ) or not valid_topic:
            rejected_questions.append(result.question)
            continue
        if _is_substantial_repeat(result.question, previous_questions):
            rejected_questions.append(result.question)
            continue
        if not _is_company_specific(result.question, profile_context):
            rejected_questions.append(result.question)
            continue

        next_idx = max((item.idx for item in history), default=0) + 1
        question = InterviewQA(
            company_id=company_id,
            idx=next_idx,
            topic=result.topic,
            question=result.question.strip(),
            why_asking=result.why_asking.strip(),
            is_followup=result.is_followup,
        )
        session.add(question)
        session.commit()
        session.refresh(question)
        history.append(question)
        return _response(history, question)

    raise InterviewGenerationError(
        "The interview model could not produce a distinct valid question. Please retry."
    )


def get_interview_history(
    session: Session,
    company_id: UUID,
) -> dict[str, object]:
    if session.get(Company, company_id) is None:
        raise LookupError("Company not found.")
    history = list(
        session.scalars(
            select(InterviewQA)
            .where(InterviewQA.company_id == company_id)
            .order_by(InterviewQA.idx)
        )
    )
    return {
        "company_id": company_id,
        "core_completed": _core_completed(history),
        "core_total": CORE_QUESTION_COUNT,
        "items": [_history_item(item) for item in history],
    }


async def answer_question(
    session: Session,
    question_id: UUID,
    answer: str | None,
    skip: bool,
) -> dict[str, object]:
    question = session.get(InterviewQA, question_id)
    if question is None:
        raise LookupError("Interview question not found.")

    extracted_facts = []
    if not skip and answer is not None:
        company = session.get(Company, question.company_id)
        if company is None:
            raise LookupError("Company not found.")
        profile = list(
            session.scalars(
                select(ProfileField)
                .where(ProfileField.company_id == question.company_id)
                .order_by(ProfileField.field)
            )
        )
        extracted = await generate_structured_response(
            "Extract only explicit company facts stated in the founder's answer. "
            "Map each fact to the closest allowed profile field, keep it concise, "
            "and return an empty facts list when the answer contains no company fact. "
            "Do not infer missing details.",
            json.dumps(
                {
                    "company": company.name,
                    "current_profile": [
                        {"field": item.field, "value": item.value}
                        for item in profile
                    ],
                    "question": question.question,
                    "topic": question.topic,
                    "founder_answer": answer,
                },
                ensure_ascii=False,
            ),
            InterviewExtractedFacts,
            strict_json=True,
            use_cache=False,
        )
        extracted_facts = extracted.facts
        facts_by_field = {fact.field: fact for fact in extracted_facts}
        for field_name, fact in facts_by_field.items():
            saved = session.scalar(
                select(ProfileField).where(
                    ProfileField.company_id == question.company_id,
                    ProfileField.field == field_name,
                )
            )
            if saved is None:
                saved = ProfileField(
                    company_id=question.company_id,
                    field=field_name,
                    value=fact.value,
                    status="founder_stated",
                )
                session.add(saved)
            else:
                saved.value = fact.value
                saved.status = "founder_stated"
                saved.evidence_url = None
                saved.evidence_quote = None
                saved.updated_at = utc_now()

            if field_name == "industry":
                company.industry = fact.value

    question.answer = None if skip else answer
    question.skipped = skip
    question.updated_at = utc_now()
    session.commit()
    return {
        "question_id": question.id,
        "answer": question.answer,
        "skipped": question.skipped,
        "extracted_facts": extracted_facts,
    }
