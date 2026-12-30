"""Async OpenAI-compatible JSON client for DeepSeek with structured error mapping."""

from __future__ import annotations

import asyncio
import logging
import re
import time
from typing import Any, Protocol, TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from app.core.errors import StepExecutionError
from app.db.enums import ErrorCategory
from app.llm.usage import Usage, estimate_cost_usd

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)

_FENCE_RE = re.compile(r"^\s*```(?:json)?\s*(.*?)\s*```\s*$", re.DOTALL | re.IGNORECASE)


class LLMClient(Protocol):
    async def complete_json(
        self,
        model: str,
        messages: list[dict[str, Any]],
        schema: type[T],
    ) -> tuple[T, Usage]: ...


def _strip_json_fences(raw: str) -> str:
    match = _FENCE_RE.match(raw)
    return match.group(1).strip() if match else raw.strip()


class DeepSeekClient:
    """Thin async DeepSeek chat completions client returning validated Pydantic JSON."""

    def __init__(
        self,
        api_key: str,
        *,
        base_url: str = "https://api.deepseek.com",
        client: httpx.AsyncClient | None = None,
        timeout_s: float = 180.0,
    ) -> None:
        self._api_key = api_key.strip()
        self._base_url = base_url.rstrip("/")
        self._client = client
        self._timeout_s = timeout_s

    async def complete_json(
        self,
        model: str,
        messages: list[dict[str, Any]],
        schema: type[T],
    ) -> tuple[T, Usage]:
        if not self._api_key:
            raise StepExecutionError(
                ErrorCategory.INTERNAL.value,
                "DEEPSEEK_API_KEY is not configured.",
            )

        url = f"{self._base_url}/v1/chat/completions"
        payload = {
            "model": model,
            "messages": messages,
            "temperature": 0.1,
            "response_format": {"type": "json_object"},
        }
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }

        owns_client = self._client is None
        # Domestic DeepSeek API often fails TLS handshake through local HTTP proxies;
        # try direct first for deepseek.com and fall back to system proxy if needed.
        if owns_client:
            is_deepseek_host = "deepseek.com" in self._base_url.lower()
            trust_env_plan: list[bool] = (
                [False, True, False] if is_deepseek_host else [True, False, True]
            )
        else:
            trust_env_plan = [True]

        t0 = time.perf_counter()
        last_exc: Exception | None = None
        body: dict | None = None
        latency_ms = 0

        for idx, use_env_proxy in enumerate(trust_env_plan):
            http = (
                self._client
                if self._client is not None
                else httpx.AsyncClient(timeout=self._timeout_s, trust_env=use_env_proxy)
            )
            try:
                resp = await http.post(url, json=payload, headers=headers)
                latency_ms = int((time.perf_counter() - t0) * 1000)
                if resp.status_code == 429:
                    raise StepExecutionError(
                        ErrorCategory.UPSTREAM_RATE_LIMIT.value,
                        f"DeepSeek rate limited (HTTP 429) on model {model}.",
                    )
                if resp.status_code == 402:
                    raise StepExecutionError(
                        ErrorCategory.BUDGET_EXCEEDED.value,
                        f"DeepSeek balance insufficient (HTTP 402 Payment Required) on {model}.",
                    )
                resp.raise_for_status()
                body = resp.json()
                last_exc = None
                break
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                last_exc = exc
                if idx + 1 < len(trust_env_plan):
                    logger.warning(
                        "DeepSeek transport retry %d/%d on %s (trust_env=%s): %s",
                        idx + 1,
                        len(trust_env_plan),
                        model,
                        use_env_proxy,
                        type(exc).__name__,
                    )
                    await asyncio.sleep(0.4 * (idx + 1))
                    continue
                if isinstance(exc, httpx.TimeoutException):
                    raise StepExecutionError(
                        ErrorCategory.UPSTREAM_TIMEOUT.value,
                        f"DeepSeek request timed out on {model} ({type(exc).__name__}): {exc}",
                    ) from exc
                raise StepExecutionError(
                    ErrorCategory.UPSTREAM_TIMEOUT.value,
                    f"DeepSeek transport error on {model} ({type(exc).__name__}): {exc}",
                ) from exc
            except StepExecutionError:
                raise
            except Exception as exc:
                raise StepExecutionError(
                    ErrorCategory.INTERNAL.value,
                    f"DeepSeek HTTP call failed on {model} ({type(exc).__name__}): {exc}",
                ) from exc
            finally:
                if owns_client:
                    await http.aclose()

        if body is None:
            raise StepExecutionError(
                ErrorCategory.UPSTREAM_TIMEOUT.value,
                f"DeepSeek call did not return a response on {model}: {last_exc}",
            )

        try:
            content = body["choices"][0]["message"]["content"]
            cleaned = _strip_json_fences(content)
            parsed = schema.model_validate_json(cleaned)
        except (KeyError, IndexError, TypeError, ValidationError) as exc:
            raise StepExecutionError(
                ErrorCategory.LLM_INVALID_OUTPUT.value,
                f"DeepSeek returned invalid JSON for {schema.__name__}: {exc}",
            ) from exc

        usage_raw = body.get("usage") or {}
        in_tok = int(usage_raw.get("prompt_tokens") or 0)
        out_tok = int(usage_raw.get("completion_tokens") or 0)
        usage = Usage(
            model=model,
            input_tokens=in_tok,
            output_tokens=out_tok,
            latency_ms=latency_ms,
            estimated_cost_usd=estimate_cost_usd(model, in_tok, out_tok),
        )
        return parsed, usage
