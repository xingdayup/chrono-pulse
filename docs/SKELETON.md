# 九脉（JiuMai）系统骨架（Coding Skeleton）

> 定位：给编码直接用的骨架，**不是**设计长文。产品口径以 `docs/PRD.md` 为准，里程碑以 `docs/IMPLEMENTATION_PLAN.md` 为准。
> 标记说明：**⚠️待定** = 边界还没定死，编码时先按"默认"实现，并把它做成容易改的形式（配置项或单点函数）。

---

## 1. 模块拆分（进程视图）

| 进程 | 技术 | 端口（开发） | 职责一句话 |
| --- | --- | --- | --- |
| `postgres` | PostgreSQL 16（docker compose） | 55433 | 唯一的状态源 |
| `apps/api` | Python 3.12 · FastAPI · Conda `myenv` | 8000 | 业务全部：调研引擎、审校、设置、调度、飞书业务逻辑 |
| `apps/web` | Next.js App Router（BFF） | 3000 | 公开站 + 后台页；浏览器**只**访问它 |
| `apps/feishu-gateway` | Node 24 TS · `@larksuiteoapi/node-sdk` | 8787 | 唯一持有飞书 SDK 的进程：WS 入站透传 + 出站发卡/改卡 |

硬约束：`apps/api` **只能跑单个 uvicorn worker**（APScheduler 和后台任务都在进程内）。

---

## 2. 目录结构

```text
jiumai/
├── docker-compose.yml            # 开发期只起 postgres（库：jiumai / jiumai_test）
├── .env.example
├── docs/  PRD.md · IMPLEMENTATION_PLAN.md · SKELETON.md
├── apps/
│   ├── api/
│   │   ├── pyproject.toml        # conda run -n myenv pip install -e ".[dev]"
│   │   ├── alembic.ini · alembic/versions/
│   │   ├── app/
│   │   │   ├── main.py           # app 工厂 + lifespan（DB、调度器、启动恢复）
│   │   │   ├── deps.py           # 依赖注入：db session、admin 鉴权、internal token
│   │   │   ├── core/             # config.py(env) · security.py(签名/比较) · errors.py · clock.py
│   │   │   ├── db/               # base.py · enums.py · models.py · session.py
│   │   │   ├── schemas/          # Pydantic DTO：public / admin / internal / llm_io / config
│   │   │   ├── storage/          # artifact_store.py
│   │   │   ├── retrieval/        # policy.py · search_tavily.py · safe_fetcher.py · guards.py
│   │   │   │                     # html_parser.py · pdf_parser.py · figures.py
│   │   │   ├── llm/              # deepseek.py · usage.py · prompts/{clarify,plan,perspective,gate,synthesis}.py
│   │   │   ├── engine/           # runner.py · dag.py · tasks.py(后台任务+启动恢复) · clarifier.py
│   │   │   │   └── steps/        # plan.py · perspective.py · evidence_gate.py · synthesis.py
│   │   │   ├── services/         # run_service · report_service · settings_service · notifier
│   │   │   ├── feishu/           # intake.py · cards.py · gateway_client.py
│   │   │   ├── wiki/             # compiler.py · linter.py · memory.py   （M3）
│   │   │   ├── scheduler.py
│   │   │   └── routers/          # public · admin_auth · admin_reports · admin_runs
│   │   │                         # admin_settings · admin_artifacts · internal_feishu
│   │   └── tests/  unit/ · integration/(连 jiumai_test) · fixtures/{html,pdf,llm}/
│   ├── feishu-gateway/src/       # index.ts · ws.ts · outbound.ts(HTTP) · apiClient.ts · config.ts · *.test.ts
│   └── web/src/
│       ├── middleware.ts         # /review/* /admin/* 无会话 → /login
│       ├── lib/                  # api.ts(server-only fetch) · session.ts(cookie)
│       └── app/
│           ├── page.tsx · reports/[slug]/ · timeline/            # 公开
│           ├── login/ · review/[id]/ · admin/runs/ · admin/settings/   # 受保护
│           └── api/admin/artifacts/[sha]/route.ts               # 受保护图表代理
└── data/artifacts/               # 内容寻址文件（gitignore）
```

---

## 3. 各模块职责（api 内部）

