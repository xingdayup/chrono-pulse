<div align="center">

# ChronoPulse

**Multi-Perspective Deep Research Engine · Bi-Temporal Longitudinal Wiki · Feishu HITL Review & Editorial Portal**

**面向垂直行业的五情自动化情报引擎 · 双时间轴纵向演进知识库 · 飞书协同审校与刊物发布站**

*把碎片化的公网行业资讯，沉淀为可溯源、可审计、跨月自动演进的决策级情报资产。仓库内置「健康 AI」赛道参考模板，可通过后台配置快速适配任意垂直行业。*

<p>
  <img alt="Python 3.12" src="https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white" />
  <img alt="FastAPI" src="https://img.shields.io/badge/FastAPI-0.115+-009688?logo=fastapi&logoColor=white" />
  <img alt="Next.js 15" src="https://img.shields.io/badge/Next.js-15%20App%20Router-000000?logo=nextdotjs&logoColor=white" />
  <img alt="PostgreSQL 16" src="https://img.shields.io/badge/PostgreSQL-16-4169E1?logo=postgresql&logoColor=white" />
  <img alt="Node 24" src="https://img.shields.io/badge/Feishu%20Gateway-Node%2024%20TS-339933?logo=nodedotjs&logoColor=white" />
  <img alt="Feishu Card 2.0" src="https://img.shields.io/badge/Feishu-WSClient%20%2B%20Card%202.0-3370FF" />
  <img alt="Zero AGPL Parsers" src="https://img.shields.io/badge/Parsers-MIT%20%2F%20Apache--2.0%20%2F%20BSD-006B46" />
</p>

<p>
  <a href="#界面实拍预览">界面预览</a> ·
  <a href="#为什么需要-chronopulse">核心价值</a> ·
  <a href="#五大核心亮点">五大亮点</a> ·
  <a href="#系统架构与主链路">系统架构</a> ·
  <a href="#门户与控制台全景">功能全景</a> ·
  <a href="#快速部署与启动">Docker & HTTPS 部署</a> ·
  <a href="#测试与工程质量">质量保障</a>
</p>

</div>

---

## 界面实拍预览

> 以下全部为本系统真实运行产出的公开门户界面（内置「健康 AI」赛道参考模板）：

### 刊物首页与五情焦点脉动台（`/`）
<img src="docs/assets/portal-home.png" alt="ChronoPulse 刊物首页与五情焦点脉动台" width="100%" />

### 深度报告阅读页与跨月演进提醒（`/reports/[slug]`）
<img src="docs/assets/report-reader.png" alt="ChronoPulse 报告详情页与跨月演进提醒" width="100%" />

### 六维双时间轴纵向演进台账（`/timeline`）
<img src="docs/assets/timeline-wiki.png" alt="ChronoPulse 六维双时间轴纵向演进台账" width="100%" />

---

## 为什么需要 ChronoPulse

通用 AI 搜索与 Deep Research 工具擅长生成“一次性摘要”，但在真实的行业研究与战略监测流程中往往面临四大断层：**无严格来源门控、容易张冠李戴、跨月调研彼此失忆、无法无缝接入团队审批与发布流**。

**ChronoPulse** 按**生产级行业情报系统**设计，用极简架构（**1 套 PostgreSQL + 3 个轻量服务**）打通「定时/专题采集 → 证据门控 → 飞书审校 → 公开站发布 → 双时间轴知识演进」完整闭环：

