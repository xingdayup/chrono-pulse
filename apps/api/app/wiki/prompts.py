"""Prompts for Wiki compilation (closed-set entity resolution) and same-entity conflict linting."""

from __future__ import annotations

import json
from datetime import date


def build_wiki_compile_messages(
    *,
    topic: str,
    window_start: date,
    window_end: date,
    published_markdown: str,
    ref_anchors: list[dict],
    existing_entities: list[dict],
) -> list[dict[str, str]]:
    sys_msg = (
        "你是健康AI纵向时序知识库（Wiki）编译器。你的任务是从【人工终审发布的报告正文】中，"
        "提取高价值、可跨月追踪的实体与时序事实条目（knowledge_claims）。\n"
        "严格遵循以下规则：\n"
        "1. 唯一事实来源：严格以 `published_markdown` 终审口径为准，严禁编造未出现的内容。\n"
        "2. 六类实体 `entity_kind`：\n"
        "   - `POLICY`：具体政策/法规/指导原则/医保或审评规则（如AI+医疗实施意见、注册原则）\n"
        "   - `MARKET_TREND`：行业行情/投融资/市场规模/支付与商业化演进（付费机制等）\n"
        "   - `COMPETITOR`：具体健康AI或药企/互联网医疗厂商（如讯飞/联影/卫宁/阿里/京东/阿福）\n"
        "   - `CLINICAL_ADOPTION`：医院招标采购/临床循证评价/医生与患者真实采纳反馈\n"
        "   - `SELF_BENCHMARK`：华润三九公开健康AI与数智化布局\n"
        "   - `TECH_TRACK`：跨厂商技术与产品赛道（AI影像/病理/中医大模型/智慧药房/脑机接口）\n"
        "3. 实体归一（闭集优先）：先检查 `existing_entities`（含 aliases 别名），"
        "若命中同一现实实体，必须填写其 `existing_entity_id` 并沿用 `canonical_name`；"
        "只有确属新实体时才设 `existing_entity_id = null`。\n"
        "4. 精确有效时间：`valid_from` 优先取文中明确日期或 `[编号]` 来源的 `published_at`"
        "（YYYY-MM-DD），不要随意用未来日期。\n"
        "5. 状态判定：明确标明“征求意见稿/草案”的政策标 `DRAFT_OPINION`；"
        "其余现行政策/产品/数据标 `ACTIVE`。\n"
        "6. `ref_numbers`：填写正文对应的参考编号列表（如 `[1, 2]`），无编号可为空数组。\n"
        "7. `metric_json`：含关键量化数字（医生数/用户数/准确率等）时结构化写入字典，否则 null。\n"
        "8. `entity_summary`：写该实体的整体一句话定位/核心画像（而非单条零散细碎消息），"
        "同一实体多条断言应给出一致的实体概览。\n"
        '仅输出严格JSON：{"claims": [{"existing_entity_id": int|null, '
        '"entity_kind": "POLICY|MARKET_TREND|COMPETITOR|CLINICAL_ADOPTION'
        '|SELF_BENCHMARK|TECH_TRACK", '
        '"canonical_name": str, "aliases": [str], "entity_summary": str, '
        '"perspective": "POLITICS|MARKET|COMPETITOR|CUSTOMER|COMPANY", '
        '"claim_text": str, "metric_json": dict|null, "valid_from": "YYYY-MM-DD"|null, '
        '"status": "DRAFT_OPINION|ACTIVE", "ref_numbers": [int]}]}。'
    )
    payload = {
        "topic": topic,
        "window": f"{window_start} ~ {window_end}",
        "existing_entities": existing_entities,
        "ref_anchors": ref_anchors,
        "published_markdown": published_markdown,
    }
    return [
        {"role": "system", "content": sys_msg},
        {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
    ]


def build_entity_lint_messages(
    *,
    entity_kind: str,
    canonical_name: str,
    existing_claims: list[dict],
    incoming_claims: list[dict],
) -> list[dict[str, str]]:
    sys_msg = (
        "你是健康AI时序知识库冲突与演进审校器（Lint）。\n"
        "下面给出的 `existing_claims`（历史已入库事实）和 `incoming_claims`（本期新发布事实）"
        "均属于**同一个实体**。请逐对判断它们之间是否存在实质演进或冲突关系：\n"
        "- `POLICY_UPDATE`：同一政策/规则从征求意见稿升级为正式发布、修订或新规替代旧规；\n"
        "- `METRIC_CHANGE`：同一指标在新时间窗口有更新数值（医生数/用户数/规模/进度更新）；\n"
        "- `CONTRADICTION`：同一时间范围或同一口径下存在明显矛盾的数据或相反结论；\n"
        "- `DUPLICATE`：与历史事实高度重复、无实质新增信息；\n"
        "- `UNRELATED`：同一实体的不同侧面（不同产品线或不同指标），互不替代，**不要误伤**。\n"
        '只输出非 `UNRELATED` 的关系；若全部无冲突/替代，返回空列表 `{"relations": []}`。\n'
        '仅输出严格JSON：{"relations": [{"new_claim_index": int, "existing_claim_id": int, '
        '"relation": "POLICY_UPDATE|METRIC_CHANGE|CONTRADICTION|DUPLICATE", "summary": str}]}。'
    )
    payload = {
        "entity": {"kind": entity_kind, "canonical_name": canonical_name},
        "existing_claims": existing_claims,
        "incoming_claims": incoming_claims,
    }
    return [
        {"role": "system", "content": sys_msg},
        {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
    ]
