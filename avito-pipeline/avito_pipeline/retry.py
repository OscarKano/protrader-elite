"""Small retry helper shared by every network client in the pipeline.

Every external call in this project (Telegram, Yandex Disk, Google Sheets)
goes through here instead of each module inventing its own ad-hoc
try/except loop, so backoff behaviour is consistent and testable in one
place.
"""
from __future__ import annotations

import logging
import time
from typing import Callable, TypeVar

logger = logging.getLogger(__name__)

T = TypeVar("T")


class PermanentError(Exception):
    """Raised by callables passed to `retry()` to signal "do not retry this,
    the input or credentials are wrong" (e.g. HTTP 400/401/404)."""


def retry(
    fn: Callable[[], T],
    *,
    attempts: int = 5,
    base_delay: float = 1.0,
    max_delay: float = 30.0,
    retry_on: tuple[type[Exception], ...] = (Exception,),
    sleep: Callable[[float], None] = time.sleep,
) -> T:
    """Call `fn()` with exponential backoff.

    `retry_on` narrows which exception types are worth retrying (e.g. only
    connection/5xx errors) — anything else, or a `PermanentError`, is
    raised immediately so a bad token fails fast instead of retrying for a
    minute and then failing anyway.
    """
    last_exc: Exception | None = None
    for attempt in range(1, attempts + 1):
        try:
            return fn()
        except PermanentError:
            raise
        except retry_on as exc:  # type: ignore[misc]
            last_exc = exc
            if attempt == attempts:
                break
            delay = min(max_delay, base_delay * (2 ** (attempt - 1)))
            logger.warning(
                "attempt %d/%d failed (%s), retrying in %.1fs",
                attempt, attempts, exc, delay,
            )
            sleep(delay)
    assert last_exc is not None
    raise last_exc
