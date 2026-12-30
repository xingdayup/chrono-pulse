"""Offline unit tests for Step 2: SSRF fetcher, guards, policy, HTML & PDF parsers."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import httpx
import pytest

from app.core.errors import StepExecutionError
from app.db.enums import ErrorCategory, EvidenceSourceType, StepName
from app.retrieval.cninfo import CninfoClient, TickerSpec, is_relevant_fulltext_title
from app.retrieval.guards import canonicalize_url, looks_like_spam_hit
from app.retrieval.html_parser import parse_html
from app.retrieval.pdf_parser import parse_pdf
from app.retrieval.policy import build_channel_policy, select_with_authoritative_quota
from app.retrieval.safe_fetcher import (
    FetchedDoc,
    FetchError,
    FetchPolicy,
    safe_fetch,
    validate_public_url,
)
from app.storage.artifact_store import ArtifactStore


def _build_minimal_pdf_with_text_and_table() -> bytes:
    """Build a valid single-page PDF with digital text and a drawn 2x2 grid table."""
    content = (
        "BT /F1 12 Tf 50 760 Td "
        "(Health AI Policy Report 2026: National医保 DRG AI Guidance Released) Tj ET\n"
        "BT /F1 11 Tf 50 730 Td "
        "(Medical AI diagnostic devices reached 128 Class III approvals in 2026.) Tj ET\n"
        # Draw a simple 2x2 grid table with clear borders for pdfplumber
        "0.5 w\n"
        "50 680 300 0 re S\n"
        "50 660 300 0 re S\n"
        "50 640 300 0 re S\n"
        "50 640 0 40 re S\n"
        "200 640 0 40 re S\n"
        "350 640 0 40 re S\n"
        "BT /F1 10 Tf 60 666 Td (Metric) Tj ET\n"
        "BT /F1 10 Tf 210 666 Td (Value) Tj ET\n"
        "BT /F1 10 Tf 60 646 Td (Approvals) Tj ET\n"
        "BT /F1 10 Tf 210 646 Td (128) Tj ET\n"
    ).encode("latin-1", errors="ignore")

    objects = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        (
            b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >> endobj\n"
        ),
        b"4 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
        (
            f"5 0 obj << /Length {len(content)} >> stream\n".encode("ascii")
            + content
            + b"\nendstream endobj\n"
        ),
        (
            b"6 0 obj << /Title (Health AI Annual Report) "
            b"/CreationDate (D:20261115100000Z) >> endobj\n"
        ),
    ]

    buf = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objects:
        offsets.append(len(buf))
        buf.extend(obj)
    xref_pos = len(buf)
    buf.extend(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    buf.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        buf.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    trailer = (
        f"trailer << /Size {len(objects) + 1} /Root 1 0 R /Info 6 0 R >>\n"
        f"startxref\n{xref_pos}\n%%EOF\n"
    )
    buf.extend(trailer.encode("ascii"))
    return bytes(buf)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("url", "resolved_ip"),
    [
        ("http://127.0.0.1/admin", "127.0.0.1"),
        ("http://internal.local/x", "10.0.0.5"),
        ("http://metadata.aliyun/latest", "100.100.100.200"),  # CGNAT / Alibaba metadata
        ("http://fakeip.tun/test", "198.18.0.12"),  # TUN Fake-IP
        ("http://aws.meta/latest", "169.254.169.254"),
    ],
)
async def test_ssrf_blocks_non_global_ips(url: str, resolved_ip: str) -> None:
    with pytest.raises(FetchError) as exc_info:
        await validate_public_url(url, resolver=lambda _h: [resolved_ip])
    assert exc_info.value.category == ErrorCategory.FETCH_BLOCKED


@pytest.mark.asyncio
async def test_ssrf_blocks_disallowed_schemes() -> None:
    for bad in ("file:///etc/passwd", "ftp://example.com/a", "gopher://1.1.1.1"):
        with pytest.raises(FetchError) as exc_info:
            await validate_public_url(bad, resolver=lambda _h: ["93.184.216.34"])
        assert exc_info.value.category == ErrorCategory.FETCH_BLOCKED


@pytest.mark.asyncio
async def test_safe_fetch_blocks_redirect_to_private_ip() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "public.gov.cn":
            return httpx.Response(302, headers={"Location": "http://127.0.0.1/secret"})
        return httpx.Response(200, text="should never reach")

    def resolver(host: str) -> list[str]:
        return ["127.0.0.1"] if host == "127.0.0.1" else ["93.184.216.34"]

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(FetchError) as exc_info:
            await safe_fetch("https://public.gov.cn/doc", client=client, resolver=resolver)
        assert exc_info.value.category == ErrorCategory.FETCH_BLOCKED


@pytest.mark.asyncio
async def test_safe_fetch_blocks_anti_bot_pseudo_200_and_enforces_size_limit(
    tmp_path: Path,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/cf":
            cf_html = (
                "<html><body>Attention Required! | Cloudflare - "
                "Please verify you are a human</body></html>"
            )
            return httpx.Response(200, headers={"Content-Type": "text/html"}, text=cf_html)
        if request.url.path == "/huge":
            return httpx.Response(
                200,
                headers={"Content-Type": "text/html"},
                content=b"a" * (600 * 1024),
            )
        if request.url.path == "/download-no-ext":
            return httpx.Response(
                200,
                headers={"Content-Type": "application/octet-stream"},
                content=_build_minimal_pdf_with_text_and_table(),
            )
        return httpx.Response(404)

    store = ArtifactStore(tmp_path / "artifacts")
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(FetchError) as exc1:
            await safe_fetch(
                "https://example.org/cf", client=client, resolver=lambda _h: ["93.184.216.34"]
            )
        assert exc1.value.category == ErrorCategory.FETCH_BLOCKED

        with pytest.raises(FetchError) as exc2:
            await safe_fetch(
                "https://example.org/huge",
                policy=FetchPolicy(max_html_bytes=512 * 1024),
                client=client,
                resolver=lambda _h: ["93.184.216.34"],
            )
        assert exc2.value.category == ErrorCategory.FETCH_BLOCKED

        # Extensionless binary PDF must be auto-detected as PDF and persisted
        doc = await safe_fetch(
            "https://example.org/download-no-ext",
            artifact_store=store,
            client=client,
            resolver=lambda _h: ["93.184.216.34"],
        )
        assert doc.is_pdf is True
        assert doc.snapshot is not None
        assert store.path_of(doc.snapshot.sha256, ext="pdf").is_file()


def test_parse_html_extracts_markdown_table_and_chinese_date() -> None:
    html = """<!doctype html>
    <html lang="zh-CN">
      <head>
        <title>国家医保局发布人工智能辅助诊断收费指南</title>
        <meta property="og:site_name" content="国家医疗保障局" />
      </head>
      <body>
        <nav>首页 | 新闻中心 | 联系我们</nav>
        <article>
          <h1>国家医保局发布人工智能辅助诊断收费指南</h1>
          <p>发布日期：2026年11月12日</p>
          <p>国家医疗保障局正式印发《放射检查类医疗服务价格项目立项指南》，明确将人工智能辅助诊断纳入扩展项，促进医疗AI规范化临床落地。</p>
          <p>文件指出，医院在应用合规医疗大模型和影像AI系统时，应建立明确的质量控制与收费透明机制，提升基层诊疗效率。</p>
          <table>
            <tr><th>项目类别</th><th>收费规则</th></tr>
            <tr><td>放射检查AI辅助</td><td>作为扩展项计价</td></tr>
          </table>
        </article>
      </body>
    </html>"""
    fetched = FetchedDoc(
        url="https://www.nhsa.gov.cn/art/2026/11/12/art_104_12345.html",
        final_url="https://www.nhsa.gov.cn/art/2026/11/12/art_104_12345.html",
        content_type="text/html",
        is_pdf=False,
        raw_bytes=html.encode("utf-8"),
    )
    parsed = parse_html(fetched)
    assert parsed.source_type == EvidenceSourceType.HTML
    assert parsed.published_at == date(2026, 11, 12)
    assert parsed.date_unknown is False
    assert "人工智能辅助诊断" in parsed.markdown
    assert len(parsed.excerpts) >= 1
    assert all(len(e.text) <= 200 for e in parsed.excerpts)


def test_parse_pdf_extracts_text_table_and_date() -> None:
    pdf_bytes = _build_minimal_pdf_with_text_and_table()
    fetched = FetchedDoc(
        url="https://pdf.dfcfw.com/report/20261115_health_ai.pdf",
        final_url="https://pdf.dfcfw.com/report/20261115_health_ai.pdf",
        content_type="application/pdf",
        is_pdf=True,
        raw_bytes=pdf_bytes,
    )
    parsed = parse_pdf(fetched)
    assert parsed.source_type == EvidenceSourceType.PDF
    assert parsed.published_at == date(2026, 11, 15)
    assert "128 Class III approvals" in parsed.markdown
    assert any(e.source_type == EvidenceSourceType.PDF_TABLE for e in parsed.excerpts)
    assert any(e.source_location.startswith("p.1") for e in parsed.excerpts)


def test_parse_pdf_corrupted_raises_structured_error() -> None:
    fetched = FetchedDoc(
        url="https://example.org/broken.pdf",
        final_url="https://example.org/broken.pdf",
        content_type="application/pdf",
        is_pdf=True,
        raw_bytes=b"%PDF-1.4 corrupted garbage",
    )
    with pytest.raises(StepExecutionError) as exc_info:
        parse_pdf(fetched)
    assert exc_info.value.category == ErrorCategory.PARSE_FAILED.value


def test_policy_preserves_authoritative_quota() -> None:
    policy = build_channel_policy(StepName.POLITICS.value)
    assert "nhsa.gov.cn" in policy.authoritative_domains
    assert "qianzhan.com" in policy.exclude_domains

    auth = ["https://nhc.gov.cn/1", "https://nhsa.gov.cn/2", "https://nmpa.gov.cn/3"]
    open_hits = [
        "https://blog.a/1",
        "https://blog.b/2",
        "https://nhc.gov.cn/1",  # duplicate
        "https://blog.c/3",
    ]
    merged = select_with_authoritative_quota(
        auth, open_hits, key_fn=lambda x: x, max_total=5, authoritative_quota=3
    )
    assert merged[:3] == auth
    assert len(merged) == 5
    assert len(set(merged)) == 5


def test_canonicalize_url_dedups_pdf_cache_busters_and_tracking() -> None:
    u1 = "https://pdf.dfcfw.com/pdf/H3_AP202611091831564011_1.pdf"
    u2 = "https://pdf.dfcfw.com/pdf/H3_AP202611091831564011_1.pdf?1794296427000.pdf=#page=2"
    assert canonicalize_url(u1) == canonicalize_url(u2) == u1

    h1 = "https://Example.COM/news/1?id=42&utm_source=wechat&spm=abc#top"
    h2 = "https://example.com/news/1?id=42"
    assert canonicalize_url(h1) == canonicalize_url(h2) == h2


def test_spam_hit_filter_blocks_seo_spam_and_ai_aggregators() -> None:
    assert looks_like_spam_hit(
        "https://www.donews.com/sp/24710371/index.html",
        "pg问鼎更新AI健康助手2.0",
    )
    assert looks_like_spam_hit(
        "https://bot.taobao.com/tool-today_discovery/detail/abc.html",
        "医疗行业动态",
    )
    assert not looks_like_spam_hit(
        "https://www.nhsa.gov.cn/art/2026/11/12/art_104_12345.html",
        "国家医保局发布人工智能辅助诊断收费指南",
    )


def test_parse_pdf_falls_back_from_generic_presentation_title() -> None:
    pdf_bytes = _build_minimal_pdf_with_text_and_table().replace(
        b"/Title (Health AI Annual Report)",
        b"/Title (Presentation)",
    )
    fetched = FetchedDoc(
        url="https://pdf.dfcfw.com/pdf/H3_AP202611231831937809_1.pdf",
        final_url="https://pdf.dfcfw.com/pdf/H3_AP202611231831937809_1.pdf",
        content_type="application/pdf",
        is_pdf=True,
        raw_bytes=pdf_bytes,
    )
    parsed = parse_pdf(fetched, fallback_title="华润三九2026年11月深度研究报告")
    assert parsed.title == "华润三九2026年11月深度研究报告"


@pytest.mark.asyncio
async def test_cninfo_client_prioritizes_relation_and_filters_housekeeping_filings() -> None:
    assert is_relevant_fulltext_title("关于回购股份的进展公告") is False
    assert is_relevant_fulltext_title("开展以套期保值为目的的外汇衍生品交易的公告") is False
    assert is_relevant_fulltext_title("关于人工智能医疗器械获批注册证的公告") is True

    ts_ms = 1795651200000  # 2026-11-26 UTC+8

    def handler(request: httpx.Request) -> httpx.Response:
        body = request.content.decode("utf-8")
        if "tabName=relation" in body:
            return httpx.Response(
                200,
                json={
                    "announcements": [
                        {
                            "secName": "华润三九",
                            "announcementTitle": "2026年11月投资者关系活动记录表",
                            "adjunctUrl": "finalpage/2026-11-26/1225691371.PDF",
                            "announcementTime": ts_ms,
                        }
                    ]
                },
            )
        return httpx.Response(
            200,
            json={
                "announcements": [
                    {
                        "secName": "华润三九",
                        "announcementTitle": "关于回购股份的进展公告",
                        "adjunctUrl": "finalpage/2026-11-20/noise.PDF",
                        "announcementTime": ts_ms,
                    },
                    {
                        "secName": "华润三九",
                        "announcementTitle": "关于开展中医药数智化战略合作的公告",
                        "adjunctUrl": "finalpage/2026-11-22/ai_coop.PDF",
                        "announcementTime": ts_ms,
                    },
                ]
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        client = CninfoClient(client=http)
        hits = await client.fetch_disclosures(
            [TickerSpec(code="000999", name="华润三九", column="szse")],
            start_date=date(2026, 11, 1),
            end_date=date(2026, 11, 30),
            max_per_ticker=3,
        )

    assert len(hits) == 2
    assert hits[0].channel == "CNINFO"
    assert "投资者关系活动记录表" in hits[0].title
    assert hits[0].publisher_hint == "巨潮资讯（华润三九）"
    assert hits[0].url == "https://static.cninfo.com.cn/finalpage/2026-11-26/1225691371.PDF"
    assert "数智化战略合作" in hits[1].title


def _build_pdf_with_embedded_chart_image() -> bytes:
    """Create a valid 1-page PDF containing an embedded chart-sized raster image via Pillow."""
    import io

    from PIL import Image, ImageDraw

    img = Image.new("RGB", (600, 420), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    draw.rectangle([40, 260, 140, 380], fill=(0, 107, 70))
    draw.rectangle([180, 180, 280, 380], fill=(243, 112, 33))
    draw.rectangle([320, 100, 420, 380], fill=(0, 107, 70))
    buf = io.BytesIO()
    img.save(buf, format="PDF", resolution=72.0)
    return buf.getvalue()


def test_parse_pdf_extracts_chart_crop_png_to_artifact_store(tmp_path) -> None:
    pdf_bytes = _build_pdf_with_embedded_chart_image()
    store = ArtifactStore(tmp_path / "artifacts")
    fetched = FetchedDoc(
        url="https://pdf.dfcfw.com/report/20261118_chart_deck.pdf",
        final_url="https://pdf.dfcfw.com/report/20261118_chart_deck.pdf",
        content_type="application/pdf",
        is_pdf=True,
        raw_bytes=pdf_bytes,
    )
    parsed = parse_pdf(
        fetched,
        fallback_title="2026健康AI图表研报",
        artifact_store=store,
        max_figures=2,
    )
    assert len(parsed.figures) == 1
    fig = parsed.figures[0]
    assert fig.page_num == 1
    assert fig.png_bytes.startswith(b"\x89PNG\r\n\x1a\n")
    assert fig.width_px >= 120
    assert fig.height_px >= 80
    assert store.path_of(fig.sha256, ext="png").is_file()


@pytest.mark.asyncio
async def test_perspective_step_runs_vlm_figure_reading_within_budget(tmp_path) -> None:
    from app.engine.steps.perspective import run_perspective_step
    from app.engine.store import RunRecord
    from app.schemas.config import EffectiveConfig
    from app.schemas.llm_io import FigureInsightOutput
    from tests.fakes import FakeLLMClient, FakeSearcher

    pdf_bytes = _build_pdf_with_embedded_chart_image()
    store = ArtifactStore(tmp_path / "artifacts")

    async def _pdf_fetcher(url: str) -> FetchedDoc:
        return FetchedDoc(
            url=url,
            final_url=url,
            content_type="application/pdf",
            is_pdf=True,
            raw_bytes=pdf_bytes,
            snapshot=store.put(pdf_bytes, "pdf"),
        )

    class _SpyVisionLLM(FakeLLMClient):
        def __init__(self) -> None:
            super().__init__()
            self.vision_models_used: list[str] = []
            self.saw_image_url = False

        async def complete_json(self, model, messages, schema):
            if schema is FigureInsightOutput:
                self.vision_models_used.append(model)
                content = messages[-1]["content"]
                if isinstance(content, list) and any(
                    part.get("type") == "image_url"
                    and str(part.get("image_url", {}).get("url", "")).startswith(
                        "data:image/png;base64,"
                    )
                    for part in content
                ):
                    self.saw_image_url = True
            return await super().complete_json(model, messages, schema)

    cfg = EffectiveConfig().model_dump(mode="json")
    cfg["llm"]["vision_model"] = "deepseek-flash"
    cfg["llm"]["vision_budget_per_perspective"] = 1
    cfg["retrieval"]["max_reflection_rounds"] = 0

    run = RunRecord(
        id=99,
        run_type="MONTHLY",
        slug="monthly-2026-11",
        topic="2026-11 健康AI月报",
        question="分析行情变化",
        window_start=date(2026, 11, 1),
        window_end=date(2026, 11, 30),
        status="RUNNING",
        config_snapshot=cfg,
    )
    plan_output = {
        "perspectives": [
            {
                "perspective": StepName.MARKET.value,
                "focus_questions": ["市场规模预测"],
                "search_queries": ["MARKET 健康AI 市场规模 研报"],
            }
        ]
    }
    llm = _SpyVisionLLM()
    res = await run_perspective_step(
        run,
        StepName.MARKET,
        plan_output=plan_output,
        searcher=FakeSearcher(),
        llm=llm,
        artifact_store=store,
        fetcher=_pdf_fetcher,
    )

    # Budget cap of 1 enforced even when multiple search hits return PDFs
    assert llm.vision_models_used == ["deepseek-flash"]
    assert llm.saw_image_url is True
    assert res.output_json["vision_figures_analyzed"] == 1
    assert res.output_json["vision_figures_kept"] == 1
    assert len(res.evidences) >= 1
    assert res.evidences[0].source_type == EvidenceSourceType.PDF_FIGURE.value
    assert res.evidences[0].figure_sha is not None
    assert store.path_of(res.evidences[0].figure_sha, ext="png").is_file()
