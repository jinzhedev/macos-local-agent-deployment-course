from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import TypeVar


T = TypeVar("T")


@dataclass(frozen=True)
class RetryPolicy:
    max_attempts: int = 3
    base_delay_seconds: float = 0.2
    retryable: tuple[type[Exception], ...] = (TimeoutError, ConnectionError)
    max_elapsed_seconds: float | None = 30.0


def retry_call(operation: Callable[[], T], policy: RetryPolicy | None = None) -> T:
    selected = policy or RetryPolicy()
    if selected.max_attempts < 1:
        raise ValueError("max_attempts must be at least 1")
    if selected.max_elapsed_seconds is not None and selected.max_elapsed_seconds < 0:
        raise ValueError("max_elapsed_seconds cannot be negative")
    started_at = time.monotonic()
    for attempt in range(1, selected.max_attempts + 1):
        try:
            return operation()
        except selected.retryable:
            if attempt == selected.max_attempts:
                raise
            delay = selected.base_delay_seconds * (2 ** (attempt - 1))
            if (
                selected.max_elapsed_seconds is not None
                and time.monotonic() - started_at + delay >= selected.max_elapsed_seconds
            ):
                raise
            time.sleep(delay)
    raise AssertionError("retry loop ended without returning or raising")
