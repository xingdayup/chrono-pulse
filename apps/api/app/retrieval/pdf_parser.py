"""Pure-CPU PDF parser built on MIT pdfplumber + Apache-2.0/BSD pypdfium2 (no AGPL PyMuPDF)."""

from __future__ import annotations

import io
import logging
import re
from datetime import date
from urllib.parse import unquote, urlparse

import pdfplumber
import pypdfium2 as pdfium

from app.core.errors import StepExecutionError
from app.db.enums import ErrorCategory, EvidenceSourceType
from app.retrieval.models import ParsedDoc, ParsedExcerpt, PdfFigureCandidate, split_into_excerpts
from app.retrieval.safe_fetcher import FetchedDoc
from app.storage.artifact_store import ArtifactStore

logger = logging.getLogger(__name__)

_PDF_DATE_RE = re.compile(r"(?:D:)?(20\d{2})(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])")
_URL_DATE_RE = re.compile(r"(20\d{2})[-/_]?(0[1-9]|1[0-2])[-/_]?(0[1-9]|[12]\d|3[01])")
_GENERIC_PDF_TITLE_RE = re.compile(
    r"^(?:presentation|powerpoint presentation|slide\s*\d*|untitled|document\s*\d*|"
    r"microsoft\s+word.*|microsoft\s+powerpoint.*|wps.*|pdf\s*document)$",
    re.IGNORECASE,
)
_DEFAULT_MAX_PAGES = 30
_DEFAULT_FIGURE_SCAN_PAGES = 15
_MIN_FIGURE_WIDTH_PT = 130.0
_MIN_FIGURE_HEIGHT_PT = 85.0
_MAX_FIGURE_ASPECT = 6.0
_RENDER_SCALE = 2.0
_MAX_IMAGE_EDGE_PX = 1400
_SCANNED_PAGE_TEXT_THRESHOLD = 40


def _is_generic_pdf_title(title: str) -> bool:
    cleaned = " ".join(title.split()).strip()
    if len(cleaned) < 4:
        return True
    return bool(_GENERIC_PDF_TITLE_RE.match(cleaned))


def _table_to_markdown(rows: list[list[str | None]]) -> str:
    cleaned_rows = [
        [" ".join((cell or "").split()) for cell in row]
        for row in rows
        if any((cell or "").strip() for cell in row)
    ]
    if not cleaned_rows:
        return ""
    col_count = max(len(r) for r in cleaned_rows)
    padded = [r + [""] * (col_count - len(r)) for r in cleaned_rows]
    header = "| " + " | ".join(padded[0]) + " |"
    sep = "| " + " | ".join(["---"] * col_count) + " |"
    body = ["| " + " | ".join(r) + " |" for r in padded[1:]]
    return "\n".join([header, sep, *body])


def _extract_pdf_date(metadata: dict | None, url: str) -> date | None:
    if metadata:
        for key in ("CreationDate", "ModDate"):
            val = str(metadata.get(key) or "")
            m = _PDF_DATE_RE.search(val)
            if m:
                try:
                    return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
                except ValueError:
                    pass

    m = _URL_DATE_RE.search(url)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            pass
    return None


def _fallback_title_from_url(url: str) -> str:
    parsed = urlparse(url)
    base = unquote(parsed.path.rsplit("/", 1)[-1])
    stem = base.rsplit(".", 1)[0].replace("_", " ").replace("-", " ").strip()
    return stem or parsed.netloc or url


def _pypdfium_page_text(raw_bytes: bytes, page_index: int) -> str:
    pdf_doc = pdfium.PdfDocument(raw_bytes)
    try:
        if page_index >= len(pdf_doc):
            return ""
        page = pdf_doc[page_index]
        textpage = page.get_textpage()
        try:
            return textpage.get_text_bounded() or ""
        finally:
            textpage.close()
            page.close()
    finally:
        pdf_doc.close()


def _render_page_pil(pdf_doc: pdfium.PdfDocument, page_index: int, *, scale: float = _RENDER_SCALE):
    page = pdf_doc[page_index]
    try:
        bitmap = page.render(scale=scale)
        try:
            return bitmap.to_pil()
        finally:
            bitmap.close()
    finally:
        page.close()