| 对比维度 | 通用 AI 调研 / 聊天助手 | ChronoPulse |
| :--- | :--- | :--- |
| **分析框架** | 单一问答，缺少稳定结构与业务锚点 | 固定 **五情结构**（政情 / 行情 / 竞情 / 客情 / 我情），内置焦点主体公开对标硬边界 |
| **事实可信度** | 易产生无源结论、主体错配或过时数据 | **确定性证据门控**：强制核验信源、时间窗与主体归属，允许无重大变化维度诚实留白 |
| **跨月记忆与演进** | 每篇报告各自孤立，无法追踪政策/指标演变 | **双时间轴纵向 Wiki**：自动标记 `SUPERSEDED` 历史替代、同实体冲突 Lint 与人工裁决，并反哺下期增量检索 |
| **人机协同审批** | 复制粘贴发群，改稿与发布割裂 | **飞书长连接 + Card JSON 2.0**：私聊 ReAct 澄清需求、审校卡片 `< 3s` 一键发布、网页与飞书双向同步 |
| **失败恢复与成本** | 中途报错或额度耗尽需整篇重跑 | **步级 PostgreSQL Checkpoint**：细粒度错误归因 + 一键断点续跑，自动跳过已成功阶段 |
| **基础设施复杂度** | 动辄引入 Temporal / Kafka / MinIO / 向量库 | **零冗余单库架构**：仅需 1 个 PostgreSQL 16 + FastAPI + Next.js + 极薄飞书 TS 网关 |

---

## 五大核心亮点

### 1. 五情深度调研引擎 × 确定性证据门控
- **双模式驱动**：支持 **月度自动例行研报（`MONTHLY`）** 与 **飞书会议/事件专题研报（`SPECIAL`）**，并在规划、检索、成稿提示词上针对专题档期深度特化。
- **多源检索与缺口反思**：整合 Tavily 公开检索、**CNINFO 巨潮上市公司公告直连**（月报期自动抓取重点上市标的一手披露）以及 **单视角 1 轮缺口反思补搜**，避免浅层搜索即交卷。
- **硬核证据门控（Evidence Gate）**：每条结论必须绑定经抓取解析的真实公开信源；**「我情 / 焦点主体」维度实施确定性主体校验**，严禁混入无关友商动态或任何内部未公开数据；无重大公开变化时如实留白，杜绝凑数幻觉。

### 2. 双时间轴纵向演进知识库（Bi-Temporal Wiki）
- **六维赛道台账**：每期报告终审发布后异步编译入库，覆盖六大维度——`焦点主体对标`、`政策与监管`、`市场与商业化`、`核心竞品`、`临床与用户`、`技术与产品赛道`。
- **防倒序双时间轴演进**：基于事实发生时间 `valid_from` 与入库时间 `recorded_at` 双轴比对，补录历史专题不会错误覆盖最新事实；同实体指标跃迁（`METRIC_CHANGE`）与政策升级（`POLICY_UPDATE`）自动将早期旧声明标记为 `SUPERSEDED`。
- **冲突 Lint + 人工裁决 + 记忆感知规划**：跨源矛盾（`CONTRADICTION`）自动沉淀至 `/admin/conflicts` 人工裁决并记录审计日志；下一次调研启动时，引擎自动召回已有活跃台账，实现 **Memory-Aware 增量规划**；覆盖发布报告时自动原子回滚并重编该期 Wiki。

### 3. 飞书原生协同闭环（免公网 Webhook 部署）
- **零公网端口接入**：独立的轻量 Node TS 网关通过飞书官方 `@larksuiteoapi/node-sdk` `WSClient` 建立长连接，无需公网域名与 Webhook 回调端口即可对接飞书企业自建应用。
- **克制式 ReAct 专题澄清**：在飞书私聊或群内 `@机器人` 提出会议/事件需求，Agent 先做 1 轮轻量预检索核实事件与真实档期；主题明确直接发车，模糊时最多反问 1~2 轮（随时回复「直接开始」跳过反问、回复「重新开始」切换主题）。
- **Card JSON 2.0 极速审校**：调研完成自动向审核人推送互动卡片，点选「通过并发布」在 **3 秒内完成数据库事务切换与卡片原地刷新**，同时异步触发 Wiki 编译；网页端修订或驳回也会原地同步更新飞书卡片，并通过 `draft_version` 乐观锁防止旧卡片误覆盖。

