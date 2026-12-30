"""Direct async client for official CNINFO (巨潮资讯) statutory disclosures & investor Q&A."""

from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass
from datetime import date, datetime
from typing import Protocol
from zoneinfo import ZoneInfo

import httpx

from app.retrieval.search_tavily import SearchHit

CNINFO_TOP_SEARCH_URL = "http://www.cninfo.com.cn/new/information/topSearch/query"
CNINFO_QUERY_URL = "http://www.cninfo.com.cn/new/hisAnnouncement/query"
CNINFO_STATIC_BASE = "https://static.cninfo.com.cn/"
_SHANGHAI = ZoneInfo("Asia/Shanghai")

# Known A-share orgId cache (fallback if topSearch hiccups; still refreshes dynamically)
_KNOWN_ORG_IDS: dict[str, str] = {
    "000999": "gssz0000999",  # 华润三九
    "300253": "9900020813",  # 卫宁健康
    "688271": "9900046286",  # 联影医疗
    "000538": "gssz0000538",  # 云南白药
    "002230": "9900004493",  # 科大讯飞
}

_NOISE_TITLE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"回购股份|外汇衍生品|套期保值|对外担保|担保进展|质押|解除质押|减持|限售股|"
        r"股东大会通知|独立董事.*声明|独立董事.*意见|聘任.*证券事务代表|聘任.*董事会秘书|"
        r"监事会决议|利润分配实施|闲置募集资金|现金管理|续聘会计师|变更注册资本|"
        r"法律意见书|核查意见|公司章程|议事规则|管理制度"
    ),
)

_HIGH_SIGNAL_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"投资者关系|调研|人工智能|AI|大模型|数智|数字化|智能化|智慧医疗|医疗器械|"
        r"注册证|获批|临床试验|战略合作|年度报告|半年度报告|季度报告|业绩|收购|并购|研发"
    ),
)

_HTML_TAG_RE = re.compile(r"<[^>]+>")


@dataclass(frozen=True, slots=True)
class TickerSpec:
    code: str
    name: str
    column: str = "szse"  # 'szse' or 'sse'


DEFAULT_COMPANY_TICKERS: tuple[TickerSpec, ...] = (
    TickerSpec(code="000999", name="华润三九", column="szse"),
)

DEFAULT_COMPETITOR_TICKERS: tuple[TickerSpec, ...] = (
    TickerSpec(code="300253", name="卫宁健康", column="szse"),
    TickerSpec(code="688271", name="联影医疗", column="sse"),
    TickerSpec(code="000538", name="云南白药", column="szse"),
)


class DisclosureClient(Protocol):
    async def fetch_disclosures(
        self,
        tickers: list[TickerSpec],
        *,
        start_date: date,
        end_date: date,
        max_per_ticker: int = 3,
    ) -> list[SearchHit]: ...


def is_relevant_fulltext_title(title: str) -> bool:
    """Keep strategic/business/AI disclosures and drop routine corporate housekeeping filings."""
    if any(p.search(title) for p in _HIGH_SIGNAL_PATTERNS):
        return True
    if any(p.search(title) for p in _NOISE_TITLE_PATTERNS):
        return False
    return True


def _clean_cninfo_title(raw: str) -> str:
    return " ".join(_HTML_TAG_RE.sub("", raw or "").split()).strip()


