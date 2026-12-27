# 九脉（JiuMai）全新独立项目技术架构与分阶段实施计划

## Goal Description

在全新独立目录 `e:\PROJECT\jiumai` 从零构建 **九脉（JiuMai）** —— 面向华润三九视角的**健康 AI 行业五情自动化情报顾问与公开情报站**。

架构坚持 **「轻部署、重纵深」** 原则：
- **彻底告别重型中间件**：只需 **1 个 PostgreSQL**（替代双 Postgres + Temporal + MinIO），本地 `./data/` 目录持久化来源快照与图表裁剪图（抽象 `ArtifactStore` 接口便于未来切 S3）；
- **核心 Agent 能力全栈 Python**：`FastAPI + SQLAlchemy 2.0 (async) + Alembic + APScheduler + PyMuPDF + pdfplumber + BeautifulSoup4 + httpx` 统一承载持久化状态机与断点续跑、ReAct 会议/事件澄清、五情分渠道调研、按需 `deepseek-flash` 看图、双层证据门禁、以及**纵向时序知识库（Longitudinal Health-AI Wiki）与跨月冲突 Lint**；
- **前端 Next.js App Router**：公开可读的健康 AI 情报站（`/`、`/reports/[slug]`、`/timeline`）+ 环境变量单口令保护的极简审校/运维页（`/review/[id]`、`/admin/runs`）；
- **飞书自建应用网关（`@larksuiteoapi/node-sdk` `WSClient`）**：约 150 行无状态 TypeScript 适配层，通过飞书官方长连接收发消息与卡片回调（无需公网域名/HTTPS，规避 Python `lark-oapi#126` 卡片帧丢弃 Bug，严守 3 秒响应红线）。

```mermaid
flowchart TB
    subgraph External["外部渠道与用户"]
        Reader["公开读者浏览器"]
        Reviewer["飞书指定审核人 / 专题发起人"]
        WebSources["公网信源 (卫健委/药监局/医保局/东方财富PDF/巨潮/采购网)"]
        LLMs["DeepSeek (v4-pro 文本 + flash 看图) + Tavily"]
    end

    subgraph JiuMai["e:\PROJECT\jiumai (极简 4 进程 / 1 数据库)"]
        Web["apps/web (Next.js App Router)\n公开站 / /reports/[slug] /timeline\n审校页 /review/[id] /admin/runs"]
        FeishuGW["apps/feishu-gateway (Node TS ~150行)\n@larksuiteoapi/node-sdk WSClient\n收 im.message + card.action (<3s)"]
        API["apps/api (Python FastAPI)\n- APScheduler 月度定时 (每月1日 09:00)\n- ReAct 会议/事件澄清会话\n- 持久化五情引擎 (Checkpoint 断点续跑)\n- SSRF安全抓取 + PyMuPDF/pdfplumber + 按需看图\n- 双层证据门禁 + 纵向时序知识库 & 冲突Lint"]
        PG[("PostgreSQL 16\n运行/步骤/证据/报告/纵向台账/冲突/飞书会话")]
        FS[("./data/artifacts\nPDF原件快照 + 裁剪图表PNG")]
    end

    Reader --> Web
    Web <-->|"REST JSON"| API
    Reviewer <-->|"WebSocket 长连接"| FeishuGW
    FeishuGW <-->|"Internal HTTP + Shared Token"| API
    API <--> PG
    API <--> FS
    API <--> WebSources
    API <--> LLMs
```

---

## User Review Required

> [!IMPORTANT]
> **新工作区说明**
> 本项目将创建在全新独立目录 `e:\PROJECT\jiumai`（全新 `git init` 仓库，与 `e:\PROJECT\five-sight` 完全解耦）。开发前确认：
> 1. 是否由我直接在 `e:\PROJECT\jiumai` 初始化项目（或你先在 IDE 打开 `e:\PROJECT\jiumai` 文件夹再继续）？
> 2. 我不会从 `five-sight` 复制受未声明许可证限制的业务代码，所有模块均按九脉的 Python + Next.js 架构全新编写，仅复用经过我们实测验证的工程设计思路与开源参考模式（`open_deep_research` / `STORM` / `gpt-researcher`）。