### 4. 刊物级阅读门户与一站式运维后台
- **现代刊物排版体验**：基于 Next.js 15 App Router 的明净纸感界面，提供 84 秒舒缓实时情报脉动条、六维焦点自动轮播台、报告悬浮章节目录、可追溯编号信源与跨月变更提醒，以及 `/timeline` 全赛道纵向演进台。
- **全流程运维工作台**：内置 `/review/[id]`（Markdown 精修 / 覆写发布 / 手动重编 Wiki）、`/admin/runs`（步级日志与断点续跑）、`/admin/conflicts`（冲突裁决）与 `/admin/settings`（定时 Cron 热重调度、模型/竞品/白名单在线配置）。

### 5. 生产级安全护栏与商业友好依赖栈
- **公私数据物理隔离**：所有公开页面（`/`、`/reports/[slug]`、`/timeline`）与 `/api/public/*` 强制只读 `PUBLISHED` 数据；管理端经由 Next.js BFF 中间件、`HttpOnly` 会话 Cookie 与白名单代理隔离；本地产物下载严格校验数据库登记的 SHA-256。
- **SSRF 与无 AGPL 多模态解析栈**：抓取器内置公网 IP 校验（`is_global`）、反爬与原始 PDF 识别；文档解析完全采用 **MIT / Apache-2.0 / BSD 商业友好栈**（`pdfplumber + pypdfium2 + Pillow + trafilatura + htmldate`），零 AGPL 传染风险；自动对研报内嵌图表与纯图扫描页做高 DPI 裁剪并按视角预算调用 **`deepseek-flash` VLM 读图**，裁剪原图按 SHA-256 存证且严格仅对管理员审校页可见。

---

## 系统架构与主链路

### 系统拓扑

```mermaid
flowchart TB
    subgraph Users["用户与协同入口"]
        PublicUser["公开读者（浏览器）"]
        AdminUser["管理员 / 审校人（Web & 飞书）"]
        FeishuCloud["飞书开放平台（企业自建应用）"]
    end

    subgraph Edge["极薄接入层"]
        WebBFF["apps/web · Next.js 15 公开门户 + Admin BFF (:3000)"]
        FeishuGW["apps/feishu-gateway · Node 24 TS 长连接网关 (:8787)"]
    end

    subgraph Core["核心情报引擎 · apps/api (Python 3.12 / FastAPI 单 Worker :8800)"]
        Scheduler["APScheduler 月度定时调度器（支持热重调度）"]
        Clarifier["ReAct 专题澄清器（预检索 + 1~2 轮反问）"]
        Runner["Durable 5-Perspective Runner（规划 → 五情并行补搜 → 门控 → 成稿）"]
        Wiki["Bi-Temporal Wiki Compiler（6维实体 + 双时间轴替代 + 冲突 Lint）"]
        PortalAPI["Public / Admin / Internal REST APIs"]
    end

    subgraph Infra["极简持久化与外部能力"]
        PG[("PostgreSQL 16（业务 / Checkpoint / 纵向知识台账 / 审计）")]
        FS[("本地产物目录 data/artifacts（PDF / 图表 PNG）")]
        Ext["DeepSeek (V4-Pro / Flash) · Tavily · CNINFO 巨潮"]
    end

    PublicUser --> WebBFF
    AdminUser --> WebBFF
    AdminUser <--> FeishuCloud
    FeishuCloud <-->|"WebSocket 长连接 · im.message / card.action"| FeishuGW

    WebBFF --> PortalAPI
    FeishuGW <-->|"X-Internal-Token"| PortalAPI

    Scheduler --> Runner
    PortalAPI --> Clarifier --> Runner
    PortalAPI --> Wiki
    Runner --> Ext
    Runner --> FS
    Runner --> PG
    Wiki --> PG
    PortalAPI --> PG
```

### 飞书专题调研与 3 秒审核发布时序

