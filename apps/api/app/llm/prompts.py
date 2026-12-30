"""Prompt builders for Plan, Five-Perspective Extraction, Repair, Gate, and Synthesis."""

from __future__ import annotations

import base64
import json
from datetime import date
from typing import Any

from app.db.enums import StepName

PERSPECTIVE_ROLES: dict[str, str] = {
    StepName.POLITICS.value: "政情（国家卫健委/药监局/医保局/医械审评及健康AI监管政策）",
    StepName.MARKET.value: "行情（健康AI投融资、市场规模、商业化模式与券商行业研报）",
    StepName.COMPETITOR.value: "竞情（头部健康AI与药企对手的产品发布、拿证、财报与合作）",
    StepName.CUSTOMER.value: "客情（医院招标采购、临床AI落地反馈、医生与患者支付意愿）",
    StepName.COMPANY.value: (
        "我情（仅限华润三九 000999.SZ 公开年报、巨潮公告、官网新闻与公开报道，"
        "严禁虚构或假设未公开内部数据，围绕健康AI做外部对标分析）"
    ),
}


def build_plan_messages(
    *,
    topic: str,
    question: str,
    window_start: date,
    window_end: date,
    competitors: list[str],
    run_type: str = "MONTHLY",
    wiki_memory: dict | None = None,
) -> list[dict[str, str]]:
    special_directive = (
        "\n【专题模式强约束】：本次为会议/事件【专题深度调研】（非泛泛行业月报）。"
        "政/行/竞/客/我五个视角的聚焦问题与中文检索词必须全部紧扣本专题会议或事件本身"
        "（如大会发布的监管政策、现场行业报告、参展头部厂商发布、临床/医院落地讨论、"
        "以及华润三九与本专题相关的公开动态或可对标切入点），严禁发散为无关的泛行业月报检索词。"
        if run_type == "SPECIAL"
        else ""
    )
    sys_msg = (
        "你是面向华润三九的健康AI五情情报主管。请为政情(POLITICS)、行情(MARKET)、"
        "竞情(COMPETITOR)、客情(CUSTOMER)、我情(COMPANY)五个视角分别规划 2~3 个聚焦问题与 "
        "2~3 条精准中文检索词（每个视角 search_queries 最多 3 条）。"
        "如果提供了历史纵向知识库记忆（wiki_memory），请优先针对处于征求意见稿态（DRAFT_OPINION）的政策、"
        "重点竞品基线变化以及待解冲突（unresolved_conflicts）设计增量追踪问题与检索词。"
        + special_directive
        + '\n仅输出严格JSON：{"topic_summary": str, "perspectives": ['
        '{"perspective": "POLITICS|MARKET|COMPETITOR|CUSTOMER|COMPANY", '
        '"focus_questions": [str], "search_queries": [str]}]}。'
    )
    mem_block = ""
    if wiki_memory and (
        wiki_memory.get("active_entities") or wiki_memory.get("unresolved_conflicts")
    ):
        mem_block = "\n历史纵向知识库记忆（优先追查增量变化与冲突进展）：\n" + json.dumps(
            wiki_memory, ensure_ascii=False
        )
    user_msg = (
        f"主题：{topic}\n问题：{question}\n研究时间窗：{window_start} 至 {window_end}\n"
        f"重点关注竞品：{', '.join(competitors)}\n"
        "注意：COMPANY（我情）仅规划针对华润三九公开披露信息的检索词。" + mem_block
    )
    return [{"role": "system", "content": sys_msg}, {"role": "user", "content": user_msg}]


