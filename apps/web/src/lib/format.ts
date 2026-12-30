export const ENTITY_KIND_META: Record<
  string,
  {
    label: string;
    short: string;
    badgeClass: string;
    dotClass: string;
    barClass: string;
  }
> = {
  POLICY: {
    label: "政策与监管",
    short: "政情",
    badgeClass: "bg-sky-50 text-sky-800 border-sky-200/80",
    dotClass: "bg-sky-600",
    barClass: "bg-sky-600",
  },
  MARKET_TREND: {
    label: "市场与商业化",
    short: "行情",
    badgeClass: "bg-teal-50 text-teal-900 border-teal-200/80",
    dotClass: "bg-teal-700",
    barClass: "bg-teal-700",
  },
  COMPETITOR: {
    label: "核心竞品",
    short: "竞情",
    badgeClass: "bg-emerald-50 text-[#006A4E] border-emerald-200/90",
    dotClass: "bg-[#006B46]",
    barClass: "bg-[#006B46]",
  },
  CLINICAL_ADOPTION: {
    label: "临床与用户",
    short: "客情",
    badgeClass: "bg-amber-50 text-amber-800 border-amber-200/90",
    dotClass: "bg-amber-600",
    barClass: "bg-amber-600",
  },
  SELF_BENCHMARK: {
    label: "华润三九对标",
    short: "我情",
    badgeClass: "bg-[#FFF4EC] text-[#C8520B] border-[#FDD5B6]",
    dotClass: "bg-[#F37021]",
    barClass: "bg-[#F37021]",
  },
  TECH_TRACK: {
    label: "技术与产品赛道",
    short: "赛道",
    badgeClass: "bg-indigo-50 text-indigo-900 border-indigo-200/80",
    dotClass: "bg-indigo-600",
    barClass: "bg-indigo-600",
  },
};

export const PERSPECTIVE_LABELS: Record<string, string> = {
  POLITICS: "政情 · 政策法规",
  MARKET: "行情 · 市场趋势",
  COMPETITOR: "竞情 · 竞品动态",
  CUSTOMER: "客情 · 临床与用户",
  COMPANY: "我情 · 华润三九公开对标",
};

export const CLAIM_STATUS_META: Record<string, { label: string; className: string }> = {
  ACTIVE: {
    label: "现行有效",
    className: "bg-emerald-50 text-[#006A4E] border-emerald-200",
  },
  DRAFT_OPINION: {
    label: "征求意见稿",
    className: "bg-[#FFF4EC] text-[#C8520B] border-[#FDD5B6]",
  },
  SUPERSEDED: {
    label: "已替代",
    className: "bg-slate-100 text-slate-500 border-slate-200",
  },
  DISPUTED: {
    label: "口径争议",
    className: "bg-rose-50 text-rose-800 border-rose-200",
  },
};

export const RUN_STATUS_META: Record<string, { label: string; className: string }> = {
  PENDING: { label: "排队中", className: "bg-slate-100 text-slate-700 border-slate-200" },
  RUNNING: { label: "执行中", className: "bg-sky-50 text-sky-800 border-sky-200" },
  READY_FOR_REVIEW: {
    label: "待审校",
    className: "bg-[#FFF4EC] text-[#C8520B] border-[#FDD5B6]",
  },
  PUBLISHED: {
    label: "已发布",
    className: "bg-emerald-50 text-[#006A4E] border-emerald-200",
  },
  REJECTED: { label: "暂不发布", className: "bg-rose-50 text-rose-800 border-rose-200" },
  FAILED: { label: "执行失败", className: "bg-red-50 text-red-800 border-red-200" },
  DRAFT: { label: "草稿", className: "bg-slate-100 text-slate-700 border-slate-200" },
};

export const WIKI_STATUS_META: Record<string, { label: string; className: string }> = {
  NOT_APPLICABLE: { label: "未编译", className: "bg-slate-100 text-slate-600 border-slate-200" },
  PENDING: { label: "编译中", className: "bg-sky-50 text-sky-800 border-sky-200" },
  SUCCESS: { label: "Wiki 已同步", className: "bg-emerald-50 text-[#006A4E] border-emerald-200" },
  FAILED: { label: "Wiki 失败", className: "bg-red-50 text-red-800 border-red-200" },
};

export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return new Intl.DateTimeFormat("zh-CN", {
    timeZone: "Asia/Shanghai",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  }).format(d);
}

export function formatNumber(n: number | null | undefined): string {
  if (n == null) return "0";
  return new Intl.NumberFormat("zh-CN").format(n);
}

export function formatMetricKey(key: string): string {
  const dict: Record<string, string> = {
    users: "用户数",
    elderly_pct: "老年用户占比(%)",
    night_consult_pct: "夜间咨询占比(%)",
    lower_tier_city_pct: "三线及以下占比(%)",
    real_doctors: "真人医生数",
    hospitals_linked: "链接医院数",
    provincial_health_commissions: "合作省级卫健委",
    provincial_medical_insurance_bureaus: "合作省级医保局",
    model_size_b: "模型参数(B)",
    ai_corrections: "AI修正诊断次数",
    cards_required: "部署算力卡数",
    doctors_served: "服务医生数",
    aux_diagnosis_accuracy_pct: "辅诊准确率(%)",
    patient_issue_feedback_pct_min: "问题回流医生下限(%)",
    patient_issue_feedback_pct_max: "问题回流医生上限(%)",
    xiaoyi_app_users: "晓医App用户",
    districts_covered: "覆盖区县",
    market_share_gain_pct: "国内份额同比提升(pct)",
    hospitals_embedded: "嵌入医院数",
    chart_time_reduction_pct: "病历书写减时(%)",
    paics_sensitivity_before_pct: "PAICS原敏感性(%)",
    paics_sensitivity_after_pct: "PAICS提升后敏感性(%)",
  };
  return dict[key] || key.replace(/_/g, " ");
}

export function slugifyHeading(text: string): string {
  return text
    .trim()
    .toLowerCase()
    .replace(/[^\p{L}\p{N}\u4e00-\u9fa5]+/gu, "-")
    .replace(/^-+|-+$/g, "");
}
