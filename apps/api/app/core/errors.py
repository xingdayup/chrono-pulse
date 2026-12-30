"""Domain error hierarchy."""

from __future__ import annotations


class JiuMaiError(Exception):
    """Base error for JiuMai backend."""


class ConfigError(JiuMaiError):
    """Invalid or missing configuration."""


class NotFoundError(JiuMaiError):
    """Requested resource does not exist."""


class ConflictError(JiuMaiError):
    """State transition or optimistic lock conflict."""


class UnauthorizedError(JiuMaiError):
    """Missing or invalid authentication."""


class ForbiddenError(JiuMaiError):
    """Authenticated actor lacks permission."""


class StepExecutionError(JiuMaiError):
    """Structured failure raised inside a pipeline step for checkpoint attribution."""

    def __init__(self, category: str, summary: str) -> None:
        super().__init__(summary)
        self.category = category
        self.summary = summary
