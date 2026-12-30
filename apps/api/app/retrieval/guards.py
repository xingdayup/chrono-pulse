"""Content-quality, URL canonicalization, and anti-bot/spam guards."""

from __future__ import annotations

from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

_BLOCK_PAGE_MARKERS: tuple[str, ...] = (
    "anubis uses a proof-of-work scheme",
    "making sure you're not a bot",
    "checking your browser before accessing",
    "enable javascript and cookies to continue",
    "please verify you are a human",
    "attention required! | cloudflare",
    "sorry, you have been blocked",
    "access denied",
    "您的访问过于频繁",
    "请完成安全验证",
    "人机验证",
    "滑块验证",
    "a required part of this site couldn't load",
    "a required part of this site couldn\u2019t load",
)

_BLOCK_PREFIX_LEN = 5_000
_PDF_STRUCTURE_MARKERS: tuple[str, ...] = (
    "endobj",
    "endstream",
    "/FlateDecode",
    "xref",
    "trailer",
)
_SENTENCE_ENDINGS = frozenset(".!?。！？")
_MIN_WORDLIST_LEN = 200_000
_MAX_WORDLIST_SENTENCE_DENSITY = 1 / 5000

_TRACKING_QUERY_PREFIXES = ("utm_",)
_TRACKING_QUERY_KEYS = frozenset(
    {"spm", "from", "ref", "source", "share_token", "timestamp", "t", "_t", "fbclid", "gclid"}
)
_SPAM_HOSTS = frozenset({"bot.taobao.com"})
_SPAM_HOST_PATH_PREFIXES: tuple[tuple[str, str], ...] = (("donews.com", "/sp/"),)
_SPAM_TITLE_MARKERS: tuple[str, ...] = (
    "pg问鼎",
    "pg电子",
    "开云体育",
    "乐鱼体育",
    "ag真人",
    "亚博体育",
    "bet365",
    "娱乐城",
    "菠菜",
)


def canonicalize_url(url: str) -> str:
    """Normalize URL for deduplication: drop fragments, tracking params, and PDF cache-busters."""
    raw = url.strip()
    parsed = urlparse(raw)
    scheme = parsed.scheme.lower() or "https"
    host = (parsed.hostname or "").lower()
    port = f":{parsed.port}" if parsed.port and parsed.port not in (80, 443) else ""
    netloc = f"{host}{port}" if host else parsed.netloc.lower()
    path = parsed.path or "/"

    if path.lower().endswith(".pdf"):
        clean_query = ""
    else:
        kept = [
            (k, v)
            for k, v in parse_qsl(parsed.query, keep_blank_values=False)
            if k.lower() not in _TRACKING_QUERY_KEYS
            and not any(k.lower().startswith(p) for p in _TRACKING_QUERY_PREFIXES)
        ]
        clean_query = urlencode(sorted(kept))

    return urlunparse((scheme, netloc, path, "", clean_query, ""))


def looks_like_spam_hit(url: str, title: str) -> bool:
    """Filter SEO-injected spam pages and AI aggregator mirrors from open search results."""
    parsed = urlparse(url.strip())
    host = (parsed.hostname or "").lower()
    path = (parsed.path or "").lower()
    if any(host == h or host.endswith("." + h) for h in _SPAM_HOSTS):
        return True
    for spam_host, path_prefix in _SPAM_HOST_PATH_PREFIXES:
        if (host == spam_host or host.endswith("." + spam_host)) and path.startswith(path_prefix):
            return True
    title_low = title.lower()
    return any(marker in title_low for marker in _SPAM_TITLE_MARKERS)


def looks_like_block_page(text: str) -> bool:
    """Detect HTTP 200 anti-bot / WAF / captcha interstitial pages."""
    prefix = text[:_BLOCK_PREFIX_LEN].lower()
    return any(marker in prefix for marker in _BLOCK_PAGE_MARKERS)


def looks_like_raw_pdf_bytes(data: bytes) -> bool:
    """Detect raw PDF content even when URL lacks .pdf suffix or sends wrong Content-Type."""
    head = data[:1024].lstrip()
    if head.startswith(b"%PDF-"):
        return True
    sample = data[:16_384].decode("latin-1", errors="ignore")
    hits = sum(1 for marker in _PDF_STRUCTURE_MARKERS if marker in sample)
    return hits >= 2


def looks_like_word_list_dump(text: str) -> bool:
    """Reject huge non-prose dumps while supporting CJK sentence punctuation."""
    if len(text) < _MIN_WORDLIST_LEN:
        return False
    endings = sum(1 for ch in text if ch in _SENTENCE_ENDINGS)
    return (endings / len(text)) < _MAX_WORDLIST_SENTENCE_DENSITY
