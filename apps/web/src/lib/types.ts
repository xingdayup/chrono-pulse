export interface PublicReportSummary {
  slug: string;
  title: string;
  run_type: "MONTHLY" | "SPECIAL" | string;
  window_start: string;
  window_end: string;
  published_at: string | null;
  summary: string | null;
}

export interface PublicSourceItem {
  url: string;
  title: string;
  publisher: string | null;
  published_at: string | null;
  date_unknown: boolean;
}

export interface PublicChangeItem {
  entity_name: string;
  entity_kind: string;
  conflict_type: "POLICY_UPDATE" | "METRIC_CHANGE" | "CONTRADICTION" | string;
  summary: string;
  resolved: boolean;
}

export interface PublicReportDetail extends PublicReportSummary {
  published_version: number;
  markdown: string;
  changes: PublicChangeItem[];
  sources: PublicSourceItem[];
}

export interface TimelineClaim {
  id: number;
  perspective: string;
  claim_text: string;
  metric_json: Record<string, string | number | boolean | null> | null;
  valid_from: string;
  valid_to: string | null;
  status: "ACTIVE" | "DRAFT_OPINION" | "SUPERSEDED" | "DISPUTED" | string;
  superseded_by_id: number | null;
  source_slug: string;
  source_report_title: string;
  evidence_url: string | null;
}

export interface TimelineConflict {
  id: number;
  claim_a_id: number;
  claim_b_id: number;
  conflict_type: string;
  summary: string;
  resolved: boolean;
}

export interface TimelineEntity {
  id: number;
  kind:
    | "POLICY"
    | "MARKET_TREND"
    | "COMPETITOR"
    | "CLINICAL_ADOPTION"
    | "SELF_BENCHMARK"
    | "TECH_TRACK"
    | string;
  canonical_name: string;
  slug: string;
  aliases: string[];
  summary: string;
  claims: TimelineClaim[];
  conflicts: TimelineConflict[];
}

export interface StepDTO {
  step_name: string;
  status: string;
  attempt: number;
  error_category: string | null;
  error_summary: string | null;
  tokens_json: Record<string, unknown> | null;
}

export interface RunSummary {
  id: number;
  run_type: string;
  slug: string;
  topic: string;
  window_start: string;
  window_end: string;
  status: string;
  total_input_tokens: number;
  total_output_tokens: number;
  estimated_cost_usd: string;
  report_id: number | null;
  report_status: string | null;
  wiki_sync_status: string | null;
  started_at: string | null;
  finished_at: string | null;
  created_at: string | null;
}

export interface RunDetail extends RunSummary {
  question: string;
  config_snapshot: Record<string, unknown>;
  steps: StepDTO[];
}

export interface EvidenceAdmin {
  id: number;
  perspective: string;
  source_type: string;
  url: string;
  publisher: string | null;
  title: string;
  published_at: string | null;
  date_unknown: boolean;
  source_location: string | null;
  quoted_text: string;
  snapshot_sha: string | null;
  figure_sha: string | null;
}

export interface FindingAdmin {
  id: number;
  perspective: string;
  statement: string;
  analysis: string;
  impact_level: string;
  confidence: number;
  evidence_ids: number[];
  gate_passed: boolean;
  gate_reason: string | null;
}

export interface ReportAdminDetail {
  id: number;
  run_id: number;
  slug: string;
  status: string;
  title: string;
  summary: string | null;
  draft_markdown: string;
  draft_version: number;
  published_markdown: string | null;
  published_version: number;
  published_at: string | null;
  review_note: string | null;
  wiki_sync_status: string;
  wiki_sync_error: string | null;
  findings: FindingAdmin[];
  evidences: EvidenceAdmin[];
}

export interface TickerConfig {
  code: string;
  name: string;
  column: "szse" | "sse";
}

export interface EffectiveConfig {
  schedule: {
    enabled: boolean;
    cron: string;
    timezone: string;
  };
  retrieval: {
    perspectives: Record<string, { authoritative_domains: string[] }>;
    exclude_domains: string[];
    competitors: string[];
    company_tickers: TickerConfig[];
    competitor_tickers: TickerConfig[];
    cninfo_enabled: boolean;
    max_reflection_rounds: number;
    max_results_per_query: number;
    authoritative_quota: number;
    max_quote_chars: number;
  };
  llm: {
    text_model: string;
    fast_model: string;
    vision_model: string;
    vision_budget_per_perspective: number;
  };
  clarifier: {
    max_rounds: number;
    session_ttl_minutes: number;
  };
  feishu: {
    allowed_open_ids: string[];
  };
}

export interface AdminSettingsResponse {
  config: EffectiveConfig;
  versions: Record<string, number>;
  secrets_status: Record<string, boolean>;
  readonly_env: {
    public_base_url: string;
    deepseek_base_url: string;
    feishu_app_id_configured: boolean;
    feishu_reviewer_configured: boolean;
  };
  scheduler: {
    running: boolean;
    enabled: boolean;
    cron: string;
    timezone: string;
    next_run_time: string | null;
  };
}

export interface AdminConflictClaim {
  id: number;
  perspective: string;
  claim_text: string;
  metric_json: Record<string, string | number | boolean | null> | null;
  valid_from: string;
  valid_to: string | null;
  status: string;
  source_slug: string;
  source_report_id: number | null;
  source_report_title: string;
  evidence_url: string | null;
}

export interface AdminConflict {
  id: number;
  entity_id: number;
  entity_name: string;
  entity_kind: string;
  conflict_type: string;
  summary: string;
  resolved: boolean;
  created_at: string;
  claim_a: AdminConflictClaim;
  claim_b: AdminConflictClaim;
}