---

## Proposed Changes

### 仓库目录结构（`e:\PROJECT\jiumai`）

```text
e:\PROJECT\jiumai/
├── docker-compose.yml              # 仅 postgres + api + web + feishu-gateway（可选本地裸跑）
├── .env.example                    # DeepSeek / Tavily / Feishu / Admin 口令 / Postgres 配置
├── docs/
│   └── PRD.md                      # 从已定稿 PRD 同步归档
├── apps/
│   ├── api/                        # Python 3.12 + uv + FastAPI 核心服务
│   │   ├── pyproject.toml
│   │   ├── Dockerfile
│   │   ├── alembic/                # 数据库迁移
│   │   ├── app/
│   │   │   ├── config.py           # Pydantic Settings 配置校验
│   │   │   ├── db/
│   │   │   │   ├── base.py
│   │   │   │   ├── models.py       # 8 张核心表（运行/步骤/证据/报告/纵向知识/冲突/飞书会话/审计）
│   │   │   │   └── session.py
│   │   │   ├── storage/
│   │   │   │   └── artifact_store.py # 本地文件 SHA-256 内容寻址存储
│   │   │   ├── retrieval/
│   │   │   │   ├── policy.py       # 健康AI五情分渠道策略（政/行/竞/客/我-华润三九）
│   │   │   │   ├── tavily.py       # Tavily 检索客户端（include/exclude domains）
│   │   │   │   ├── safe_fetcher.py # SSRF防穿透 + MIME分级上限 + 防压缩炸弹
│   │   │   │   └── doc_parser.py   # 内置 PyMuPDF + pdfplumber + BS4 + 日期补全 + 图表裁剪
│   │   │   ├── llm/
│   │   │   │   └── deepseek.py     # deepseek-v4-pro 文本JSON + deepseek-flash 按需看图 + 成本埋点
│   │   │   ├── engine/
│   │   │   │   ├── runner.py       # Postgres Checkpoint 持久化状态机与断点续跑
│   │   │   │   ├── clarifier.py    # 会议/事件专题 ReAct 预检索与反问澄清循环（最多1-2轮）
│   │   │   │   ├── researcher.py   # Supervisor规划 + 五情并行Worker + 显式编号引文 + 自修复
│   │   │   │   ├── evidence_gate.py# 确定性门禁（引文/版权/去重）+ 语义审校器
│   │   │   │   └── synthesizer.py  # 报告合成（含跨期变化摘要）
│   │   │   ├── wiki/
│   │   │   │   ├── compiler.py     # 发布后异步增量编译入纵向时序知识库
│   │   │   │   ├── linter.py       # 跨月状态演进（征求意见→生效）与口径冲突检测
│   │   │   │   └── memory.py       # Memory-Aware 调研前纵向记忆加载
│   │   │   ├── feishu/
│   │   │   │   ├── cards.py        # 飞书 Schema 2.0 互动卡片构建（审核/已发布/驳回/告警/受理）
│   │   │   │   └── service.py      # 消息幂等受理、ReAct会话续接、3秒内审批发布事务
│   │   │   ├── scheduler.py        # APScheduler 每月1日 09:00 Asia/Shanghai 定时调度
│   │   │   ├── routers/
│   │   │   │   ├── public.py       # 公开只读接口（已发布报告列表/详情/纵向时间轴）
│   │   │   │   ├── admin.py        # 口令登录会话、审校草稿保存/发布/驳回、断点续跑、手动触发月报
│   │   │   │   └── internal_feishu.py # 供 feishu-gateway 调用的内部签名接口
│   │   │   └── main.py
│   │   └── tests/                  # pytest 全链路离线单测
│   ├── feishu-gateway/             # 极薄 TypeScript 飞书长连接网关
│   │   ├── package.json
│   │   ├── Dockerfile
│   │   └── src/
│   │       ├── index.ts            # @larksuiteoapi/node-sdk WSClient + HTTP 发卡端点
│   │       └── index.test.ts
│   └── web/                        # Next.js App Router 公开情报站 + 审校页
│       ├── package.json
│       ├── Dockerfile
│       └── src/app/
│           ├── page.tsx            # 公开首页：九脉健康 AI 情报站（月报 + 会议专题）
│           ├── reports/[slug]/page.tsx # 公开报告详情页（正文 + 跨月变化 + 可追溯来源）
│           ├── timeline/page.tsx   # 公开纵向演进台账（政策/竞品/临床/华润三九时间轴）
│           ├── login/page.tsx      # 单管理员口令登录
│           ├── review/[id]/page.tsx# 极简审校页（左Markdown编辑 + 右预览 + 证据/图表核对）
│           └── admin/runs/page.tsx # 运行监控、Token成本、手动触发月报、一键断点续跑
```

