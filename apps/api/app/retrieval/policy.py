"""Five-perspective health-AI retrieval policy (authoritative channels & blocklist)."""

from __future__ import annotations

from dataclasses import dataclass

from app.db.enums import StepName

DEFAULT_AUTHORITATIVE_DOMAINS: dict[str, list[str]] = {
    StepName.POLITICS.value: [
        "nhc.gov.cn",
        "nmpa.gov.cn",
        "nhsa.gov.cn",
        "cmde.org.cn",
        "gov.cn",
        "people.com.cn",
        "news.cn",
    ],
    StepName.MARKET.value: [
        "pdf.dfcfw.com",
        "vcbeat.top",
        "cn-healthcare.com",
        "36kr.com",
    ],
    StepName.COMPETITOR.value: [
        "static.cninfo.com.cn",
        "hkexnews.hk",
        "pdf.dfcfw.com",
        "vcbeat.top",
    ],
    StepName.CUSTOMER.value: [
        "ccgp.gov.cn",
        "dxy.cn",
        "cn-healthcare.com",
        "medlive.cn",
    ],
    # CR Sanjiu (000999.SZ) public disclosures ONLY — never internal/private sources
    StepName.COMPANY.value: [
        "static.cninfo.com.cn",
        "999.com.cn",
        "pdf.dfcfw.com",
        "cnstock.com",
        "stcn.com",
    ],
}

DEFAULT_EXCLUDE_DOMAINS: list[str] = [
    "qianzhan.com",
    "chyxx.com",
    "askci.com",
    "huaon.com",
    "baogao.com",
    "docin.com",
    "doc88.com",
    "wenku.baidu.com",
    "zhipin.com",
    "liepin.com",
    "51job.com",
    "zhidatoudi.com",
    "tianyancha.com",
    "qcc.com",
    "bot.taobao.com",
]

DEFAULT_COMPETITORS: list[str] = [
    "讯飞医疗",
    "联影智能",
    "卫宁健康",
    "云南白药",
    "阿里健康",
    "京东健康",
]


@dataclass(frozen=True, slots=True)
class PerspectiveChannelPolicy:
    perspective: str
    authoritative_domains: tuple[str, ...]
    exclude_domains: tuple[str, ...]
    authoritative_quota: int
    max_results_per_query: int


def build_channel_policy(
    perspective: str,
    retrieval_cfg: dict | None = None,
) -> PerspectiveChannelPolicy:
    cfg = retrieval_cfg or {}
    persp_map = cfg.get("perspectives") or {}
    persp_cfg = persp_map.get(perspective) or {}

    auth_domains = persp_cfg.get("authoritative_domains")
    if auth_domains is None:
        auth_domains = DEFAULT_AUTHORITATIVE_DOMAINS.get(perspective, [])

    exclude_domains = cfg.get("exclude_domains")
    if exclude_domains is None:
        exclude_domains = DEFAULT_EXCLUDE_DOMAINS

    return PerspectiveChannelPolicy(
        perspective=perspective,
        authoritative_domains=tuple(auth_domains),
        exclude_domains=tuple(exclude_domains),
        authoritative_quota=int(cfg.get("authoritative_quota", 3)),
        max_results_per_query=int(cfg.get("max_results_per_query", 8)),
    )


def select_with_authoritative_quota[T](
    authoritative_hits: list[T],
    open_hits: list[T],
    *,
    key_fn,
    max_total: int,
    authoritative_quota: int,
) -> list[T]:
    """Merge authoritative & open channel hits while guaranteeing authoritative quota slots."""
    selected: list[T] = []
    seen: set[str] = set()

    def _add(item: T) -> bool:
        k = key_fn(item)
        if k in seen:
            return False
        seen.add(k)
        selected.append(item)
        return True

    for hit in authoritative_hits:
        if len(selected) >= min(authoritative_quota, max_total):
            break
        _add(hit)

    for hit in open_hits:
        if len(selected) >= max_total:
            break
        _add(hit)

    for hit in authoritative_hits:
        if len(selected) >= max_total:
            break
        _add(hit)

    return selected
