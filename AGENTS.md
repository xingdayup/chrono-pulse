# Repository Guidelines (JiuMai)

## Authoritative Docs
- Product specification: `docs/PRD.md`
- Architecture & milestone plan: `docs/IMPLEMENTATION_PLAN.md`

## Core Architecture Principles
1. **Keep infrastructure minimal**: 1 PostgreSQL database + `apps/api` (Python 3.12 / FastAPI / uv) + `apps/web` (Next.js App Router) + `apps/feishu-gateway` (thin Node TS `@larksuiteoapi/node-sdk` `WSClient`). No Temporal, no MinIO, no Kafka, no Milvus.
2. **Respect clean licensing**: Build all code from scratch for JiuMai; borrow validated design patterns from MIT/Apache-2.0 references (`open_deep_research`, `STORM`, `gpt-researcher`) without copying incompatible code.
3. **Hard boundaries**:
   - Public routes (`/`, `/reports/[slug]`, `/timeline`) may ONLY read `PUBLISHED` data. Never expose drafts, internal steps, or unapproved findings anonymously.
   - CR Sanjiu ("我情") analysis in public reports must strictly rely on publicly disclosed information (filings, annual reports, public news) — never private internal data.
   - Feishu card callbacks (`card.action.trigger`) must respond within **3 seconds** (only fast transactional status transition + card update synchronously; offload Wiki compilation asynchronously).
   - Never commit `.env`, API keys, or local artifacts under `data/`.
4. **Local toolchain notes (Windows)**:
   - Use LF line endings (`core.autocrlf=input`).
   - Python: use `uv` with Python `>=3.10,<3.14` (avoid 3.14 for PDF/ML package compatibility).
   - Node: Node 24 + `corepack pnpm`.
   - DeepSeek API: `deepseek-v4-pro` is text-only; `deepseek-flash` (`DeepSeek-V4.1-Flash`) supports native vision (`image_url`) with the same `DEEPSEEK_API_KEY`.
   - When testing real external URL fetching locally with SSRF protection enabled, ensure TUN/Fake-IP (`198.18.0.0/15`) mode is disabled so DNS resolves real public IPs.

## Milestone Execution Order
Execute strictly in order with small, semantic Conventional Commits and green tests at every milestone:
1. **Milestone 1**: `apps/api` core models, Alembic migrations, SSRF-safe fetcher, built-in PyMuPDF/pdfplumber parser, DeepSeek text+vision client, durable checkpointed 5-perspective runner, evidence gate & synthesizer.
2. **Milestone 2**: ReAct conference clarifier, `apps/feishu-gateway` (`WSClient`), APScheduler monthly job, `apps/web` public portal + single-password admin review/runs UI.
3. **Milestone 3**: Longitudinal temporal knowledge base (`knowledge_entities`, `knowledge_claims`, `knowledge_conflicts`), post-publish async compiler & conflict linter, Memory-Aware incremental research, `/timeline` public view.