class CninfoClient:
    """Lightweight async CNINFO announcement & investor-relations client (no heavy pandas deps)."""

    def __init__(
        self,
        *,
        client: httpx.AsyncClient | None = None,
        timeout_s: float = 15.0,
        max_concurrency: int = 2,
    ) -> None:
        self._client = client
        self._timeout_s = timeout_s
        self._sem = asyncio.Semaphore(max_concurrency)
        self._org_cache: dict[str, str] = dict(_KNOWN_ORG_IDS)
        self._headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "Referer": "http://www.cninfo.com.cn/",
        }

    async def _resolve_org_id(self, http: httpx.AsyncClient, code: str) -> str | None:
        if code in self._org_cache:
            return self._org_cache[code]
        try:
            async with self._sem:
                resp = await http.post(
                    CNINFO_TOP_SEARCH_URL,
                    data={"keyWord": code, "maxNum": 5},
                    headers=self._headers,
                )
            resp.raise_for_status()
            items = resp.json() or []
            for item in items:
                if str(item.get("code") or "").strip() == code and item.get("orgId"):
                    org_id = str(item["orgId"]).strip()
                    self._org_cache[code] = org_id
                    return org_id
        except Exception:
            return None
        return None

    async def _query_tab(
        self,
        http: httpx.AsyncClient,
        ticker: TickerSpec,
        org_id: str,
        *,
        tab_name: str,
        start_date: date,
        end_date: date,
    ) -> list[dict]:
        data = {
            "stock": f"{ticker.code},{org_id}",
            "tabName": tab_name,
            "pageSize": 15,
            "pageNum": 1,
            "column": ticker.column,
            "seDate": f"{start_date.isoformat()}~{end_date.isoformat()}",
            "isHLtitle": "false",
        }
        async with self._sem:
            resp = await http.post(CNINFO_QUERY_URL, data=data, headers=self._headers)
        resp.raise_for_status()
        payload = resp.json() or {}
        return list(payload.get("announcements") or [])

    async def fetch_disclosures(
        self,
        tickers: list[TickerSpec],
        *,
        start_date: date,
        end_date: date,
        max_per_ticker: int = 3,
    ) -> list[SearchHit]:
        if not tickers:
            return []

        owns_client = self._client is None
        http = self._client or httpx.AsyncClient(timeout=self._timeout_s)
        hits: list[SearchHit] = []
        seen_urls: set[str] = set()

        try:
            for ticker in tickers:
                org_id = await self._resolve_org_id(http, ticker.code)
                if not org_id:
                    continue

                ticker_hits: list[SearchHit] = []
                # Query 'relation' (investor Q&A) first, then filtered 'fulltext' announcements
                for tab_name in ("relation", "fulltext"):
                    if len(ticker_hits) >= max_per_ticker:
                        break
                    try:
                        anns = await self._query_tab(
                            http,
                            ticker,
                            org_id,
                            tab_name=tab_name,
                            start_date=start_date,
                            end_date=end_date,
                        )
                    except Exception:
                        continue

                    for ann in anns:
                        if len(ticker_hits) >= max_per_ticker:
                            break
                        adjunct = str(ann.get("adjunctUrl") or "").strip().lstrip("/")
                        if not adjunct:
                            continue
                        pdf_url = CNINFO_STATIC_BASE + adjunct
                        if pdf_url in seen_urls:
                            continue

                        clean_title = _clean_cninfo_title(str(ann.get("announcementTitle") or ""))
                        if not clean_title:
                            continue
                        if tab_name == "fulltext" and not is_relevant_fulltext_title(clean_title):
                            continue

                        ts_ms = ann.get("announcementTime")
                        pub_str: str | None = None
                        if isinstance(ts_ms, (int, float)) and ts_ms > 0:
                            pub_str = (
                                datetime.fromtimestamp(ts_ms / 1000.0, tz=_SHANGHAI)
                                .date()
                                .isoformat()
                            )

                        sec_name = str(ann.get("secName") or ticker.name).strip()
                        seen_urls.add(pdf_url)
                        ticker_hits.append(
                            SearchHit(
                                url=pdf_url,
                                title=f"{sec_name}：{clean_title}",
                                snippet=f"{sec_name}巨潮资讯公开披露（{tab_name}）：{clean_title}",
                                published_date=pub_str,
                                score=1.0 if tab_name == "relation" else 0.9,
                                channel="CNINFO",
                                publisher_hint=f"巨潮资讯（{sec_name}）",
                            )
                        )

                hits.extend(ticker_hits)
        finally:
            if owns_client:
                await http.aclose()

        return hits
