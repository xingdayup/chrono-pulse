"""Token usage and USD cost estimation constants."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

# USD per 1M tokens (approximate list prices; configurable here)
_MODEL_PRICING_PER_MILLION: dict[str, tuple[Decimal, Decimal]] = {
    "deepseek-v4-pro": (Decimal("0.55"), Decimal("2.19")),
    "deepseek-flash": (Decimal("0.14"), Decimal("0.28")),
    "deepseek-chat": (Decimal("0.27"), Decimal("1.10")),
}
_DEFAULT_PRICING = (Decimal("0.55"), Decimal("2.19"))
_MILLION = Decimal("1000000")


def estimate_cost_usd(model: str, input_tokens: int, output_tokens: int) -> Decimal:
    in_price, out_price = _MODEL_PRICING_PER_MILLION.get(model, _DEFAULT_PRICING)
    cost = (Decimal(input_tokens) * in_price + Decimal(output_tokens) * out_price) / _MILLION
    return cost.quantize(Decimal("0.000001"))


@dataclass(frozen=True, slots=True)
class Usage:
    model: str
    input_tokens: int
    output_tokens: int
    latency_ms: int
    estimated_cost_usd: Decimal

    def to_dict(self) -> dict:
        return {
            "model": self.model,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "latency_ms": self.latency_ms,
            "estimated_cost_usd": str(self.estimated_cost_usd),
        }


def sum_usages(usages: list[Usage]) -> dict:
    total_in = sum(u.input_tokens for u in usages)
    total_out = sum(u.output_tokens for u in usages)
    total_cost = sum((u.estimated_cost_usd for u in usages), Decimal("0"))
    return {
        "input_tokens": total_in,
        "output_tokens": total_out,
        "estimated_cost_usd": str(total_cost.quantize(Decimal("0.000001"))),
        "calls": len(usages),
    }
