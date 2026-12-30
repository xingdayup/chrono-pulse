"""Feishu Card JSON 2.0 builders and card.action.trigger callback response wrappers.

Strictly follows Feishu Card JSON 2.0 schema:
- root `schema: "2.0"`
- `config.update_multi: true` for in-place patching across recipients
- `body.elements` layout
- `button.behaviors` (`callback` and `open_url`)
- `card.action.trigger` callback response wraps cards under `card: {type: "raw", data: ...}`.
"""

from __future__ import annotations

from typing import Any

from app.schemas.api import PublicChangeItem, ReportAdminDetailDTO, RunDetailDTO


def _base_card(
    *,
    title: str,
    subtitle: str | None,
    template: str,
    elements: list[dict[str, Any]],
) -> dict[str, Any]:
    header: dict[str, Any] = {
        "title": {"tag": "plain_text", "content": title[:120]},
        "template": template,
    }
    if subtitle:
        header["subtitle"] = {"tag": "plain_text", "content": subtitle[:120]}
    return {
        "schema": "2.0",
        "config": {"update_multi": True, "enable_forward": True},
        "header": header,
        "body": {"elements": elements},
    }


def _is_local_url(url: str) -> bool:
    lowered = url.strip().lower()
    return (
        lowered.startswith("http://localhost")
        or lowered.startswith("http://127.0.0.1")
        or lowered.startswith("https://localhost")
        or lowered.startswith("https://127.0.0.1")
    )


def _link_footer_markdown(label: str, url: str) -> str:
    base_line = f"🔗 **{label}**：[{url}]({url})"
    if _is_local_url(url):
        return (
            f"{base_line}\n"
            "<font color='grey'>提示：当前为本机地址，如飞书内拦截请复制到电脑浏览器打开；"
            "公网 HTTPS 部署后在 `.env` 配置 `PUBLIC_BASE_URL` 即可全端直跳。</font>"
        )
    return base_line


def _open_url_button(label: str, url: str, *, btn_type: str = "default") -> dict[str, Any]:
    return {
        "tag": "button",
        "text": {"tag": "plain_text", "content": label},
        "type": btn_type,
        "behaviors": [
            {
                "type": "open_url",
                "default_url": url,
                "pc_url": url,
                "ios_url": url,
                "android_url": url,
            }
        ],
    }


def _callback_button(
    label: str,
    value: dict[str, Any],
    *,
    btn_type: str = "default",
) -> dict[str, Any]:
    return {
        "tag": "button",
        "text": {"tag": "plain_text", "content": label},
        "type": btn_type,
        "behaviors": [{"type": "callback", "value": value}],
    }


def build_review_card(
    *,
    report: ReportAdminDetailDTO,
    public_base_url: str,
    changes: list[PublicChangeItem] | None = None,
) -> dict[str, Any]:
    """Build the interactive review card sent to FEISHU_REVIEWER_OPEN_ID."""
    base = public_base_url.rstrip("/")
    review_url = f"{base}/review/{report.id}"

    passed_findings = [f for f in report.findings if f.gate_passed]
    by_persp: dict[str, list[str]] = {}
    for f in passed_findings:
        by_persp.setdefault(f.perspective, []).append(f.statement)

    persp_names = [
        ("POLITICS", "政情"),
        ("MARKET", "行情"),
        ("COMPETITOR", "竞情"),
        ("CUSTOMER", "客情"),
        ("COMPANY", "我情"),
    ]
    highlight_lines: list[str] = []
    for key, zh in persp_names:
        items = by_persp.get(key) or []
        if items:
            highlight_lines.append(f"- **{zh}**（{len(items)} 条）：{items[0][:90]}")
        else:
            highlight_lines.append(f"- **{zh}**：本月未监测到公开重大变化")

    md_parts = []
    if report.summary:
        md_parts.append(f"**核心导读**：{report.summary[:300]}")
    md_parts.append("**五情核心摘录**：\n" + "\n".join(highlight_lines))

    if changes:
        conflict_lines = [
            f"- [{c.conflict_type}] {c.entity_name}：{c.summary[:80]}" for c in changes[:5]
        ]
        md_parts.append("**跨月变化与冲突提醒**：\n" + "\n".join(conflict_lines))
    md_parts.append(_link_footer_markdown("网页审校链接", review_url))

    elements: list[dict[str, Any]] = [
        {"tag": "markdown", "content": "\n\n".join(md_parts)},
        {"tag": "hr"},
        _callback_button(
            "✅ 通过并发布",
            {
                "action": "publish",
                "report_id": report.id,
                "draft_version": report.draft_version,
            },
            btn_type="primary",
        ),
        _open_url_button("✏️ 网页审校 / 微调", review_url, btn_type="default"),
        _callback_button(
            "❌ 暂不发布",
            {
                "action": "reject",
                "report_id": report.id,
                "draft_version": report.draft_version,
            },
            btn_type="danger",
        ),
    ]

    return _base_card(
        title=f"【待审】{report.title}",
        subtitle=f"草稿 v{report.draft_version} · 过审结论 {len(passed_findings)} 条",
        template="orange" if changes else "wathet",
        elements=elements,
    )


