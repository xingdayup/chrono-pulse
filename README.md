# 九脉（JiuMai）

> 面向 **华润三九** 视角的 **健康 AI 行业五情自动化情报顾问与公开情报站**。

## 核心能力
- **月度定时五情调研（`MONTHLY`）**：每月 1 日 09:00（北京时间）自动调研上个自然月健康 AI 行业的政情、行情、竞情、客情、我情（华润三九公开对标），支持在 `/admin/settings` 在线修改并即时热重调度。
- **飞书会议/事件专题调研（`SPECIAL` + ReAct 澄清）**：在飞书私聊或群内 `@九脉` 指定会议/事件，Agent 轻量预检索并在信息不足时主动反问澄清（最多 1~2 轮，支持回复「直接开始」），随后启动五情专题调研。
- **飞书审核闭环与公开站实时发布**：生成草稿后推送飞书 Card JSON 2.0 互动卡片给指定审核人，支持飞书一键「✅ 通过并发布」（<3s 响应）、「❌ 暂不发布」或进入 `/review/[id]` 微调 Markdown（含覆盖发布）后实时上线公开站并原地同步卡片状态。
- **纵向时序知识库与跨月冲突 Lint**：每期发布后自动增量归档政策/竞品/临床/华润三九纵向台账（`/timeline`），检测征求意见稿→正式发布演进与多源口径冲突，并在覆盖发布时原子回滚重编；为下期提供 Memory-Aware 增量检索。
- **多模态解析与断点续跑**：内置 `pdfplumber + pypdfium2`（PDF 表格/图表裁剪）与 `trafilatura + htmldate`（网页正文与中文日期）全商业友好解析栈 + 巨潮公告直连 + 1 轮缺口反思补搜 + SSRF 安全抓取 + PostgreSQL Checkpoint 断点续跑。

## 本地快速启动（4 个轻量进程）

1. **配置环境变量 & 启动 PostgreSQL 16**
   ```powershell
   copy .env.example .env
   docker compose up -d
   cd apps/api; conda run -n myenv alembic upgrade head
   ```
2. **启动后端 FastAPI（单 worker）**
   > Windows 注意：若 Hyper-V 保留了 `7981–8180` 端口段（`8000` 无法绑定），请改用 `8800` 并同步设置 `API_BASE_URL=http://127.0.0.1:8800`。
   ```powershell
   cd apps/api; conda run -n myenv uvicorn app.main:app --host 127.0.0.1 --port 8800 --workers 1
   ```
3. **启动前端 Next.js App Router（端口 `3000`）**
   ```powershell
   cd apps/web; $env:API_BASE_URL="http://127.0.0.1:8800"; corepack pnpm dev
   ```
4. **启动飞书长连接网关（端口 `8787`，需配置 `.env` 飞书凭证后自动建连）**
   ```powershell
   cd apps/feishu-gateway; $env:API_BASE_URL="http://127.0.0.1:8800"; corepack pnpm start
   ```

## 文档索引
- 产品需求文档：[docs/PRD.md](docs/PRD.md)
- 技术架构与分阶段计划：[docs/IMPLEMENTATION_PLAN.md](docs/IMPLEMENTATION_PLAN.md)
- 系统编码骨架：[docs/SKELETON.md](docs/SKELETON.md)
