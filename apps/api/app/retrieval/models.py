"""Common parsed document structures and excerpt chunking for citation anchoring."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from app.db.enums import EvidenceSourceType


@dataclass(frozen=True, slots=True)
class ParsedExcerpt:
    excerpt_index: int
    text: str
    source_type: EvidenceSourceType
    source_location: str
    figure_sha: str | None = None


@dataclass(frozen=True, slots=True)
class PdfFigureCandidate:
    page_num: int
    figure_index: int
    png_bytes: bytes
    sha256: str
    width_px: int
    height_px: int
    caption_hint: str = ""


@dataclass(frozen=True, slots=True)
class ParsedDoc:
    url: str
    title: str
    publisher: str | None
    published_at: date | None
    date_unknown: bool
    source_type: EvidenceSourceType
    markdown: str
    excerpts: tuple[ParsedExcerpt, ...]
    snapshot_sha: str | None = None
    figures: tuple[PdfFigureCandidate, ...] = ()


def split_into_excerpts(
    text: str,
    *,
    source_type: EvidenceSourceType,
    location_prefix: str,
    max_chars: int = 200,
    max_excerpts: int = 30,
    start_index: int = 0,
) -> list[ParsedExcerpt]:
    """Split normalized text into bounded verbatim excerpts suitable for exact citation backfill."""
    excerpts: list[ParsedExcerpt] = []
    idx = start_index

    for raw_para in text.splitlines():
        para = " ".join(raw_para.split()).strip()
        if len(para) < 12:
            continue
        cursor = 0
        while cursor < len(para) and len(excerpts) < max_excerpts:
            chunk = para[cursor : cursor + max_chars].strip()
            if len(chunk) >= 12:
                excerpts.append(
                    ParsedExcerpt(
                        excerpt_index=idx,
                        text=chunk,
                        source_type=source_type,
                        source_location=f"{location_prefix}#{idx}",
                    )
                )
                idx += 1
            cursor += max_chars
        if len(excerpts) >= max_excerpts:
            break

    return excerpts