```mermaid
sequenceDiagram
    autonumber
    actor Reviewer as 审核人（飞书）
    participant GW as apps/feishu-gateway
    participant API as apps/api (FastAPI)
    participant Engine as Clarifier & Runner
    participant Wiki as Wiki Compiler
    participant PG as PostgreSQL 16

    Reviewer->>GW: 私聊发送会议/事件调研请求
    GW->>API: POST /api/internal/feishu/message (202 Accepted)
    API->>Engine: 1 轮轻量预检索 + ReAct 意图收敛
    alt 主题仍存在歧义
        Engine-->>GW: 返回 1 条聚焦反问（支持「直接开始」）
        GW-->>Reviewer: 飞书文字回复
    else 主题与档期明确
        Engine->>PG: 创建 SPECIAL 任务并写入 config_snapshot
        Engine-->>GW: 推送「专题已受理」Card JSON 2.0
        Engine->>PG: 五情并行调研 + 缺口补搜 + 证据门控 + 成稿（步级 Checkpoint）
        Engine-->>GW: 推送「待审校」Card JSON 2.0（含五情摘录与跨月提醒）
        GW-->>Reviewer: 展示审校卡片
    end

    Reviewer->>GW: 点击卡片「✅ 通过并发布」
    GW->>API: POST /api/internal/feishu/card-action (< 2.5s 超时保护)
    API->>PG: 校验审核人身份 + draft_version 乐观锁 + 原子置 PUBLISHED
    API-->>GW: 同步返回「已发布」Card JSON 2.0（< 3s 完成）
    GW-->>Reviewer: 原地刷新飞书卡片 + 公开站即刻上线
    API-)Wiki: 异步编排双时间轴 Wiki 增量编译与冲突 Lint
    Wiki->>PG: 写入新声明 / 标记旧声明 SUPERSEDED / 记录冲突
```

---

## 门户与控制台全景

| 路由 | 访问边界 | 核心定位与能力 |
| :--- | :--- | :--- |
| `/` | **公开只读** | 刊物首页：最新一期头条、84s 实时情报脉动条、六维焦点自动轮播台、往期月报与专题归档 |
| `/reports/[slug]` | **公开只读** | 深度阅读页：五情 + 全局抽象分析完整报告、悬浮章节目录、跨月变更提示、底部编号化可追溯参考来源 |
| `/timeline` | **公开只读** | 纵向演进台：覆盖 6 大赛道维度的实体卡片与双时间轴演变轨迹（清晰区分 `ACTIVE` 与被替代历史声明） |
| `/login` | 公开登录页 | 单口令管理员认证入口（签发 `HttpOnly` 会话 Cookie，自动跳回目标管理页） |
| `/review/[id]` | **管理员受保护** | 审校工作台：Markdown 编辑与实时预览、证据抽查、发布 / 覆盖发布 / 驳回（同步刷新飞书卡片）、手动重编 Wiki |
| `/admin/runs` | **管理员受保护** | 运维任务台：手动触发月报、查看全量任务步级执行耗时与错误归因、一键 **断点续跑** |
| `/admin/conflicts` | **管理员受保护** | 演进冲突裁决台：检视同实体政策演进/指标变化/多源矛盾，人工裁决保留策略并留痕审计 |
| `/admin/settings` | **管理员受保护** | 系统热配置台：修改月度 Cron 并即时热重调度、调整模型与追踪标的清单、维护飞书发起白名单（乐观锁防覆盖） |

---

## 快速部署与启动

### 方式一：Docker Compose 一键全栈部署（推荐生产 / 演示）

无需在宿主机配置 Python、Conda 或 Node 环境，仅需安装 Docker 与 Docker Compose，4 个容器（`postgres` + `api` + `web` + `feishu-gateway`）自动完成数据库迁移、依赖编排、健康检查与数据持久化：