| 模块 | 负责 | 不负责 |
| --- | --- | --- |
| `core/config` | 读 `.env`，校验必填项；**密钥只在这里** | 业务可变配置 |
| `services/settings_service` | `EffectiveConfig = app_settings 覆盖 env 默认`；按 section 乐观锁更新；更新 schedule 后触发重调度 | 存密钥、存审核人 |
| `retrieval/policy` | 五情 → 搜索通道（权威/开放）、域名白/黑名单、权威保底配额 | 发请求 |
| `retrieval/search_tavily` | 调 Tavily，返回 `SearchHit[]` | 抓取正文 |
| `retrieval/safe_fetcher` | SSRF（`is_global` + 每跳重定向校验）、MIME 白名单、分级大小上限、解压后限长 | 解析 |
| `retrieval/guards` | 伪 200 反爬页、无后缀 PDF、词表垃圾页识别 | — |
| `retrieval/html_parser` | trafilatura → Markdown 正文；htmldate → 发布日期 | — |
| `retrieval/pdf_parser` + `figures` | pdfplumber 文本/表格（带页码），pypdfium2 渲染并裁剪图表 PNG → ArtifactStore | 看图 |
| `llm/deepseek` | `complete_json` / `vision_json`，统一记录 token、耗时、成本 | 业务提示词拼装（在 prompts/） |
| `engine/runner` + `dag` | 步骤依赖、并行、checkpoint、续跑、下游失效、失败归因 | 具体步骤逻辑 |
| `engine/steps/*` | 每一步的纯业务逻辑，输入输出可序列化 | 事务管理（交给 runner） |
| `engine/clarifier` | 专题 ReAct：1 轮预检索 + 判断 + 反问 / 开跑 | 发飞书消息（交给 notifier） |
| `engine/tasks` | 进程内后台任务启动；启动时扫描僵尸 Run、补跑未完成的 Wiki 编译 | — |
| `services/report_service` | 草稿保存（乐观锁）、发布、驳回、重编覆盖发布；在同一事务里同步 run 状态并写审计 | 发卡 |
| `services/notifier` | 拼卡片 → 调 gateway 发送 / 更新卡片 | 业务判断 |
| `feishu/intake` | 入站消息去重、白名单、会话路由（续接澄清 / 新建） | — |
| `scheduler` | APScheduler 每月任务；`reschedule()` 供设置页调用 | — |
| `wiki/*`（M3） | 发布后增量编译、冲突检测、调研前记忆加载 | — |

---

## 4. 核心接口

### 4.1 api 对外 HTTP（全部前缀 `/api`）

**公开（匿名，只读 PUBLISHED）**

| 方法 路径 | 返回 |
| --- | --- |
| `GET /public/reports?type=&page=` | `[{slug,title,run_type,window_start,window_end,published_at,summary}]` |
| `GET /public/reports/{slug}` | `{...meta, markdown(=published_markdown), changes[], sources[{url,title,publisher,published_at}]}`（**不含任何 artifact 路径**） |
| `GET /public/timeline?kind=` | M3 |
| `GET /health` | — |

**后台（Bearer 会话 token，由 web 服务端转发）**

| 方法 路径 | 说明 |
| --- | --- |
| `POST /admin/auth/login {password}` → `{token, expires_at}` | web 把 token 写成 HttpOnly cookie |
| `GET /admin/reports/{id}` | 草稿、版本、状态、findings、evidences（含 `figure_sha`） |
| `PUT /admin/reports/{id}/draft {markdown, expected_version}` | 版本不符 → `409` |
| `POST /admin/reports/{id}/publish {expected_version}` | 允许从 READY_FOR_REVIEW / REJECTED / PUBLISHED 发布 |
| `POST /admin/reports/{id}/reject {note, expected_version}` | |
| `GET /admin/runs?status=&page=` · `GET /admin/runs/{id}` | 含 steps、error_category、tokens、cost |
| `POST /admin/runs/monthly {month:"2026-11"}` | 幂等键 `monthly-YYYY-MM`；已存在则返回已有 run |
| `POST /admin/runs/{id}/resume` | 只允许 FAILED |
| `GET /admin/settings` | `EffectiveConfig` + 每个 section 的 version + 密钥"已配置/未配置" |
| `PUT /admin/settings/{section} {value, expected_version}` | 未知字段直接拒绝 |
| `GET /admin/artifacts/{sha256}` | 文件流（只按库里登记过的 sha 查） |

