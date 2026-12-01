import re
from collections import defaultdict
from io import BytesIO
from pathlib import Path
from typing import Iterator
from zipfile import BadZipFile
from uuid import UUID

import pandas as pd
import pymupdf
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from backend.models import CustomerSignal, Document, InternalFinding, InternalUpload, Source


MAX_UPLOAD_BYTES = 10 * 1024 * 1024
MAX_EXTRACTED_CHARACTERS = 500_000
CHUNK_SIZE = 3_000
ALLOWED_EXTENSIONS = {".pdf", ".csv", ".xlsx", ".txt", ".md"}

FINDING_PATTERNS = {
    "lost_deal": (
        r"\blost (?:the )?deal\b",
        r"\bdid not (?:buy|renew|choose|continue)\b",
        r"\bchose (?:a |the )?(?:competitor|alternative|other)\b",
        r"\bwent with (?:a |the )?(?:competitor|alternative|other)\b",
        r"\bcancelled\b",
        r"\bchurn(?:ed)?\b",
    ),
    "objection": (
        r"\btoo expensive\b",
        r"\btoo costly\b",
        r"\bprice(?:d|ing)? concern\b",
        r"\bnot worth the cost\b",
        r"\bhesitat(?:e|ed|ion)\b",
        r"\bconcern(?:ed)? about\b",
        r"\bobject(?:ion|ed)\b",
    ),
    "request": (
        r"\b(?:need|needs|needed|wish|wishes|requested?|would like)\b",
        r"\bplease add\b",
        r"\bfeature request\b",
    ),
    "risk": (
        r"\brisk\b",
        r"\bbreach\b",
        r"\bcompliance\b",
        r"\boutage\b",
        r"\bvulnerab(?:ility|le)\b",
        r"\bdata loss\b",
        r"\bregulatory\b",
    ),
    "pattern": (
        r"\bfrequent(?:ly)?\b",
        r"\brepeated(?:ly)?\b",
        r"\brecurring\b",
        r"\bmost customers\b",
        r"\bcommon(?:ly)?\b",
        r"\bpattern\b",
    ),
}

CUSTOMER_PROBLEM_MARKERS = (
    "problem",
    "issue",
    "complaint",
    "cannot",
    "can't",
    "unable",
    "slow",
    "expensive",
    "confusing",
    "lack",
    "not working",
    "difficulty",
    "challenge",
    "need",
    "frustrat",
    "poor",
)

THEME_MARKERS = (
    ("Pricing and affordability", ("price", "pricing", "expensive", "cost", "afford")),
    ("Performance and speed", ("slow", "latency", "fast", "performance", "loading")),
    ("Reliability and bugs", ("bug", "outage", "crash", "broken", "not working", "failure")),
    ("Support and service", ("support", "response", "help desk", "service")),
    ("Usability and onboarding", ("confusing", "difficult", "onboarding", "unclear", "hard to use")),
    ("Product capability requests", ("need", "wish", "request", "please add", "missing feature")),
)


class InternalExtractionError(ValueError):
    pass


def _chunks(text: str) -> Iterator[str]:
    start = 0
    while start < len(text):
        end = min(start + CHUNK_SIZE, len(text))
        yield text[start:end]
        start = end


def _extract_pdf(data: bytes) -> str:
    if not data.startswith(b"%PDF-"):
        raise InternalExtractionError("The uploaded file is not a valid PDF.")
    try:
        with pymupdf.open(stream=data, filetype="pdf") as document:
            if document.page_count > 100:
                raise InternalExtractionError("PDFs are limited to 100 pages.")
            return "\n".join(page.get_text() for page in document)
    except (pymupdf.FileDataError, RuntimeError) as exc:
        raise InternalExtractionError("The PDF could not be read.") from exc


def _extract_csv(data: bytes) -> str:
    try:
        frame = pd.read_csv(
            BytesIO(data),
            dtype=str,
            keep_default_na=False,
            nrows=5_000,
        )
    except (pd.errors.ParserError, UnicodeDecodeError, ValueError) as exc:
        raise InternalExtractionError("The CSV could not be read.") from exc
    return frame.to_string(index=False)


def _extract_xlsx(data: bytes) -> str:
    if not data.startswith(b"PK"):
        raise InternalExtractionError("The uploaded file is not a valid XLSX workbook.")
    try:
        sheets = pd.read_excel(
            BytesIO(data),
            sheet_name=None,
            dtype=str,
            keep_default_na=False,
            nrows=5_000,
        )
    except (BadZipFile, OSError, ValueError, ImportError) as exc:
        raise InternalExtractionError("The Excel workbook could not be read.") from exc
    return "\n".join(
        f"Sheet: {name}\n{frame.to_string(index=False)}"
        for name, frame in sheets.items()
    )


