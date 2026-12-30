"""SSRF-safe asynchronous HTTP fetcher with MIME/size caps and redirect hop validation."""

from __future__ import annotations

import asyncio
import ipaddress
import socket
from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import urljoin, urlparse

import httpx

from app.core.errors import JiuMaiError
from app.db.enums import ErrorCategory
from app.retrieval.guards import looks_like_block_page, looks_like_raw_pdf_bytes
from app.storage.artifact_store import ArtifactRef, ArtifactStore

ALLOWED_SCHEMES = frozenset({"http", "https"})
HTML_TEXT_MIMES = frozenset({"text/html", "text/plain", "application/xhtml+xml"})
PDF_MIMES = frozenset({"application/pdf", "application/x-pdf"})
BINARY_FALLBACK_MIMES = frozenset({"application/octet-stream", ""})

DEFAULT_MAX_HTML_BYTES = 512 * 1024  # 512 KB
DEFAULT_MAX_PDF_BYTES = 15 * 1024 * 1024  # 15 MB
DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (compatible; JiuMaiBot/0.1; +https://jiumai.local) AppleWebKit/537.36"
)

DnsResolver = Callable[[str], list[str]]


class FetchError(JiuMaiError):
    """Structured fetch failure mapped to ErrorCategory."""

    def __init__(self, category: ErrorCategory, message: str, url: str) -> None:
        super().__init__(message)
        self.category = category
        self.url = url


@dataclass(frozen=True, slots=True)
class FetchPolicy:
    max_html_bytes: int = DEFAULT_MAX_HTML_BYTES
    max_pdf_bytes: int = DEFAULT_MAX_PDF_BYTES
    max_redirects: int = 5
    connect_timeout_s: float = 8.0
    read_timeout_s: float = 20.0
    user_agent: str = DEFAULT_USER_AGENT


@dataclass(frozen=True, slots=True)
class FetchedDoc:
    url: str
    final_url: str
    content_type: str
    is_pdf: bool
    raw_bytes: bytes
    snapshot: ArtifactRef | None = None


def _is_disallowed_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    """Reject any non-global address (private, loopback, link-local, CGNAT 100.64/10, Fake-IP)."""
    return (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_reserved
        or ip.is_multicast
        or ip.is_unspecified
        or not ip.is_global
    )


def _default_dns_resolve(host: str) -> list[str]:
    infos = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
    return list({info[4][0] for info in infos})


async def validate_public_url(
    url: str,
    *,
    resolver: DnsResolver | None = None,
) -> str:
    """Validate URL scheme, authority syntax, and resolved public IP addresses."""
    if not isinstance(url, str) or not url.strip():
        raise FetchError(ErrorCategory.FETCH_BLOCKED, "Empty URL.", url or "")

    cleaned = url.strip()
    parsed = urlparse(cleaned)
    if parsed.scheme.lower() not in ALLOWED_SCHEMES:
        raise FetchError(
            ErrorCategory.FETCH_BLOCKED,
            f"Disallowed URL scheme: {parsed.scheme!r}.",
            cleaned,
        )
    if "\\" in parsed.netloc or not parsed.hostname:
        raise FetchError(
            ErrorCategory.FETCH_BLOCKED,
            "Invalid URL authority or missing host.",
            cleaned,
        )

    host = parsed.hostname
    try:
        if resolver is not None:
            ip_strings = resolver(host)
        else:
            ip_strings = await asyncio.to_thread(_default_dns_resolve, host)
    except OSError as exc:
        raise FetchError(
            ErrorCategory.FETCH_FAILED,
            f"DNS resolution failed for {host!r}: {exc}",
            cleaned,
        ) from exc

    if not ip_strings:
        raise FetchError(ErrorCategory.FETCH_FAILED, f"No DNS records for {host!r}.", cleaned)

    for ip_str in ip_strings:
        try:
            ip = ipaddress.ip_address(ip_str)
        except ValueError as exc:
            raise FetchError(
                ErrorCategory.FETCH_BLOCKED,
                f"Invalid IP resolved for {host!r}: {ip_str!r}.",
                cleaned,
            ) from exc
        if _is_disallowed_ip(ip):
            raise FetchError(
                ErrorCategory.FETCH_BLOCKED,
                f"SSRF blocked: host {host!r} resolved to non-global IP {ip_str}.",
                cleaned,
            )

    return cleaned


def _parse_mime(content_type_header: str) -> str:
    return content_type_header.split(";", 1)[0].strip().lower()