**内部（gateway → api，请求头 `X-Internal-Token`）**

| 方法 路径 | 时限 | 说明 |
| --- | --- | --- |
| `POST /internal/feishu/message` | **快速回 202** | `{event_id,message_id,chat_id,chat_type,sender_open_id,text,mentioned_bot}`；去重后丢给后台跑 clarifier |
| `POST /internal/feishu/card-action` | **≤ 2.5s** | `{event_id,operator_open_id,action:"publish"\|"reject",report_id,draft_version,open_message_id}` → `{toast, card}` |

### 4.2 gateway 出站 HTTP（api → gateway，同一个 token）

| 方法 路径 | 说明 |
| --- | --- |
| `POST /send {receive_id_type:"open_id"\|"chat_id", receive_id, msg_type:"text"\|"interactive", content}` → `{message_id}` | |
| `POST /update-card {message_id, card}` | 网页端发布/驳回后同步改原卡片 |

### 4.3 api 内部关键签名（Python）

```python
# storage
class ArtifactStore:
    def put(self, data: bytes, ext: str) -> ArtifactRef: ...        # sha256 内容寻址
    def path_of(self, sha256: str) -> Path: ...                     # 只接受 64 位 hex

# retrieval
async def search(q: SearchQuery) -> list[SearchHit]: ...
async def safe_fetch(url: str, policy: FetchPolicy) -> FetchedDoc: ...   # 失败抛 FetchError(category)
def parse_html(doc: FetchedDoc) -> ParsedDoc: ...
def parse_pdf(doc: FetchedDoc, store: ArtifactStore) -> ParsedDoc: ...   # 在线程/进程池里跑

# llm
async def complete_json(model: str, messages: list[dict], schema: type[BaseModel]) -> tuple[BaseModel, Usage]: ...
async def vision_json(image: Path, prompt: str, schema: type[BaseModel]) -> tuple[BaseModel, Usage]: ...

# engine
class Step(Protocol):
    name: StepName
    depends_on: tuple[StepName, ...]
    async def run(self, ctx: StepContext) -> StepResult: ...       # 纯逻辑，不自己提交事务

class Runner:
    async def start(self, run_id: int) -> None: ...
    async def resume(self, run_id: int) -> None: ...

# services
class ReportService:
    async def save_draft(self, report_id, markdown, expected_version) -> Report: ...
    async def publish(self, report_id, actor: Actor, expected_version) -> Report: ...
    async def reject(self, report_id, actor: Actor, note, expected_version) -> Report: ...

class SettingsService:
    async def effective(self) -> EffectiveConfig: ...
    async def update(self, section: str, value: dict, expected_version: int) -> EffectiveConfig: ...
```

---

## 5. 关键数据结构

### 5.1 枚举

```text
RunType        MONTHLY | SPECIAL
RunStatus      PENDING | RUNNING | READY_FOR_REVIEW | PUBLISHED | REJECTED | FAILED   (+ CLARIFYING 见 ⚠️1)
StepName       PLAN | POLITICS | MARKET | COMPETITOR | CUSTOMER | COMPANY | EVIDENCE_GATE | SYNTHESIS
StepStatus     PENDING | RUNNING | SUCCESS | FAILED
ReportStatus   DRAFT | READY_FOR_REVIEW | PUBLISHED | REJECTED
ErrorCategory  UPSTREAM_RATE_LIMIT | UPSTREAM_TIMEOUT | SEARCH_EMPTY | FETCH_BLOCKED | FETCH_FAILED
               | PARSE_FAILED | LLM_INVALID_OUTPUT | CITATION_INVALID | GATE_ALL_REJECTED
               | BUDGET_EXCEEDED | INTERRUPTED | INTERNAL
WikiSyncStatus NOT_APPLICABLE | PENDING | SUCCESS | FAILED
SessionState   CLARIFYING | DISPATCHED | EXPIRED
```

### 5.2 表（在 IMPLEMENTATION_PLAN 的 10 张表上补齐编码需要的字段）