```bash
# 1. 克隆仓库并准备环境变量（填入 ADMIN_PASSWORD / ADMIN_SESSION_SECRET / DEEPSEEK_API_KEY / TAVILY_API_KEY）
git clone https://github.com/xingdayup/chrono-pulse.git
cd chrono-pulse
cp .env.example .env

# 2. 一键构建并启动全栈 4 服务（自动执行 Alembic 迁移 + 启动后端单 Worker + Next.js standalone + 飞书长连接网关）
docker compose --profile full up -d --build

# 3. 查看服务状态与实时日志
docker compose --profile full ps
docker compose --profile full logs -f api feishu-gateway
```

启动完成后：
- **公开情报站**：`http://localhost:3000`
- **管理后台（审校 / 任务 / 冲突 / 热设置）**：`http://localhost:3000/admin/runs`
- **后端健康检查**：`http://localhost:8800/api/health`
- **飞书长连接网关**：默认运行在 Docker 内部私有网络（不暴露宿主机端口），与后端通过 `INTERNAL_GATEWAY_TOKEN` 鉴权通信。

<details>
<summary><strong>展开查看：公网 HTTPS 部署与飞书卡片全端直跳配置（Caddy / Cloudflare Tunnel）</strong></summary>

飞书移动端与部分桌面端内置浏览器会拦截非加密的 `http://localhost` 链接；将门户部署到公网 HTTPS 后，卡片内的 **「✏️ 网页审校 / 微调」** 与 **「🌐 查看公开报告」** 按钮（`default_url` / `pc_url` / `ios_url` / `android_url` 与正文兜底链接）即可在手机与电脑飞书全端丝滑直跳：

1. **更新 `.env` 公开域名与 Cookie 安全标志**：
   ```env
   PUBLIC_BASE_URL=https://intel.example.com
   COOKIE_SECURE=true
   ```
2. **方案 A：使用仓库自带的 [deploy/Caddyfile](deploy/Caddyfile) 自动申请 Let's Encrypt HTTPS 证书**（推荐有公网服务器时使用，仅反代 `web:3000`，`api` 与 `feishu-gateway` 保持私有隔离）：
   ```bash
   DOMAIN=intel.example.com caddy run --config deploy/Caddyfile
   ```
3. **方案 B：零公网 IP / 内网穿透（Cloudflare Tunnel）**：
   ```bash
   cloudflared tunnel --url http://127.0.0.1:3000
   ```
   将分配的 `https://xxx.trycloudflare.com` 或绑定域名写入 `PUBLIC_BASE_URL` 并重启 `api` 与 `web`：
   ```bash
   docker compose --profile full up -d api web
   ```
4. **持久化数据卷与升级**：
   - PostgreSQL 数据保存在 `jiumai_pgdata`，抓取的 PDF 原件与裁剪图表 PNG 保存在 `jiumai_artifacts`，容器重建不丢数据；
   - 拉取新代码后运行 `docker compose --profile full up -d --build`，`api` 容器入口会自动幂等执行 `alembic upgrade head`；
   - 仅启动数据库（用于本地源码开发）：运行 `docker compose up -d`（不加 `--profile full`）。

</details>

---

### 方式二：本地源码开发启动

#### 前置依赖
- **Docker Desktop**（运行 PostgreSQL 16）
- **Python 3.12**（`>=3.10,<3.14`，建议使用独立 Conda 或虚拟环境）
- **Node.js 24+** 与 `corepack pnpm`
- **API Keys**：`DEEPSEEK_API_KEY`、`TAVILY_API_KEY`（如需启用飞书协同，另备飞书企业自建应用凭证）

#### 1. 配置环境变量并初始化 PostgreSQL 16

```powershell
copy .env.example .env
docker compose up -d

cd apps/api
pip install -e ".[dev]"
alembic upgrade head
```

#### 2. 启动后端核心服务（FastAPI 单 Worker）

> **Windows 端口提示**：若本机开启了 Hyper-V / WSL2，Windows 常会保留 `7981–8180` 端口段导致 `8000` 无法绑定；建议统一绑定 `8800` 并在前端与网关中设置 `API_BASE_URL=http://127.0.0.1:8800`。