def _encode_png_bounded(pil_img) -> tuple[bytes, int, int]:
    """Resize oversized figure crops proportionally and encode as PNG bytes."""
    img = pil_img.convert("RGB")
    w, h = img.size
    longest = max(w, h)
    if longest > _MAX_IMAGE_EDGE_PX:
        ratio = _MAX_IMAGE_EDGE_PX / float(longest)
        img = img.resize((max(1, int(w * ratio)), max(1, int(h * ratio))))
        w, h = img.size
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue(), w, h


def _extract_pdf_figures(
    raw_bytes: bytes,
    page_records: list[tuple[int, float, float, list[dict], str]],
    *,
    artifact_store: ArtifactStore,
    max_figures: int,
) -> list[PdfFigureCandidate]:
    """Crop meaningful embedded charts/figures (or scanned pages) using pypdfium2 + Pillow."""
    if max_figures <= 0 or not page_records:
        return []

    candidates: list[PdfFigureCandidate] = []
    seen_shas: set[str] = set()

    try:
        pdf_doc = pdfium.PdfDocument(raw_bytes)
    except Exception as exc:
        logger.debug("pypdfium2 failed to open PDF for figure cropping: %s", exc)
        return []

    try:
        for page_num, pw, ph, images, page_text in page_records[:_DEFAULT_FIGURE_SCAN_PAGES]:
            if len(candidates) >= max_figures:
                break
            if pw <= 0 or ph <= 0 or (page_num - 1) >= len(pdf_doc):
                continue

            # Collect valid chart bounding boxes (x0, top, x1, bottom) in PDF points
            boxes: list[tuple[float, float, float, float]] = []
            for img_meta in images:
                try:
                    x0 = float(img_meta.get("x0", 0.0))
                    x1 = float(img_meta.get("x1", 0.0))
                    top = float(img_meta.get("top", 0.0))
                    bottom = float(img_meta.get("bottom", 0.0))
                except (TypeError, ValueError):
                    continue
                bw = x1 - x0
                bh = bottom - top
                if bw < _MIN_FIGURE_WIDTH_PT or bh < _MIN_FIGURE_HEIGHT_PT:
                    continue
                aspect = max(bw / bh, bh / bw)
                if aspect > _MAX_FIGURE_ASPECT:
                    continue
                # Skip near-full-page background watermarks on text-rich pages
                area_ratio = (bw * bh) / (pw * ph)
                if area_ratio > 0.88 and len(page_text) >= _SCANNED_PAGE_TEXT_THRESHOLD:
                    continue
                boxes.append((x0, top, x1, bottom))

            # Prioritize larger figures first on the same page
            boxes.sort(key=lambda b: (b[2] - b[0]) * (b[3] - b[1]), reverse=True)

            # Fallback for scanned pages / slide pages with little extractable text
            render_full_page = not boxes and len(page_text) < _SCANNED_PAGE_TEXT_THRESHOLD
            if not boxes and not render_full_page:
                continue

            try:
                pil_page = _render_page_pil(pdf_doc, page_num - 1)
            except Exception as exc:
                logger.debug("pypdfium2 page %d render failed: %s", page_num, exc)
                continue

            img_w, img_h = pil_page.size
            caption_hint = " ".join(page_text.split())[:180]
            fig_idx = 1

            crop_targets: list[tuple[int, int, int, int]] = []
            if render_full_page:
                crop_targets.append((0, 0, img_w, img_h))
            else:
                pad = 6
                for x0, top, x1, bottom in boxes:
                    px0 = max(0, int((x0 / pw) * img_w) - pad)
                    py0 = max(0, int((top / ph) * img_h) - pad)
                    px1 = min(img_w, int((x1 / pw) * img_w) + pad)
                    py1 = min(img_h, int((bottom / ph) * img_h) + pad)
                    if px1 - px0 >= 120 and py1 - py0 >= 80:
                        crop_targets.append((px0, py0, px1, py1))

            for box in crop_targets:
                if len(candidates) >= max_figures:
                    break
                cropped = pil_page if box == (0, 0, img_w, img_h) else pil_page.crop(box)
                png_bytes, out_w, out_h = _encode_png_bounded(cropped)
                ref = artifact_store.put(png_bytes, "png")
                if ref.sha256 in seen_shas:
                    continue
                seen_shas.add(ref.sha256)
                candidates.append(
                    PdfFigureCandidate(
                        page_num=page_num,
                        figure_index=fig_idx,
                        png_bytes=png_bytes,
                        sha256=ref.sha256,
                        width_px=out_w,
                        height_px=out_h,
                        caption_hint=caption_hint,
                    )
                )
                fig_idx += 1
    finally:
        pdf_doc.close()

    return candidates