---

### 核心数据模型（PostgreSQL · 8 张精简高内聚表）

| 表名 | 核心用途与关键字段 |
| --- | --- |
| `research_runs` | 调研主任务：`id`, `run_type (MONTHLY/SPECIAL)`, `slug` (unique), `topic`, `question`, `window_start`, `window_end`, `status`, `idempotency_key` (unique), `feishu_context` (jsonb), `total_input_tokens`, `total_output_tokens`, `estimated_cost_usd` |
| `research_steps` | 断点续跑检查点：`run_id`, `step_name` (unique per run: `PLAN/POLITICS/.../SYNTHESIS`), `status`, `attempt`, `input_hash`, `output_json`, `error_summary`, `latency_ms`, `tokens_json` |
| `evidences` | 可追溯证据：`id`, `run_id`, `perspective`, `source_type (HTML/PDF/PDF_TABLE/PDF_FIGURE)`, `url`, `publisher`, `title`, `published_at`, `source_location`, `quoted_text`, `snapshot_path`, `snapshot_sha256`, `figure_path`, `review_status` |
| `findings` | 五情核心发现：`id`, `run_id`, `perspective`, `statement`, `analysis`, `impact_level`, `confidence`, `evidence_ids`, `gate_passed`, `gate_reason` |
| `reports` | 报告与不可变发布：`id`, `run_id` (unique), `status (DRAFT/READY_FOR_REVIEW/PUBLISHED/REJECTED)`, `draft_markdown`, `draft_version` (乐观锁), `published_markdown`, `published_at`, `review_note`, `feishu_message_id` |
| `knowledge_entities` | 纵向知识实体：`id`, `kind (POLICY/COMPETITOR/CLINICAL_ADOPTION/SELF_BENCHMARK)`, `canonical_name`, `slug`, `summary` |
| `knowledge_claims` | 纵向时序事实：`id`, `entity_id`, `perspective`, `claim_text`, `metric_json`, `valid_from`, `valid_to`, `status (DRAFT_OPINION/ACTIVE/SUPERSEDED/DISPUTED)`, `source_run_id`, `evidence_id`, `superseded_by_id` |
| `knowledge_conflicts` | 跨月冲突台账：`id`, `entity_id`, `claim_a_id`, `claim_b_id`, `conflict_type (POLICY_UPDATE/METRIC_CHANGE/CONTRADICTION)`, `summary`, `resolved` |
| `feishu_sessions` | ReAct 会议/事件澄清会话：`id`, `chat_id`, `user_open_id`, `state (CLARIFYING/DISPATCHED/EXPIRED)`, `turns_json`, `round_count`, `run_id`, `expires_at` |

---

### 分阶段交付节奏（每阶段可独立运行验收 + 语义化 Git Commit）