```powershell
cd apps/api
uvicorn app.main:app --host 127.0.0.1 --port 8800 --workers 1
```

#### 3. 启动前端门户与管理后台（Next.js 15）

```powershell
cd apps/web
corepack pnpm install
$env:API_BASE_URL="http://127.0.0.1:8800"
corepack pnpm dev
```

#### 4. 启动飞书长连接网关（可选）

```powershell
cd apps/feishu-gateway
corepack pnpm install
corepack pnpm build
$env:API_BASE_URL="http://127.0.0.1:8800"
corepack pnpm start
```

<details>
<summary><strong>展开查看：飞书企业自建应用 3 分钟配置清单</strong></summary>

1. 在 [飞书开放平台](https://open.feishu.cn/) 创建企业自建应用，开启「机器人」能力；
2. 将 `App ID`、`App Secret`、审核人个人 `open_id`（`ou_xxx`）及自定义随机 `INTERNAL_GATEWAY_TOKEN` 填入根目录 `.env`；
3. 启动 `feishu-gateway`（Docker 或源码模式），确认日志输出 `[feishu-gateway] WSClient connected`；
4. 在飞书后台 **事件与回调 → 订阅方式** 选择 **「使用长连接接收事件」**，订阅：
   - 事件：`im.message.receive_v1`（接收消息）
   - 回调：`card.action.trigger`（卡片回传交互）
5. 在 **权限管理** 开通：`im:message`、`im:message:send_as_bot`、`im:message.p2p_msg:readonly`（如需群聊 `@机器人` 再加 `im:message.group_at_msg:readonly`）；
6. 在 **版本管理与发布** 中 **创建版本并发布**，即可直接在飞书私聊机器人发起专题调研。

</details>

<details>
<summary><strong>展开查看：如何适配到你自己的垂直行业 / 企业视角</strong></summary>

本仓库内置了「健康 AI」垂直赛道参考模板，如需迁移至新能源、消费电子、金融科技、SaaS 等任意行业，只需调整以下 4 处：

1. **追踪竞品与日程**：登录 `/admin/settings` 在线修改重点竞品清单、白名单与月度定时 Cron（即时生效，无需改代码）；
2. **五情提示词与领域词汇**：调整 [apps/api/app/llm/prompts.py](apps/api/app/llm/prompts.py) 中的行业背景与维度侧重；
3. **「我情」焦点主体门控**：更新 [apps/api/app/engine/evidence_gate.py](apps/api/app/engine/evidence_gate.py) 中的焦点主体关键词与 [apps/api/app/retrieval/cninfo.py](apps/api/app/retrieval/cninfo.py) 中的证券代码列表；
4. **品牌标题与视觉主题**：修改 [apps/web/src/app/layout.tsx](apps/web/src/app/layout.tsx) 与 [apps/web/src/app/globals.css](apps/web/src/app/globals.css) 中的站点名称与色板变量。

</details>

---

## 目录结构与技术栈

```text
chrono-pulse/
├── apps/
│   ├── api/                        # Python 3.12 / FastAPI 后端核心（含 Dockerfile）
│   │   ├── alembic/                # PostgreSQL 数据库版本迁移脚本
│   │   ├── app/
│   │   │   ├── core/               # 配置加载、时钟、统一异常与错误分类
│   │   │   ├── db/                 # SQLAlchemy 2.0 异步模型与枚举定义
│   │   │   ├── engine/             # 断点续跑 Runner、五情规划、证据门控、成稿与 ReAct 澄清器
│   │   │   ├── feishu/             # Card JSON 2.0 构建器、网关客户端与会话/去重存储
│   │   │   ├── llm/                # DeepSeek 文本/多模态客户端（抗代理直连重试）与提示词
│   │   │   ├── retrieval/          # Tavily 搜索、CNINFO 巨潮直连、SSRF 安全抓取与无 AGPL 解析栈
│   │   │   ├── routers/            # Public / Admin / Internal-Feishu REST 路由
│   │   │   ├── services/           # 门户事务存储、调度器封装与通知服务
│   │   │   └── wiki/               # 双时间轴 Wiki 编译器、同实体冲突 Lint 与记忆召回
│   │   └── tests/                  # 单元测试与真实 PostgreSQL 闭环集成测试
│   ├── web/                        # Next.js 15 App Router 公开情报站 + Admin BFF（含 Dockerfile）
│   │   └── src/
│   │       ├── app/                # 公开门户、登录、审校、任务、冲突裁决、热设置页面与 BFF API
│   │       ├── components/         # 刊物封面艺术、焦点脉动台、目录、工作台组件
│   │       └── middleware.ts       # /review/*、/admin/*、/api/admin/* 鉴权守卫
│   └── feishu-gateway/             # 极薄 Node 24 TypeScript 飞书 WSClient 网关（含 Dockerfile）
├── docs/                           # PRD、架构里程碑计划、编码骨架与产品实拍截图 (assets/)
├── deploy/                         # 生产 HTTPS 反向代理模板（Caddyfile）
├── scripts/                        # PostgreSQL 初始化脚本
└── docker-compose.yml              # PostgreSQL 默认开发编排 + --profile full 全栈编排
```

| 层级 | 核心技术选型 | 选型考量 |
| :--- | :--- | :--- |
| **后端与编排** | Python 3.12 · FastAPI · SQLAlchemy 2.0 Async · APScheduler | 单进程异步高效编排，原生支持 PG 事务 Checkpoint 与热重调度 |
| **大模型与检索** | DeepSeek (`deepseek-v4-pro` / `deepseek-flash`) · Tavily · CNINFO | 推理与多模态看图共用密钥；公开搜索结合巨潮公告直连补齐上市公司一手源 |
| **文档解析** | `pdfplumber` · `pypdfium2` · `trafilatura` · `htmldate` | 全商业友好（MIT / Apache-2.0 / BSD）解析栈，杜绝 AGPL 传染风险 |
| **持久化** | PostgreSQL 16 (`asyncpg` + Alembic) | 单库统一承载关系业务、步级状态机、JSONB 快照与双时间轴知识表 |
| **前端门户** | Next.js 15 App Router · React 19 · Tailwind CSS 4 · TypeScript 5.8 | 服务端渲染保障公开站首屏体验，BFF 代理确保管理员凭证不外泄，支持 standalone 镜像 |
| **飞书接入** | Node.js 24 · TypeScript · `@larksuiteoapi/node-sdk` | 官方 `WSClient` 长连接，零公网暴露，2.5s 回调超时兜底 |

---

## 测试与工程质量

项目在每个里程碑均维持严格的代码规范与自动化验证（含真实 PostgreSQL 事务闭环测试与全栈 Docker 镜像构建验证）：

```powershell
# 1. 后端代码规范检查 + 单元/PostgreSQL 集成测试（50 项测试）
cd apps/api
ruff check app tests
pytest -q

# 2. 飞书网关类型检查与单元测试（5 项测试）
cd apps/feishu-gateway
corepack pnpm typecheck
corepack pnpm test

# 3. 前端类型检查与生产构建验证
cd apps/web
corepack pnpm typecheck
corepack pnpm build

# 4. 全栈 Docker 镜像构建验证
docker compose --profile full build
```

---

## 设计致敬与文档索引

本项目全部代码均从零独立编写，在多视角研究编排、缺口反思检索与双时间轴知识演化等工程模式上借鉴了优秀开源社区的设计思想（如 `open_deep_research`、`STORM`、`gpt-researcher` 及双时间轴知识图谱实践），并严格遵守许可证合规边界。

- **产品需求文档**：[docs/PRD.md](docs/PRD.md)
- **技术架构与里程碑计划**：[docs/IMPLEMENTATION_PLAN.md](docs/IMPLEMENTATION_PLAN.md)
- **系统编码骨架与边界说明**：[docs/SKELETON.md](docs/SKELETON.md)