def build_gap_reflection_messages(
    *,
    perspective: str,
    topic: str,
    window_start: date,
    window_end: date,
    focus_questions: list[str],
    round1_summaries: list[dict],
) -> list[dict[str, str]]:
    role_desc = PERSPECTIVE_ROLES.get(perspective, perspective)
    sys_msg = (
        f"你是健康AI情报质量评审员，正在评估【{role_desc}】第一轮已抓到资料的完整度。\n"
        "请判断现有资料是否已经足以在研究时间窗内回答核心聚焦问题：\n"
        "- 若已有高质量窗口内信源覆盖关键问题，请返回 sufficient=true，不要多余追搜；\n"
        "- 若存在明显信息缺口（如关键政策原文/具体数据缺失、重点竞品遗漏、或首轮多为二手转述），"
        "返回 sufficient=false，给出 1~2 条聚焦且与首轮不重复的精准中文补搜词。\n"
        '仅输出严格JSON：{"sufficient": bool, "missing_aspects": [str], '
        '"follow_up_queries": [str]}。'
    )
    user_payload = {
        "topic": topic,
        "perspective": perspective,
        "window": f"{window_start} ~ {window_end}",
        "focus_questions": focus_questions,
        "round1_docs": round1_summaries,
    }
    return [
        {"role": "system", "content": sys_msg},
        {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
    ]


def build_perspective_messages(
    *,
    perspective: str,
    topic: str,
    window_start: date,
    window_end: date,
    focus_questions: list[str],
    numbered_sources: list[dict],
    run_type: str = "MONTHLY",
) -> list[dict[str, str]]:
    role_desc = PERSPECTIVE_ROLES.get(perspective, perspective)
    special_note = (
        "本次为会议/事件专题调研，请只提取与本专题直接相关"
        "的事实结论，剔除与专题无关的日常杂讯。\n"
        if run_type == "SPECIAL"
        else ""
    )
    company_guard = (
        "【我情主体硬边界】：你只能提取明确涉及【华润三九（000999.SZ）】自身公开动作的事实"
        "（公告、年报、官网、参展、合作、验收等）。严禁把蚂蚁、讯飞、联影、万达信息等其他公司的新闻"
        "塞进我情充数；如果给定资料中没有任何原文直接提及华润三九，请诚实返回空数组 "
        '`{"findings": []}`，绝不要硬凑！\n'
        if perspective == StepName.COMPANY.value
        else ""
    )
    sys_msg = (
        f"你是健康AI情报分析师，当前负责【{role_desc}】。\n"
        + special_note
        + company_guard
        + "必须严格基于给定编号摘录提取事实结论，严禁编造或改写原文。"
        "每条结论必须引用至少一个已提供的 (source_index, excerpt_index) 编号；"
        "若资料中确无符合本视角口径的有效事实，允许返回空列表 `{\"findings\": []}`。\n"
        '仅输出严格JSON：{"findings": [{"statement": str, "analysis": str, '
        '"impact_level": "HIGH|MEDIUM|LOW", "confidence": 0.0~1.0, '
        '"citations": [{"source_index": int, "excerpt_index": int}]}]}。'
    )
    user_payload = {
        "topic": topic,
        "perspective": perspective,
        "window": f"{window_start} ~ {window_end}",
        "focus_questions": focus_questions,
        "sources": numbered_sources,
    }
    return [
        {"role": "system", "content": sys_msg},
        {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
    ]


def build_citation_repair_messages(
    *,
    perspective: str,
    previous_draft: dict,
    error_reason: str,
    numbered_sources: list[dict],
) -> list[dict[str, str]]:
    sys_msg = (
        "你的上一版结论引文编号校验未通过。请仅修正引文编号或删去无依据的条目，"
        "不得编造任何不存在的 source_index / excerpt_index。输出相同JSON格式。"
    )
    user_payload = {
        "perspective": perspective,
        "validation_error": error_reason,
        "previous_draft": previous_draft,
        "valid_sources": numbered_sources,
    }
    return [
        {"role": "system", "content": sys_msg},
        {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
    ]


def build_semantic_gate_messages(
    *,
    window_start: date,
    window_end: date,
    candidates: list[dict],
) -> list[dict[str, str]]:
    sys_msg = (
        "你是独立证据审校员。请逐条核验每条候选结论的原文引文是否真实支撑结论、"
        "是否处于研究时间窗内（标注 date_unknown 的权威源若内容未明显早于窗口可放行）。\n"
        '仅输出严格JSON：{"verdicts": [{"finding_index": int, '
        '"passed": bool, "reason": str}]}。'
    )
    user_payload = {
        "window": f"{window_start} ~ {window_end}",
        "candidates": candidates,
    }
    return [
        {"role": "system", "content": sys_msg},
        {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
    ]


def build_synthesis_messages(
    *,
    topic: str,
    window_start: date,
    window_end: date,
    findings_by_perspective: dict[str, list[dict]],
    no_major_changes_perspectives: list[str],
    numbered_refs: list[dict],
    run_type: str = "MONTHLY",
    wiki_memory: dict | None = None,
) -> list[dict[str, str]]:
    is_special = run_type == "SPECIAL"
    trend_label = "专题维度研判" if is_special else "本月趋势解读"
    trend_desc = (
        "跳出单条会场/事件动态，提炼该维度围绕本专题折射出的核心趋势与战略信号。"
        if is_special
        else "跳出单条消息，提炼本维度本月的演进方向与核心变量。"
    )
    empty_line = (
        "围绕本专题在公开信源中未监测到直接关联的重大披露。"
        if is_special
        else "本月在公开信源中未监测到重大变化。"
    )
    abstract_desc = (
        "不重复罗列单条新闻，而是紧扣本次会议/事件，跨“政/行/竞/客/我”五个维度做高层次抽象提炼"
        "（本事件释放的核心风向、产业拐点、竞争格局变化，以及对华润三九健康AI布局的可落地启示）。"
        if is_special
        else "不重复罗列新闻细节，而是跨“政/行/竞/客/我”五个维度做高层次抽象提炼"
        "（如行业所处周期阶段、底层驱动力与主要矛盾、以及对华润三九中长期战略的本质启示）。"
    )
    sys_msg = (
        "你是华润三九健康AI情报主编。请基于已通过证据门禁的五情结论，严格按以下固定模板"
        "撰写中文 Markdown 报告（不要输出一级标题 `# `，也不要自行编写文末参考文献列表）：\n"
        "1. 依次输出五个二级标题：`## 一、政情`、`## 二、行情`、`## 三、竞情`、"
        "`## 四、客情`、`## 五、我情`。\n"
        "2. 在每个维度内，将同一事件或同一份研报的碎片合并整理为 2~5 条独立情报条目，"
        "每条情报**严格按以下四行格式**输出：\n"
        "### <序号>. <简明信息标题> [编号]\n"
        "- **来源时间**：<YYYY-MM-DD 或 日期未知> ｜ **消息来源**：<来源方名称>\n"
        "- **摘要**：用简单的一段话客观概括该条核心事实与关键数据 [编号]。\n"
        "- **解读**：用一段话剖析该条信息背后的业务含义、影响与对华润三九的启示。\n"
        "3. 每个维度的所有条目结束后，必须紧跟一段本维度的总结：\n"
        f"> **{trend_label}**：{trend_desc}\n"
        "4. 若某维度位于 no_major_changes_perspectives 中（无过审结论），不要虚构条目，"
        f"直接写“{empty_line}”，然后照常给出"
        f"`> **{trend_label}**：...`。\n"
        f"5. 五个维度全部结束后，必须新增二级标题 `## 六、全局抽象分析`：{abstract_desc}\n"
        "6. 正文引用必须使用 `[1]`、`[2]` 标注已给出的参考编号，严禁编造 URL 或超出已过审事实。\n"
        '仅输出严格JSON：{"title": str, "summary": str, "body_markdown": str}。'
    )
    user_payload = {
        "topic": topic,
        "window": f"{window_start} ~ {window_end}",
        "findings_by_perspective": findings_by_perspective,
        "no_major_changes_perspectives": no_major_changes_perspectives,
        "references": numbered_refs,
    }
    if wiki_memory and (
        wiki_memory.get("active_entities") or wiki_memory.get("unresolved_conflicts")
    ):
        user_payload["prior_wiki_memory"] = wiki_memory
    return [
        {"role": "system", "content": sys_msg},
        {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
    ]


def build_figure_vision_messages(
    *,
    image_bytes: bytes,
    doc_title: str,
    page_num: int,
    perspective: str,
    caption_hint: str = "",
    mime_type: str = "image/png",
) -> list[dict[str, Any]]:
    """Build OpenAI-compatible multimodal VLM prompt for deepseek-flash chart/figure reading."""
    b64 = base64.b64encode(image_bytes).decode("ascii")
    role_desc = PERSPECTIVE_ROLES.get(perspective, perspective)
    sys_msg = (
        "你是健康AI行业研报的【多模态图表与扫描页解析专家】。\n"
        "请判断传入图片是否为包含实质行业事实、数据、趋势、架构或政策信息的图表/表格/关键插图：\n"
        "1. 若仅为公司 Logo、纯装饰插画、二维码、水印或空白模糊图，请设 "
        "`is_meaningful_chart = false`，其余字段留空。\n"
        "2. 若为有信息量的图表、数据图、时间轴或扫描正文页，设 `is_meaningful_chart = true`，"
        "严格忠于图中可见文字与数值，输出简明客观的中文摘要（150字以内）及最多 4 条关键数值指标，"
        "严禁猜测图中不存在的数字或结论。\n"
        '仅输出严格JSON：{"is_meaningful_chart": bool, "title": str, '
        '"summary": str, "key_metrics": [str]}。'
    )
    hint_line = f"\n同页文字线索：{caption_hint[:180]}" if caption_hint.strip() else ""
    text_prompt = (
        f"当前分析视角：{role_desc}\n"
        f"来源文档：《{doc_title}》第 {page_num} 页{hint_line}\n"
        "请解析下图中的核心数据与事实："
    )
    return [
        {"role": "system", "content": sys_msg},
        {
            "role": "user",
            "content": [
                {"type": "text", "text": text_prompt},
                {"type": "image_url", "image_url": {"url": f"data:{mime_type};base64,{b64}"}},
            ],
        },
    ]
