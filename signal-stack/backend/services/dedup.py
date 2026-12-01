import hashlib
import re
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.models import Document


TRACKING_PARAMETERS = {
    "fbclid",
    "gclid",
    "mc_cid",
    "mc_eid",
}


def normalize_url(url: str) -> str:
    parsed = urlsplit(url.strip())
    scheme = parsed.scheme.lower()
    hostname = (parsed.hostname or "").lower().rstrip(".")
    if not scheme or not hostname:
        raise ValueError("Document URLs must be absolute HTTP or HTTPS URLs.")

    port = parsed.port
    if (scheme, port) in {("http", 80), ("https", 443)}:
        port = None
    netloc = hostname if port is None else f"{hostname}:{port}"
    if parsed.username or parsed.password:
        raise ValueError("Document URLs cannot include embedded credentials.")

    query = [
        (key, value)
        for key, value in parse_qsl(parsed.query, keep_blank_values=True)
        if key.casefold() not in TRACKING_PARAMETERS
        and not key.casefold().startswith("utm_")
    ]
    query.sort()
    path = re.sub(r"/{2,}", "/", parsed.path or "/")
    if path != "/":
        path = path.rstrip("/")
    return urlunsplit((scheme, netloc, path, urlencode(query), ""))


def content_hash(content: str) -> str:
    normalized = re.sub(r"\s+", " ", content).strip()
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def find_duplicate(
    session: Session,
    company_id: UUID,
    canonical_url: str,
    digest: str,
) -> tuple[Document | None, Document | None]:
    same_version = session.scalar(
        select(Document).where(
            Document.company_id == company_id,
            Document.canonical_url == canonical_url,
            Document.content_hash == digest,
        )
    )
    if same_version is not None:
        return same_version, same_version

    content_match = session.scalar(
        select(Document)
        .where(
            Document.company_id == company_id,
            Document.content_hash == digest,
        )
        .order_by(Document.discovered_at)
    )
    return None, content_match
