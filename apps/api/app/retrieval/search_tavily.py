"""Search protocol and Tavily client implementation."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import date
from typing import Protocol

import httpx

from app.core.errors import StepExecutionError
from app.db.enums import ErrorCategory

TAVILY_SEARCH_URL = "https://api.tavily.com/search"


@dataclass(frozen=True, slots=True)
class SearchQuery:
    query: str
    include_domains: tuple[str, ...] = ()
    exclude_domains: tuple[str, ...] = ()
    max_results: int = 8
    start_date: date | None = None
    end_date: date | None = None


@dataclass(frozen=True, slots=True)
class SearchHit:
    url: str
    title: str
    snippet: str
    published_date: str | None = None
    score: float = 0.0
    channel: str = "OPEN"
    publisher_hint: str | None = None


class Searcher(Protocol):
    async def search(self, q: SearchQuery, *, channel: str = "OPEN") -> list[SearchHit]: ...


class TavilySearcher:
    """Async Tavily search API client with concurrency throttling and transient error mapping."""

    def __init__(
        self,
        api_key: str,
        *,
        client: httpx.AsyncClient | None = None,
        timeout_s: float = 30.0,
        max_concurrency: int = 3,
    ) -> None:
        self._api_key = api_key.strip()
        self._client = client
        self._timeout_s = timeout_s
        self._sem = asyncio.Semaphore(max_concurrency)

    async def search(self, q: SearchQuery, *, channel: str = "OPEN") -> list[SearchHit]:
        if not self._api_key:
            raise StepExecutionError(
                ErrorCategory.INTERNAL.value,
                "TAVILY_API_KEY is not configured.",
            )

        payload: dict = {
            "api_key": self._api_key,
            "query": q.query,
            "max_results": q.max_results,
            "search_depth": "advanced",
            "include_answer": False,
        }
        if q.include_domains:
            payload["include_domains"] = list(q.include_domains)
        if q.exclude_domains:
            payload["exclude_domains"] = list(q.exclude_domains)
        if q.start_date:
            payload["start_date"] = q.start_date.isoformat()
        if q.end_date:
            payload["end_date"] = q.end_date.isoformat()

        owns_client = self._client is None
        http = self._client or httpx.AsyncClient(timeout=self._timeout_s)
        try:
            async with self._sem:
                resp = await http.post(TAVILY_SEARCH_URL, json=payload)
            if resp.status_code == 429:
                raise StepExecutionError(
                    ErrorCategory.UPSTREAM_RATE_LIMIT.value,
                    "Tavily API rate limited (HTTP 429).",
                )
            if resp.status_code >= 500:
                raise StepExecutionError(
                    ErrorCategory.UPSTREAM_TIMEOUT.value,
                    f"Tavily transient HTTP {resp.status_code}: {resp.text[:200]}",
                )
            resp.raise_for_status()
            data = resp.json()
        except httpx.TimeoutException as exc:
            raise StepExecutionError(
                ErrorCategory.UPSTREAM_TIMEOUT.value,
                f"Tavily search timed out ({type(exc).__name__}): {exc}",
            ) from exc
        except httpx.TransportError as exc:
            # Connection resets / TLS drops under parallel load are transient and retryable
            raise StepExecutionError(
                ErrorCategory.UPSTREAM_TIMEOUT.value,
                f"Tavily transport error ({type(exc).__name__}): {exc}",
            ) from exc
        except StepExecutionError:
            raise
        except Exception as exc:
            raise StepExecutionError(
                ErrorCategory.FETCH_FAILED.value,
                f"Tavily search failed ({type(exc).__name__}): {exc}",
            ) from exc
        finally:
            if owns_client:
                await http.aclose()

        hits: list[SearchHit] = []
        for item in data.get("results", []):
            url = (item.get("url") or "").strip()
            if not url:
                continue
            hits.append(
                SearchHit(
                    url=url,
                    title=(item.get("title") or url).strip(),
                    snippet=(item.get("content") or "").strip(),
                    published_date=item.get("published_date"),
                    score=float(item.get("score") or 0.0),
                    channel=channel,
                )
            )
        return hits