async def safe_fetch(
    url: str,
    *,
    policy: FetchPolicy | None = None,
    artifact_store: ArtifactStore | None = None,
    client: httpx.AsyncClient | None = None,
    resolver: DnsResolver | None = None,
) -> FetchedDoc:
    """Fetch a public HTML/Text/PDF document with per-hop SSRF validation and byte caps."""
    cfg = policy or FetchPolicy()
    current_url = await validate_public_url(url, resolver=resolver)

    owns_client = client is None
    http = client or httpx.AsyncClient(
        timeout=httpx.Timeout(
            connect=cfg.connect_timeout_s, read=cfg.read_timeout_s, write=10.0, pool=10.0
        ),
        headers={"User-Agent": cfg.user_agent},
        follow_redirects=False,
    )

    try:
        for _hop in range(cfg.max_redirects + 1):
            try:
                async with http.stream("GET", current_url, follow_redirects=False) as resp:
                    if resp.is_redirect:
                        location = resp.headers.get("location")
                        if not location:
                            raise FetchError(
                                ErrorCategory.FETCH_FAILED,
                                "Redirect missing Location header.",
                                current_url,
                            )
                        next_url = urljoin(str(resp.url), location)
                        current_url = await validate_public_url(next_url, resolver=resolver)
                        continue

                    if resp.status_code == 429:
                        raise FetchError(
                            ErrorCategory.UPSTREAM_RATE_LIMIT,
                            f"HTTP 429 rate limited at {current_url}.",
                            current_url,
                        )
                    if resp.status_code in (401, 403):
                        raise FetchError(
                            ErrorCategory.FETCH_BLOCKED,
                            f"HTTP {resp.status_code} access denied at {current_url}.",
                            current_url,
                        )
                    if resp.status_code >= 400:
                        raise FetchError(
                            ErrorCategory.FETCH_FAILED,
                            f"HTTP {resp.status_code} at {current_url}.",
                            current_url,
                        )

                    mime = _parse_mime(resp.headers.get("content-type", ""))
                    is_pdf_header = mime in PDF_MIMES
                    is_html_header = mime in HTML_TEXT_MIMES
                    is_binary_fallback = mime in BINARY_FALLBACK_MIMES

                    if not (is_pdf_header or is_html_header or is_binary_fallback):
                        raise FetchError(
                            ErrorCategory.FETCH_BLOCKED,
                            f"Disallowed MIME type {mime!r} at {current_url}.",
                            current_url,
                        )

                    provisional_limit = (
                        cfg.max_pdf_bytes
                        if (is_pdf_header or is_binary_fallback)
                        else cfg.max_html_bytes
                    )
                    cl_header = resp.headers.get("content-length")
                    if cl_header and cl_header.isdigit() and int(cl_header) > provisional_limit:
                        raise FetchError(
                            ErrorCategory.FETCH_BLOCKED,
                            f"Content-Length {cl_header} exceeds limit {provisional_limit}.",
                            current_url,
                        )

                    chunks = bytearray()
                    detected_pdf = is_pdf_header
                    limit = provisional_limit

                    async for chunk in resp.aiter_bytes(chunk_size=16_384):
                        chunks.extend(chunk)
                        if (
                            not detected_pdf
                            and len(chunks) >= 5
                            and looks_like_raw_pdf_bytes(bytes(chunks[:1024]))
                        ):
                            detected_pdf = True
                            limit = cfg.max_pdf_bytes
                        elif (
                            is_binary_fallback
                            and not detected_pdf
                            and len(chunks) > cfg.max_html_bytes
                        ):
                            msg = f"Binary response exceeded {cfg.max_html_bytes} bytes."
                            raise FetchError(ErrorCategory.FETCH_BLOCKED, msg, current_url)

                        if len(chunks) > limit:
                            raise FetchError(
                                ErrorCategory.FETCH_BLOCKED,
                                f"Decompressed response exceeded limit {limit} bytes.",
                                current_url,
                            )

                    raw = bytes(chunks)
                    if not detected_pdf and looks_like_raw_pdf_bytes(raw):
                        detected_pdf = True

                    if is_binary_fallback and not detected_pdf:
                        raise FetchError(
                            ErrorCategory.FETCH_BLOCKED,
                            f"Disallowed binary MIME {mime!r} (not a PDF) at {current_url}.",
                            current_url,
                        )

                    if not detected_pdf:
                        preview = raw[:8192].decode("utf-8", errors="ignore")
                        if looks_like_block_page(preview):
                            raise FetchError(
                                ErrorCategory.FETCH_BLOCKED,
                                f"Anti-bot / challenge page detected at {current_url}.",
                                current_url,
                            )

                    ext = "pdf" if detected_pdf else "html"
                    snapshot = artifact_store.put(raw, ext) if artifact_store is not None else None
                    return FetchedDoc(
                        url=url,
                        final_url=str(resp.url),
                        content_type="application/pdf" if detected_pdf else (mime or "text/html"),
                        is_pdf=detected_pdf,
                        raw_bytes=raw,
                        snapshot=snapshot,
                    )
            except httpx.TimeoutException as exc:
                raise FetchError(
                    ErrorCategory.UPSTREAM_TIMEOUT,
                    f"Request timed out for {current_url}: {exc}",
                    current_url,
                ) from exc
            except httpx.HTTPError as exc:
                raise FetchError(
                    ErrorCategory.FETCH_FAILED,
                    f"HTTP transport error for {current_url}: {exc}",
                    current_url,
                ) from exc

        raise FetchError(
            ErrorCategory.FETCH_FAILED,
            f"Too many redirects (> {cfg.max_redirects}) for {url}.",
            current_url,
        )
    finally:
        if owns_client:
            await http.aclose()
