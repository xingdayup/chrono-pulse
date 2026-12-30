import Link from "next/link";
import { ArrowUpRight } from "lucide-react";

interface IssueCoverProps {
  slug: string | null;
  issueYear: string;
  issueMonth: string;
  entityCount: number;
  claimCount: number;
  reportCount: number;
}

/**
 * The singular bold visual centerpiece on `/`:
 * An architectural China Resources ("润格" four-fold lattice) monograph cover
 * combining CR Amber-Orange (#F37021) and Sanjiu Deep Botanical Green (#06291D).
 */
export function IssueCoverArtwork({
  slug,
  issueYear,
  issueMonth,
  entityCount,
  claimCount,
  reportCount,
}: IssueCoverProps) {
  const inner = (
    <div className="relative overflow-hidden rounded-[14px] bg-[#06291D] text-white aspect-[4/4.6] sm:aspect-[4/4.3] p-7 sm:p-8 flex flex-col justify-between shadow-[0_24px_60px_-24px_rgba(6,41,29,0.45)] group">
      {/* Sculptural CR Amber-Orange architectural geometry */}
      <svg
        viewBox="0 0 400 440"
        fill="none"
        xmlns="http://www.w3.org/2000/svg"
        className="absolute inset-0 w-full h-full pointer-events-none select-none"
        aria-hidden="true"
      >
        <defs>
          <radialGradient id="crCoverGlow" cx="82%" cy="18%" r="65%">
            <stop offset="0%" stopColor="#F37021" stopOpacity="0.92" />
            <stop offset="52%" stopColor="#D9560B" stopOpacity="0.32" />
            <stop offset="100%" stopColor="#06291D" stopOpacity="0" />
          </radialGradient>
          <linearGradient id="crOrangeBand" x1="160" y1="30" x2="390" y2="270" gradientUnits="userSpaceOnUse">
            <stop offset="0%" stopColor="#FF8D47" />
            <stop offset="55%" stopColor="#F37021" />
            <stop offset="100%" stopColor="#C84B07" />
          </linearGradient>
        </defs>

        <rect width="400" height="440" fill="url(#crCoverGlow)" />

        {/* Architectural four-fold CR diamond lattice motif */}
        <g stroke="#FFFFFF" strokeOpacity="0.14" strokeWidth="1">
          <path d="M250 -20L430 160L250 340L70 160Z" />
          <path d="M250 28L382 160L250 292L118 160Z" />
          <path d="M250 76L334 160L250 244L166 160Z" />
          <line x1="250" y1="-20" x2="250" y2="340" />
          <line x1="70" y1="160" x2="430" y2="160" />
        </g>

        {/* Bold solid CR Orange geometric prism — the unforgettable mark */}
        <path
          d="M250 54L356 160L250 266L144 160Z"
          fill="url(#crOrangeBand)"
          fillOpacity="0.92"
        />
        {/* Inner Sanjiu emerald architectural cutout */}
        <path
          d="M250 106L304 160L250 214L196 160Z"
          fill="#06291D"
          fillOpacity="0.92"
        />
        {/* Delicate pulse waveform threading across the center */}
        <path
          d="M36 160H196L218 160L234 126L254 196L272 142L284 160H364"
          stroke="#FFFFFF"
          strokeOpacity="0.88"
          strokeWidth="1.75"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
        <circle cx="284" cy="160" r="3" fill="#FFD4B5" />
      </svg>

      {/* Subtle paper grain texture */}
      <div className="cr-grain absolute inset-0 pointer-events-none" />

      {/* Top Monograph Masthead */}
      <div className="relative z-10 flex items-start justify-between gap-4">
        <div className="space-y-1">
          <div className="text-[11px] font-medium tracking-[0.22em] text-white/75">
            华润三九视角 · 五情月刊
          </div>
          <div className="font-serif-display text-lg font-semibold tracking-wide text-white">
            九脉情报刊
          </div>
        </div>
        {slug ? (
          <span className="w-8 h-8 rounded-full border border-white/25 bg-white/10 backdrop-blur-sm flex items-center justify-center group-hover:bg-[#F37021] group-hover:border-[#F37021] transition-colors">
            <ArrowUpRight className="w-4 h-4 text-white" />
          </span>
        ) : null}
      </div>

      {/* Bottom Oversized Editorial Issue Folio & Colophon */}
      <div className="relative z-10 space-y-5">
        <div className="flex items-baseline gap-3">
          <span className="font-numeral text-6xl sm:text-7xl font-semibold leading-none tracking-tight text-white tabular-nums">
            {issueMonth}
          </span>
          <div className="space-y-0.5">
            <div className="font-numeral text-xl font-medium text-white/80 tabular-nums leading-none">
              / {issueYear}
            </div>
            <div className="text-[11px] text-emerald-200/75">健康 AI 行业月度观察</div>
          </div>
        </div>

        <div className="pt-4 border-t border-white/15 grid grid-cols-3 gap-4 text-left">
          <div>
            <div className="font-numeral text-2xl font-semibold text-white tabular-nums leading-none">
              {reportCount}
            </div>
            <div className="text-[11px] text-white/60 mt-1">已刊期数</div>
          </div>
          <div>
            <div className="font-numeral text-2xl font-semibold text-[#FFB580] tabular-nums leading-none">
              {entityCount}
            </div>
            <div className="text-[11px] text-white/60 mt-1">追踪实体</div>
          </div>
          <div>
            <div className="font-numeral text-2xl font-semibold text-emerald-300 tabular-nums leading-none">
              {claimCount}
            </div>
            <div className="text-[11px] text-white/60 mt-1">核验断言</div>
          </div>
        </div>
      </div>
    </div>
  );

  if (!slug) return inner;
  return (
    <Link href={`/reports/${slug}`} className="block focus:outline-none focus-visible:ring-2 focus-visible:ring-[#F37021] rounded-[14px]">
      {inner}
    </Link>
  );
}
