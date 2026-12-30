"""HTML parser using trafilatura (Markdown + tables) and htmldate (Chinese/ISO dates)."""

from __future__ import annotations

import re
from datetime import date
from urllib.parse import urlparse

import htmldate
import trafilatura

from app.core.errors import StepExecutionError
from app.db.enums import ErrorCategory, EvidenceSourceType
from app.retrieval.guards import looks_like_block_page, looks_like_word_list_dump
from app.retrieval.models import ParsedDoc, split_into_excerpts
from app.retrieval.safe_fetcher import FetchedDoc

_TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.IGNORECASE | re.DOTALL)
_CN_DATE_RE = re.compile(
    r"(20\d{2})\s*[年\-/.]\s*(0?[1-9]|1[0-2])\s*[月\-/.]\s*(0?[1-9]|[12]\d|3[01])日?"
)


def _decode_html(raw: bytes) -> str:
    for enc in ("utf-8", "gb18030", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def _extract_date(html: str, url: str) -> date | None:
    # 1. Fast high-precision pass (URL / <meta> / JSON-LD) without year-only Jan-1 guessing
    try:
        fast = htmldate.find_date(html, url=url, original_date=True, extensive_search=False)
        if fast:
            parsed = date.fromisoformat(fast[:10])
            if not (parsed.month == 1 and parsed.day == 1):
                return parsed
    except Exception:
        pass

    # 2. Explicit Chinese/ISO full date in header/body (e.g. "2026年10月15日")
    match = _CN_DATE_RE.search(html[:12_000])
    if match:
        try:
            return date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
        except ValueError:
            pass

    # 3. Extensive fallback
    try:
        found = htmldate.find_date(html, url=url, original_date=True, extensive_search=True)
        if found:
            return date.fromisoformat(found[:10])
    except Exception:
        pass
    return None


def _extract_title(html: str, fallback_url: str) -> str:
    meta = trafilatura.extract_metadata(html, default_url=fallback_url)
    if meta and meta.title:
        return " ".join(meta.title.split()).strip()[:500]
    match = _TITLE_RE.search(html[:20_000])
    if match:
        return " ".join(match.group(1).split()).strip()[:500]
    return urlparse(fallback_url).netloc or fallback_url


def parse_html(doc: FetchedDoc, *, fallback_title: str | None = None) -> ParsedDoc:
    """Parse an HTML FetchedDoc into clean Markdown, publication date, and numbered excerpts."""
    html = _decode_html(doc.raw_bytes)
    if looks_like_block_page(html):
        raise StepExecutionError(
            ErrorCategory.FETCH_BLOCKED.value,
            f"Blocked/anti-bot HTML page at {doc.final_url}.",
        )

    markdown = trafilatura.extract(
        html,
        url=doc.final_url,
        output_format="markdown",
        include_tables=True,
        include_links=False,
        include_comments=False,
        favor_recall=True,
    )
    if not markdown or len(markdown.strip()) < 30:
        raise StepExecutionError(
            ErrorCategory.PARSE_FAILED.value,
            f"Empty or unreadable HTML body at {doc.final_url}.",
        )

    if looks_like_word_list_dump(markdown):
        raise StepExecutionError(
            ErrorCategory.PARSE_FAILED.value,
            f"Rejected non-prose word list dump at {doc.final_url}.",
        )

    published_at = _extract_date(html, doc.final_url)
    meta = trafilatura.extract_metadata(html, default_url=doc.final_url)
    title = (
        (meta.title if meta and meta.title else None)
        or fallback_title
        or _extract_title(html, doc.final_url)
    )
    publisher = (meta.sitename if meta and meta.sitename else None) or urlparse(
        doc.final_url
    ).netloc

    excerpts = split_into_excerpts(
        markdown,
        source_type=EvidenceSourceType.HTML,
        location_prefix="html",
        max_chars=200,
    )
    if not excerpts:
        raise StepExecutionError(
            ErrorCategory.PARSE_FAILED.value,
            f"No usable excerpts extracted from HTML at {doc.final_url}.",
        )

    return ParsedDoc(
        url=doc.final_url,
        title=title[:500],
        publisher=publisher[:250] if publisher else None,
        published_at=published_at,
        date_unknown=published_at is None,
        source_type=EvidenceSourceType.HTML,
        markdown=markdown.strip(),
        excerpts=tuple(excerpts),
        snapshot_sha=doc.snapshot.sha256 if doc.snapshot else None,
    )
