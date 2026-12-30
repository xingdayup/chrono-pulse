"""Wiki compilation, same-entity conflict linting, and Memory-Aware context service."""

from __future__ import annotations

from collections import defaultdict

from app.db.enums import WikiSyncStatus
from app.llm.deepseek import LLMClient
from app.schemas.llm_io import EntityLintOutput, WikiCompileOutput
from app.wiki.prompts import build_entity_lint_messages, build_wiki_compile_messages
from app.wiki.store import (
    IncomingClaimSpec,
    LintAction,
    TimelineEntityView,
    WikiMemoryContext,
    WikiRepository,
    WikiSyncResult,
)


class WikiService:
    """Compiles published reports into the longitudinal Wiki and resolves same-entity changes."""

    def __init__(self, *, repo: WikiRepository, llm: LLMClient) -> None:
        self._repo = repo
        self._llm = llm

    async def sync_report(self, report_id: int) -> WikiSyncResult:
        """Compile & lint a PUBLISHED report into Wiki (idempotent on overwrite republish)."""
        await self._repo.set_wiki_sync_status(report_id, WikiSyncStatus.PENDING.value)
        try:
            snap = await self._repo.get_published_report_snapshot(report_id)
            existing_entities = await self._repo.list_entities()

            entity_by_id = {e.id: e for e in existing_entities}
            entity_by_norm_name: dict[str, int] = {}
            for e in existing_entities:
                entity_by_norm_name[e.canonical_name.strip().lower()] = e.id
                for alias in e.aliases:
                    entity_by_norm_name[alias.strip().lower()] = e.id

            ref_by_num = {a.ref: a for a in snap.ref_anchors}
            ref_payload = [
                {
                    "ref": a.ref,
                    "title": a.title,
                    "publisher": a.publisher or "",
                    "published_at": a.published_at.isoformat() if a.published_at else None,
                    "quoted_text": a.quoted_text[:180],
                }
                for a in snap.ref_anchors
            ]
            existing_payload = [
                {
                    "id": e.id,
                    "kind": e.kind,
                    "canonical_name": e.canonical_name,
                    "aliases": e.aliases,
                }
                for e in existing_entities
            ]

            compile_msgs = build_wiki_compile_messages(
                topic=snap.topic,
                window_start=snap.window_start,
                window_end=snap.window_end,
                published_markdown=snap.published_markdown,
                ref_anchors=ref_payload,
                existing_entities=existing_payload,
            )
            compiled, _ = await self._llm.complete_json(
                snap.text_model, compile_msgs, WikiCompileOutput
            )

            incoming_specs: list[IncomingClaimSpec] = []
            incoming_indices_by_existing_ent: dict[int, list[int]] = defaultdict(list)

            for item in compiled.claims:
                resolved_ent_id: int | None = None
                if item.existing_entity_id and item.existing_entity_id in entity_by_id:
                    resolved_ent_id = item.existing_entity_id
                else:
                    norm_name = item.canonical_name.strip().lower()
                    if norm_name in entity_by_norm_name:
                        resolved_ent_id = entity_by_norm_name[norm_name]
                    else:
                        for alias in item.aliases:
                            hit = entity_by_norm_name.get(alias.strip().lower())
                            if hit is not None:
                                resolved_ent_id = hit
                                break

                # Anchor evidence_id and real-world valid_from date from cited [ref] when available
                ev_id: int | None = None
                anchor_date = None
                for ref_num in item.ref_numbers:
                    anchor = ref_by_num.get(ref_num)
                    if anchor is not None:
                        ev_id = anchor.evidence_id
                        anchor_date = anchor.published_at
                        break

                valid_from = item.valid_from or anchor_date or snap.window_end
                canonical = (
                    entity_by_id[resolved_ent_id].canonical_name
                    if resolved_ent_id is not None
                    else item.canonical_name.strip()
                )
                kind = (
                    entity_by_id[resolved_ent_id].kind
                    if resolved_ent_id is not None
                    else item.entity_kind.value
                )

                spec_idx = len(incoming_specs)
                incoming_specs.append(
                    IncomingClaimSpec(
                        existing_entity_id=resolved_ent_id,
                        entity_kind=kind,
                        canonical_name=canonical,
                        aliases=list(item.aliases),
                        entity_summary=item.entity_summary,
                        perspective=item.perspective,
                        claim_text=item.claim_text.strip(),
                        metric_json=item.metric_json,
                        valid_from=valid_from,
                        status=item.status,
                        evidence_id=ev_id,
                    )
                )
                if resolved_ent_id is not None:
                    incoming_indices_by_existing_ent[resolved_ent_id].append(spec_idx)

            # Same-entity conflict & evolution lint (per entity_id to prevent collateral damage)
            lint_actions: list[LintAction] = []
            for ent_id, new_indices in incoming_indices_by_existing_ent.items():
                prior_claims = await self._repo.list_active_claims_for_entity(
                    ent_id, exclude_run_id=snap.run_id
                )
                if not prior_claims:
                    continue

                ent = entity_by_id[ent_id]
                prior_ids = {c.id for c in prior_claims}
                lint_msgs = build_entity_lint_messages(
                    entity_kind=ent.kind,
                    canonical_name=ent.canonical_name,
                    existing_claims=[
                        {
                            "claim_id": c.id,
                            "status": c.status,
                            "valid_from": c.valid_from.isoformat(),
                            "claim_text": c.claim_text,
                            "metric_json": c.metric_json,
                        }
                        for c in prior_claims
                    ],
                    incoming_claims=[
                        {
                            "new_claim_index": idx,
                            "status": incoming_specs[idx].status,
                            "valid_from": incoming_specs[idx].valid_from.isoformat(),
                            "claim_text": incoming_specs[idx].claim_text,
                            "metric_json": incoming_specs[idx].metric_json,
                        }
                        for idx in new_indices
                    ],
                )
                lint_out, _ = await self._llm.complete_json(
                    snap.fast_model, lint_msgs, EntityLintOutput
                )
                valid_new_set = set(new_indices)
                for rel in lint_out.relations:
                    if (
                        rel.relation == "UNRELATED"
                        or rel.new_claim_index not in valid_new_set
                        or rel.existing_claim_id not in prior_ids
                    ):
                        continue
                    lint_actions.append(
                        LintAction(
                            new_claim_index=rel.new_claim_index,
                            existing_claim_id=rel.existing_claim_id,
                            relation=rel.relation,
                            summary=rel.summary,
                        )
                    )

            return await self._repo.apply_compiled_run(
                report_id=snap.report_id,
                run_id=snap.run_id,
                published_version=snap.published_version,
                incoming_claims=incoming_specs,
                lint_actions=lint_actions,
            )
        except Exception as exc:
            await self._repo.set_wiki_sync_status(
                report_id, WikiSyncStatus.FAILED.value, error=f"{type(exc).__name__}: {exc}"
            )
            raise

    async def get_public_timeline(self, *, kind: str | None = None) -> list[TimelineEntityView]:
        return await self._repo.get_public_timeline(kind=kind)

    async def load_memory_context(self) -> WikiMemoryContext:
        return await self._repo.get_memory_context()

    async def list_admin_conflicts(self, *, resolved: bool | None = None):
        return await self._repo.list_admin_conflicts(resolved=resolved)

    async def resolve_conflict(
        self,
        conflict_id: int,
        *,
        resolution: str,
        note: str,
        actor_id: str,
    ):
        return await self._repo.resolve_conflict(
            conflict_id,
            resolution=resolution,
            note=note,
            actor_id=actor_id,
        )