def extract_upload_text(filename: str, data: bytes) -> str:
    extension = Path(filename).suffix.casefold()
    if extension not in ALLOWED_EXTENSIONS:
        raise InternalExtractionError(
            "Supported uploads are PDF, CSV, XLSX, TXT, and Markdown."
        )
    if not data:
        raise InternalExtractionError("The uploaded file is empty.")
    if len(data) > MAX_UPLOAD_BYTES:
        raise InternalExtractionError("Uploads are limited to 10 MB.")

    if extension == ".pdf":
        extracted = _extract_pdf(data)
    elif extension == ".csv":
        extracted = _extract_csv(data)
    elif extension == ".xlsx":
        extracted = _extract_xlsx(data)
    else:
        try:
            extracted = data.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise InternalExtractionError(
                "Text uploads must use UTF-8 encoding."
            ) from exc

    extracted = extracted.strip()
    if not extracted:
        raise InternalExtractionError("No readable text was found in the upload.")
    if len(extracted) > MAX_EXTRACTED_CHARACTERS:
        extracted = extracted[:MAX_EXTRACTED_CHARACTERS]
    return extracted


def _sentences(text: str) -> Iterator[str]:
    for chunk in _chunks(text):
        for part in re.split(r"(?<=[.!?])\s+|\r?\n+", chunk):
            sentence = re.sub(r"\s+", " ", part).strip(" \t|")
            if len(sentence) >= 20:
                yield sentence[:1_000]


def _finding_kind(sentence: str) -> str | None:
    normalized = sentence.casefold()
    for kind in ("lost_deal", "objection", "request", "risk", "pattern"):
        if any(re.search(pattern, normalized) for pattern in FINDING_PATTERNS[kind]):
            return kind
    return None


def _theme_key(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", text.casefold()).strip()


def _named_theme(text: str) -> str | None:
    normalized = text.casefold()
    return next(
        (
            theme
            for theme, markers in THEME_MARKERS
            if any(marker in normalized for marker in markers)
        ),
        None,
    )


def extract_findings(text: str) -> list[dict[str, object]]:
    grouped: dict[tuple[str, str], list[str]] = defaultdict(list)
    display_text: dict[tuple[str, str], str] = {}
    for sentence in _sentences(text):
        kind = _finding_kind(sentence)
        if kind is None:
            continue
        theme = _named_theme(sentence) or sentence
        key = (kind, _theme_key(theme))
        grouped[key].append(sentence)
        display_text.setdefault(key, theme)

    return [
        {
            "kind": kind,
            "text": display_text[(kind, theme)],
            "frequency": len(quotes),
            "quote": quotes[0],
            "quotes": list(dict.fromkeys(quotes))[:3],
        }
        for (kind, theme), quotes in grouped.items()
    ]


def store_internal_upload(
    session: Session,
    company_id: UUID,
    filename: str,
    data: bytes,
    is_synthetic: bool,
) -> tuple[InternalUpload, list[InternalFinding]]:
    text = extract_upload_text(filename, data)
    findings = extract_findings(text)
    upload = InternalUpload(
        company_id=company_id,
        filename=Path(filename).name[:255],
        type=Path(filename).suffix.casefold().lstrip("."),
        is_synthetic=is_synthetic,
    )
    session.add(upload)
    session.flush()
    stored_findings = [
        InternalFinding(
            company_id=company_id,
            upload_id=upload.id,
            kind=str(finding["kind"]),
            text=str(finding["text"]),
            frequency=int(finding["frequency"]),
            quote=str(finding["quote"]),
            quotes=[str(quote) for quote in finding["quotes"]],
        )
        for finding in findings
    ]
    session.add_all(stored_findings)
    session.commit()
    session.refresh(upload)
    return upload, stored_findings


def _customer_sentences(text: str) -> Iterator[str]:
    seen: set[str] = set()
    for sentence in _sentences(text):
        normalized = sentence.casefold()
        if not any(marker in normalized for marker in CUSTOMER_PROBLEM_MARKERS):
            continue
        key = _theme_key(sentence)
        if key and key not in seen:
            seen.add(key)
            yield sentence


def _customer_theme(sentence: str) -> str:
    return _named_theme(sentence) or sentence


def rebuild_customer_signals(session: Session, company_id: UUID) -> int:
    documents = list(
        session.scalars(
            select(Document)
            .join(Source, Source.id == Document.source_id)
            .where(
                Document.company_id == company_id,
                Source.category == "customers",
            )
        )
    )
    grouped: dict[str, dict[str, object]] = {}
    for document in documents:
        for sentence in _customer_sentences(document.content):
            theme = _customer_theme(sentence)
            key = _theme_key(theme)
            signal = grouped.setdefault(
                key,
                {"theme": theme, "frequency": 0, "quotes": [], "source_urls": []},
            )
            signal["frequency"] = int(signal["frequency"]) + 1
            quotes = signal["quotes"]
            if isinstance(quotes, list) and sentence not in quotes and len(quotes) < 3:
                quotes.append(sentence)
            urls = signal["source_urls"]
            if isinstance(urls, list) and document.url not in urls:
                urls.append(document.url)

    session.execute(delete(CustomerSignal).where(CustomerSignal.company_id == company_id))
    session.add_all(
        [
            CustomerSignal(
                company_id=company_id,
                theme=str(signal["theme"]),
                frequency=int(signal["frequency"]),
                quotes=[str(quote) for quote in signal["quotes"]],
                source_urls=[str(url) for url in signal["source_urls"]],
            )
            for signal in grouped.values()
        ]
    )
    session.commit()
    return len(grouped)