| 表 | 编码时必须有的字段 / 约束 |
| --- | --- |
| `research_runs` | `idempotency_key` unique；`slug` unique；`config_snapshot jsonb`；`status`；`window_start/end`；`started_at/finished_at`；`heartbeat_at`；tokens/cost 汇总 |
| `research_steps` | unique(`run_id`,`step_name`)；`status`；`attempt`；`input_hash`；`output_hash`；`output_json`；`error_category`；`error_summary`；`latency_ms`；`tokens_json` |
| `evidences` | `run_id`；`step_name`；`url`；`publisher`；`title`；`published_at`（可空）；`source_location`（页码/表/图）；`quoted_text`；`snapshot_sha`；`figure_sha`（可空） |
| `findings` | `run_id`；`perspective`；`statement`；`analysis`；`impact_level`；`confidence`；`evidence_ids int[]`；`gate_passed`；`gate_reason` |
| `reports` | `run_id` unique；`status`；`title`；`draft_markdown`；`draft_version`；`published_markdown`；`published_version`；`published_at`；`review_note`；`feishu_message_id`；`wiki_sync_status`；`wiki_sync_error` |
| `feishu_sessions` | `chat_id`；`user_open_id`；`state`；`turns_json`；`round_count`；`run_id`；`expires_at` |
| `app_settings` | `key` unique（= section 名）；`value_json`；`version`；`updated_at` |
| `knowledge_*` ×3 | 照 IMPLEMENTATION_PLAN（M3 再建） |
| **`inbound_events`（新增）** | `source`（feishu_message / feishu_card）；`event_key` unique；`received_at`。用于入站去重 |
| **`audit_logs`（新增）** | `actor_type`（admin / feishu）；`actor_id`；`action`；`target_type`；`target_id`；`payload jsonb`；`at` |

> 新增的两张表是为了满足已确认的"消息幂等去重"和"发布/驳回审计"，计划里原本没单列。

### 5.3 `EffectiveConfig`（= `app_settings` 各 section，也是 `config_snapshot` 的格式）

```jsonc
{
  "schedule":  { "enabled": true, "cron": "0 9 1 * *", "timezone": "Asia/Shanghai" },
  "retrieval": {
    "perspectives": { "POLITICS": { "authoritative_domains": ["nhc.gov.cn", "..."] }, "...": {} },
    "exclude_domains": ["..."],
    "competitors": ["讯飞医疗", "..."],
    "max_results_per_query": 8,
    "authoritative_quota": 3
  },
  "llm":       { "text_model": "deepseek-v4-pro", "vision_model": "deepseek-flash", "vision_budget_per_perspective": 2 },
  "clarifier": { "max_rounds": 2, "session_ttl_minutes": 30 },
  "feishu":    { "allowed_open_ids": ["ou_xxx"] }
}
```
只读、**不入库**：各类 API Key、`FEISHU_APP_SECRET`、`DATABASE_URL`、`ADMIN_PASSWORD`、`ADMIN_SESSION_SECRET`、`FEISHU_REVIEWER_OPEN_ID`、`INTERNAL_GATEWAY_TOKEN`。

### 5.4 五情 Worker 的 LLM 输入输出约定（证据门禁的基础）

```jsonc
// 输入：代码给每个来源和摘录编号
{ "sources": [ { "sourceIndex": 0, "url": "...", "title": "...", "publishedAt": "2026-11-12|null",
                 "excerpts": [ { "excerptIndex": 0, "text": "..." } ] } ] }
// 输出：只能引用编号，不能自己写引文
{ "findings": [ { "statement": "...", "analysis": "...", "impact_level": "HIGH|MEDIUM|LOW",
                  "confidence": 0.0, "citations": [ { "sourceIndex": 0, "excerptIndex": 0 } ] } ] }
```
代码按编号回填 `quoted_text` → 生成 `evidences`；编号不存在或缺少引用 → 带错误原因让模型**修 1 次**；还不行 → `CITATION_INVALID`。

### 5.5 步骤依赖与 checkpoint 规则