1. **Milestone 1（Phase A）：后端底座 + 持久化五情调研引擎**
   - 初始化 `e:\PROJECT\jiumai`、`docker-compose.yml`（Postgres）、`apps/api`（`uv` + FastAPI + SQLAlchemy + Alembic 初始迁移）；
   - 实现 `safe_fetcher.py`（SSRF + MIME 分级上限 + 防压缩炸弹）、`doc_parser.py`（PyMuPDF + pdfplumber + BS4 + URL/meta 日期补全 + 图表裁剪）、`deepseek.py`（文本 + 按需看图 + Token/成本埋点）；
   - 实现 `runner.py`（PostgreSQL Checkpoint 状态机与断点续跑）、`researcher.py`（健康 AI 五情分渠道 + 华润三九我情视角 + 显式编号引文 + 带错自修复）、`evidence_gate.py`、`synthesizer.py`；
   - **验收**：离线 pytest 全绿 + 真实跑通 1 次健康 AI 五情调研并验证“人为中断某视角后断点续跑不重跑已成功视角”。

2. **Milestone 2（Phase B）：飞书长连接网关 + ReAct 会议澄清 + 公开站 & 审校页**
   - 实现 `clarifier.py`（ReAct 预检索 + 最多 1~2 轮反问澄清 + “直接开始”快捷指令）；
   - 实现 `apps/feishu-gateway`（`@larksuiteoapi/node-sdk` `WSClient` 收消息与卡片回调 + 3 秒内审校发布响应 + Mock 离线测试）与 `scheduler.py`（APScheduler 每月 1 日 09:00 + 手动触发 CLI/API）；
   - 实现 `apps/web`（Next.js 公开首页 `/`、详情页 `/reports/[slug]`、单口令登录 `/login`、极简 Markdown 审校页 `/review/[id]`、运行监控与断点续跑页 `/admin/runs`）；
   - **验收**：本地完整走通「飞书发会议消息 → ReAct 澄清/受理 → 推送审核卡片 → 网页预览微调或飞书一键通过 → 公开站匿名实时可见」。

3. **Milestone 3（Phase C）：纵向时序知识库 + 跨月冲突 Lint**
   - 实现 `wiki/compiler.py`（发布后异步增量抽取实体与时序事实）、`wiki/linter.py`（检测征求意见稿→正式发布演进、竞品数值更新、多源口径冲突）、`wiki/memory.py`（调研前加载纵向记忆生成增量查询词）；
   - 实现公开页 `/timeline`（健康 AI 纵向演进台账）并在飞书审核卡片与报告页展示跨期变化提示；
   - **验收**：连续跑 2 个跨月时间窗口（如 2025 政策征求意见期 vs 2026 正式落地期），实测验证旧条目自动 `SUPERSEDED`、新旧冲突检出并在 `/timeline` 清晰呈现。

---

## Verification Plan

### Automated Tests
- **后端（`apps/api`）**：`uv run pytest -v` 覆盖 SSRF 安全校验、PDF/HTML 解析与日期提取、PostgreSQL Checkpoint 断点续跑、ReAct 澄清状态机（信息充分直跑 / 信息不足反问 / 达到上限强制开跑）、飞书卡片审批鉴权与幂等发布、纵向知识库状态演进与冲突 Lint。
- **飞书网关（`apps/feishu-gateway`）**：`pnpm test` + `pnpm typecheck` 覆盖消息去重、卡片回调转发与 3 秒超时兜底。
- **前端（`apps/web`）**：`pnpm typecheck` + `pnpm build` + 公私边界检查（未登录访问 `/review/*` 和 `/admin/*` 返回 401/重定向，匿名访问 `/` 只返回 `PUBLISHED` 报告）。

### Manual Verification
1. 使用真实 `DEEPSEEK_API_KEY` + `TAVILY_API_KEY` 手动触发一次上月健康 AI 五情月报，检查 PDF 表格/图表解析、按需看图成本、断电重跑恢复；
2. 填入飞书自建应用 `FEISHU_APP_ID` / `FEISHU_APP_SECRET` / `FEISHU_REVIEWER_OPEN_ID`，实测飞书私聊触发会议专题（含反问与直跑两种路径）→ 接收审核卡片 → 一键通过发布 → 无痕浏览器打开公开网站验收。