def build_published_card(
    *,
    report: ReportAdminDetailDTO,
    public_base_url: str,
) -> dict[str, Any]:
    """In-place updated card after publish (via Feishu button or Web UI)."""
    base = public_base_url.rstrip("/")
    public_url = f"{base}/reports/{report.slug}"
    review_url = f"{base}/review/{report.id}"
    pub_time = (
        report.published_at.strftime("%Y-%m-%d %H:%M UTC")
        if report.published_at
        else "刚刚"
    )
    elements: list[dict[str, Any]] = [
        {
            "tag": "markdown",
            "content": (
                f"报告已正式发布至公开情报站（**v{report.published_version}**，{pub_time}）。\n"
                "纵向时序知识库（Wiki）正在后台增量同步。\n\n"
                + _link_footer_markdown("公开报告链接", public_url)
            ),
        },
        _open_url_button("🌐 查看公开报告", public_url, btn_type="primary"),
        _open_url_button("✏️ 网页订正 / 覆盖发布", review_url, btn_type="default"),
    ]
    return _base_card(
        title=f"【已发布】{report.title}",
        subtitle=f"版本 v{report.published_version} · {report.slug}",
        template="green",
        elements=elements,
    )


def build_rejected_card(
    *,
    report: ReportAdminDetailDTO,
    public_base_url: str,
) -> dict[str, Any]:
    """In-place updated card after rejection."""
    base = public_base_url.rstrip("/")
    review_url = f"{base}/review/{report.id}"
    note_line = f"\n\n**驳回备注**：{report.review_note}" if report.review_note else ""
    elements: list[dict[str, Any]] = [
        {
            "tag": "markdown",
            "content": (
                "该草稿已标记为 **暂不发布**，未向公开站暴露。"
                f"后续可随时在网页修改后重新发布。{note_line}\n\n"
                + _link_footer_markdown("网页修改链接", review_url)
            ),
        },
        _open_url_button("✏️ 前往网页修改草稿", review_url, btn_type="default"),
    ]
    return _base_card(
        title=f"【暂不发布】{report.title}",
        subtitle=f"草稿 v{report.draft_version}",
        template="red",
        elements=elements,
    )


def build_accepted_card(
    *,
    run: RunDetailDTO,
    public_base_url: str,
) -> dict[str, Any]:
    """Confirmation card sent to the user when a SPECIAL research run is dispatched."""
    base = public_base_url.rstrip("/")
    runs_url = f"{base}/admin/runs"
    elements: list[dict[str, Any]] = [
        {
            "tag": "markdown",
            "content": (
                f"**专题标题**：{run.topic}\n"
                f"**研究问题**：{run.question}\n"
                f"**时间窗口**：`{run.window_start}` ~ `{run.window_end}`\n"
                f"**任务编号**：`#{run.id}`（`{run.slug}`）\n\n"
                "五情并行调研引擎已启动，完成后将自动推送审校卡片至指定审核人。\n\n"
                + _link_footer_markdown("任务进度台", runs_url)
            ),
        },
        _open_url_button("📊 查看运行进度", runs_url, btn_type="default"),
    ]
    return _base_card(
        title="✅ 专题五情调研已受理",
        subtitle="九脉 JiuMai · 自动化五情引擎",
        template="turquoise",
        elements=elements,
    )


def build_failure_alert_card(
    *,
    run: RunDetailDTO,
    public_base_url: str,
) -> dict[str, Any]:
    """Failure alert card sent to FEISHU_REVIEWER_OPEN_ID when a run fails."""
    base = public_base_url.rstrip("/")
    runs_url = f"{base}/admin/runs"
    failed_steps = [s for s in run.steps if s.status == "FAILED"]
    step_lines = [
        f"- `{s.step_name}` (`{s.error_category or 'INTERNAL'}`)：{(s.error_summary or '')[:140]}"
        for s in failed_steps
    ] or ["- 未知步骤异常，请在管理后台查看详情"]

    elements: list[dict[str, Any]] = [
        {
            "tag": "markdown",
            "content": (
                f"**任务**：`#{run.id}` {run.topic}\n"
                f"**时间窗口**：`{run.window_start}` ~ `{run.window_end}`\n"
                "**失败步骤归因**：\n"
                + "\n".join(step_lines)
                + "\n\n已阻止残缺报告出稿，可在运维台排查后点击"
                + " **「断点续跑」**（自动跳过已成功步骤）。\n\n"
                + _link_footer_markdown("任务运维台", runs_url)
            ),
        },
        _open_url_button("🔧 打开任务台断点续跑", runs_url, btn_type="primary"),
    ]
    return _base_card(
        title=f"【调研失败告警】{run.topic}",
        subtitle=f"Run #{run.id} · 需排查后断点续跑",
        template="red",
        elements=elements,
    )


def wrap_callback_response(
    *,
    toast_type: str,
    toast_content: str,
    card: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Produce the exact JSON shape required by Feishu `card.action.trigger` callbacks."""
    resp: dict[str, Any] = {
        "toast": {
            "type": toast_type,
            "content": toast_content,
            "i18n": {"zh_cn": toast_content},
        }
    }
    if card is not None:
        resp["card"] = {"type": "raw", "data": card}
    return resp