```text
PLAN ─┬─ POLITICS ───┐
      ├─ MARKET ─────┤
      ├─ COMPETITOR ─┼─ EVIDENCE_GATE ─ SYNTHESIS
      ├─ CUSTOMER ───┤
      └─ COMPANY ────┘
```
- 引文回填 + 1 次自修复在**各视角步骤内部**完成；`EVIDENCE_GATE` 负责跨视角去重、窗口/长度/版权检查和语义审校。
- 每一步成功时：一个事务里写 `output_json / output_hash / evidences / findings / tokens`，并把状态置为 SUCCESS。
- `input_hash = hash(相关配置快照 + 上游 output_hash)`。
- 续跑：SUCCESS 且 `input_hash` 没变 → 跳过；否则先**删掉该步旧的 evidences/findings**，再重跑，并把所有下游重置为 PENDING。
- 五个视角只要有一个最终 FAILED → 整个 Run 进入 FAILED，**不出稿**，并给审核人推失败告警卡。
- 一步内的瞬时错误（限流/超时）先在步骤内部退避重试（默认 2 次），用完才算 FAILED。

---

## 6. 主链路时序

### 6.1 月报：调度 → 出稿 → 推卡

```mermaid
sequenceDiagram
    participant S as Scheduler
    participant RS as RunService
    participant R as Runner
    participant T as Tavily/公网
    participant L as DeepSeek
    participant DB as Postgres
    participant N as Notifier
    participant G as Gateway
    S->>RS: create_monthly(month)
    RS->>DB: insert run（幂等键 + config_snapshot）
    RS->>R: start(run_id)（后台任务）
    R->>L: PLAN
    par 五个视角并行
        R->>T: 搜索 + 安全抓取 + 解析
        R->>L: 抽取 findings（编号引文）+ 按需看图
        R->>DB: 写该步 checkpoint
    end
    R->>L: EVIDENCE_GATE 语义审校
    R->>L: SYNTHESIS
    R->>DB: report = READY_FOR_REVIEW
    R->>N: send_review_card(report)
    N->>G: POST /send（卡片带 report_id + draft_version）
```

### 6.2 飞书卡片一键发布（3 秒红线）

```mermaid
sequenceDiagram
    participant F as 飞书
    participant G as Gateway
    participant A as API
    participant DB as Postgres
    F->>G: card.action.trigger（WS）
    G->>A: POST /internal/feishu/card-action（超时 2.5s）
    A->>A: 校验 operator == REVIEWER
    A->>DB: 事务：锁 report 行，检查状态和版本，写发布字段，同步 run 状态，写审计
    A-->>G: toast + 已发布卡片
    G-->>F: 回调响应
    A->>A: 提交后异步：wiki 编译（M3）
```
- gateway 超时兜底：返回"处理中"提示，api 处理完后通过 `/update-card` 更新卡片。
- 这条同步路径里**不允许**出现任何 LLM 调用或外网请求。

### 6.3 飞书专题：消息 → 澄清 → 开跑

```mermaid
sequenceDiagram
    participant F as 飞书
    participant G as Gateway
    participant A as API
    participant C as Clarifier
    participant N as Notifier
    F->>G: im.message.receive_v1
    G->>A: POST /internal/feishu/message
    A->>A: inbound_events 去重 + 白名单 + 群聊必须@机器人
    A-->>G: 202
    A->>C: 后台：续接或新建 session
    C->>C: 1 轮预检索 + LLM 判断信息是否充分
    alt 信息不足，且 round_count 小于 max_rounds
        C->>N: 发反问（附"直接开始"提示）
    else 信息充分 / 回复直接开始 / 达到轮次上限
        C->>A: 创建 SPECIAL run，session 置为 DISPATCHED
        C->>N: 发受理卡片
    end
```
之后与 6.1 相同。完成后：审核卡片发给审核人；如果发起人不是审核人，再给发起人发一条"已提交审核"。

### 6.4 断点续跑

`POST /admin/runs/{id}/resume` → 只接受 FAILED → `Runner.resume`：按 5.5 的规则跳过 / 重跑 / 失效下游 → 成功后照常推审核卡片。

---

## 7. 权限、隔离和边界