def parse_pdf(
    doc: FetchedDoc,
    *,
    fallback_title: str | None = None,
    fallback_date: date | None = None,
    fallback_publisher: str | None = None,
    max_pages: int = _DEFAULT_MAX_PAGES,
    artifact_store: ArtifactStore | None = None,
    max_figures: int = 0,
) -> ParsedDoc:
    """Parse PDF text, tables & optional chart crops with page anchors."""
    if not doc.raw_bytes:
        raise StepExecutionError(ErrorCategory.PARSE_FAILED.value, f"Empty PDF at {doc.final_url}.")

    markdown_parts: list[str] = []
    excerpts: list[ParsedExcerpt] = []
    page_records: list[tuple[int, float, float, list[dict], str]] = []
    next_idx = 0
    metadata: dict | None = None

    try:
        with pdfplumber.open(io.BytesIO(doc.raw_bytes)) as pdf:
            metadata = pdf.metadata or {}
            pages = pdf.pages[:max_pages]
            for page_num, page in enumerate(pages, start=1):
                page_text = (page.extract_text() or "").strip()
                if not page_text:
                    page_text = _pypdfium_page_text(doc.raw_bytes, page_num - 1).strip()

                if max_figures > 0 and artifact_store is not None:
                    page_records.append(
                        (
                            page_num,
                            float(page.width or 0.0),
                            float(page.height or 0.0),
                            list(page.images or []),
                            page_text,
                        )
                    )

                if page_text:
                    markdown_parts.append(f"<!-- p.{page_num} -->\n{page_text}")
                    page_excerpts = split_into_excerpts(
                        page_text,
                        source_type=EvidenceSourceType.PDF,
                        location_prefix=f"p.{page_num}",
                        max_chars=200,
                        max_excerpts=max(0, 40 - len(excerpts)),
                        start_index=next_idx,
                    )
                    excerpts.extend(page_excerpts)
                    next_idx += len(page_excerpts)

                tables = page.extract_tables() or []
                for tbl_num, table in enumerate(tables, start=1):
                    md_table = _table_to_markdown(table)
                    if not md_table:
                        continue
                    markdown_parts.append(f"<!-- p.{page_num} table {tbl_num} -->\n{md_table}")
                    if len(excerpts) < 40:
                        compact = " ".join(md_table.split())[:200]
                        if len(compact) >= 12:
                            excerpts.append(
                                ParsedExcerpt(
                                    excerpt_index=next_idx,
                                    text=compact,
                                    source_type=EvidenceSourceType.PDF_TABLE,
                                    source_location=f"p.{page_num} table {tbl_num}",
                                )
                            )
                            next_idx += 1
    except StepExecutionError:
        raise
    except Exception as exc:
        raise StepExecutionError(
            ErrorCategory.PARSE_FAILED.value,
            f"PDF parsing failed for {doc.final_url}: {exc}",
        ) from exc

    figures: list[PdfFigureCandidate] = []
    if max_figures > 0 and artifact_store is not None:
        figures = _extract_pdf_figures(
            doc.raw_bytes,
            page_records,
            artifact_store=artifact_store,
            max_figures=max_figures,
        )

    full_markdown = "\n\n".join(markdown_parts).strip()
    if (not full_markdown or not excerpts) and not figures:
        raise StepExecutionError(
            ErrorCategory.PARSE_FAILED.value,
            f"No text layer extracted from PDF (possibly scanned) at {doc.final_url}.",
        )

    meta_title = " ".join((metadata.get("Title") or "").split()).strip() if metadata else ""
    usable_meta_title = "" if _is_generic_pdf_title(meta_title) else meta_title
    clean_fallback = (fallback_title or "").strip()
    title = usable_meta_title or clean_fallback or _fallback_title_from_url(doc.final_url)
    published_at = fallback_date or _extract_pdf_date(metadata, doc.final_url)
    publisher = fallback_publisher or urlparse(doc.final_url).netloc or None

    return ParsedDoc(
        url=doc.final_url,
        title=title[:500],
        publisher=publisher[:250] if publisher else None,
        published_at=published_at,
        date_unknown=published_at is None,
        source_type=EvidenceSourceType.PDF,
        markdown=full_markdown,
        excerpts=tuple(excerpts),
        snapshot_sha=doc.snapshot.sha256 if doc.snapshot else None,
        figures=tuple(figures),
    )