| 主体 | 认证方式 | 能做什么 | 强制点 |
| --- | --- | --- | --- |
| 匿名读者 | 无 | 只能调 `/api/public/*` | 公开查询走单独的 `PublicReportQuery`：写死 `status = PUBLISHED`，只读 `published_markdown`，DTO 白名单字段；为此写专门测试 |
| 管理员（网页） | 口令 → api 签发带过期时间的签名 token → web 写成 HttpOnly + SameSite=Lax cookie → web 服务端以 Bearer 转发 | `/review` `/admin/*` 及对应 API | Next `middleware.ts` 先拦一层 + api `deps.require_admin` 再校验一层 |
| 飞书审核人 | `operator_open_id == env.FEISHU_REVIEWER_OPEN_ID` | 卡片发布 / 驳回 | `card-action` 入口处校验 |
| 飞书发起人 | `sender ∈ allowed_open_ids ∪ {审核人}` | 只能发起专题 | `intake` 校验；拿不到发布接口 |
| gateway ↔ api | `X-Internal-Token`，常量时间比较 | 只能访问 `/internal/*` 和 `/send` `/update-card` | 两边都只监听本机或内网 |

其他边界：
- **文件**：artifact 只能凭库里登记过的 64 位 sha 读取，绝不接受外部传入的路径；图表只走受保护路由，公开 DTO 里没有这些字段。
- **我情**：系统**没有任何内部数据导入入口**；COMPANY 视角的检索域名限定在公开来源，提示词里也写明禁止。
- **抓取**：只走 `safe_fetch`，任何代码都不准直接 `httpx.get(外部 URL)`（可以加一条 lint/测试守住）。
- **CPU 密集型**：PDF 解析放进有并发上限的线程/进程池，不能阻塞事件循环（否则会拖慢 3 秒路径）。
- **密钥**：`PUT /admin/settings` 的 schema 是封闭的，日志要脱敏。

---

## 8. ⚠️ 还没定死的边界（先按"默认"写，留好改动口子）

| # | 问题 | 默认实现 |
| --- | --- | --- |
| 1 | Run 和 Report 的状态有重复（READY_FOR_REVIEW / PUBLISHED / REJECTED 两边都有）；CLARIFYING 应该放在哪 | 以 `reports.status` 为准，由 report_service **在同一事务里**同步 run 状态；Run 等澄清结束才创建，CLARIFYING 只存在于 `feishu_sessions` |
| 2 | 某个视角门禁后一条有效 Finding 都没有（这个月确实没新闻） | **已确认**：若该视角执行无故障且全期至少 1 个视角存在过审 Finding，允许合法通过并在成稿中标注“本月该视角未监测到公开重大变化”；若 5 个视角全空，仍标 `GATE_ALL_REJECTED` → Run FAILED |
| 3 | 卡片发出后，网页上又改过草稿，此时点卡片上的"发布" | 版本不一致就拒绝，toast 提示"请在网页确认发布" |
| 4 | 进程重启时有 RUNNING 状态的 Run | 标记为 FAILED(`INTERRUPTED`) 并推告警，由人工续跑；不自动续跑 |
| 5 | 同时允许几个 Run 并发 | 全局信号量 = 1，后来的排队等 |
| 6 | 专题报告的 slug 规则 | `special-YYYYMMDD-<6位短id>` |
| 7 | 已经存在的月份想强制重跑 | V1 不支持（幂等直接返回已有的 Run）；要重跑只能走 resume |
| 8 | 澄清会话的隔离与过期 | 按 `(chat_id, user_open_id)` 隔离；TTL 30 分钟；澄清中又发新主题 → 旧会话置 EXPIRED 再新建 |
| 9 | 门禁阈值：单条引文长度上限；没有日期的权威文件 | 引文 ≤ 200 字；权威域名且无日期 → 放行但打 `date_unknown` 标记，在审校页展示 |
| 10 | 成本：模型单价放哪里；单个 Run 有没有预算上限 | 单价写在 `llm/usage.py` 常量里；V1 不做硬上限，只记录 |
| 11 | 飞书 WS 模式下卡片回调的响应格式（卡片 JSON 2.0、toast） | **M2 开工第一件事：先花 1 小时做技术验证** |
| 12 | 部署时暴露哪些端口 | 只暴露 web；api 和 gateway 只在内网 |
| 13 | 已发布报告重新发布后，是否重新编译 Wiki（M3） | 按 `(report_id, published_version)` 幂等，重新编译 |
| 14 | 登录防爆破 | 简单的按 IP 内存限速（5 次/分钟） |
| 15 | `knowledge_conflicts.resolved` 由谁关闭（M3） | 先只做自动消解；人工关闭等到 M3 再定 |
