# Copyright 2025 Visionary Future
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Shared retry policy for provider clients.

Every provider talks to a rate-limited HTTP API; transient failures
(network errors, 5xx) deserve a bounded retry with backoff. The retry
loop lives here once so all providers behave the same way.

Backoff semantics: the backoff sequence is cycled from the beginning
when it runs out of entries (e.g. ``(1.0, 2.0)`` with 4 attempts sleeps
``1.0, 2.0, 1.0``) rather than holding its last value. Tests distinguish
the two behaviors with a multi-element sequence.
"""

import logging
import time
from dataclasses import dataclass
from typing import Any, Callable, Optional, Tuple

log = logging.getLogger(__name__)

DEFAULT_MAX_RETRIES = 3
DEFAULT_BACKOFF_SECONDS: Tuple[float, ...] = (1.0, 2.0, 4.0)
DEFAULT_RETRYABLE_HTTP_STATUSES: Tuple[int, ...] = (500, 502, 503, 504)


class RetryExhaustedError(RuntimeError):
    """Raised by :func:`retry_call` after ``max_retries`` failed attempts."""

    def __init__(self, attempts: int, last_error: BaseException) -> None:
        self.attempts = attempts
        self.last_error = last_error
        super().__init__(f"Operation failed after {attempts} attempts: {last_error}")


@dataclass(frozen=True)
class RetryConfig:
    """Retry policy shared by all provider clients.

    Args:
        max_retries: Total attempts per operation; must be >= 1.
        backoff_seconds: Sleep delays between attempts, cycled from the
            start when there are fewer entries than retries.
        retryable_http_statuses: HTTP statuses worth retrying; providers
            classify their SDK exceptions against this set.
    """

    max_retries: int = DEFAULT_MAX_RETRIES
    backoff_seconds: Tuple[float, ...] = DEFAULT_BACKOFF_SECONDS
    retryable_http_statuses: Tuple[int, ...] = DEFAULT_RETRYABLE_HTTP_STATUSES

    def __post_init__(self) -> None:
        if self.max_retries < 1:
            raise ValueError(f"max_retries must be >= 1, got {self.max_retries}")
        if not self.backoff_seconds:
            raise ValueError("retry_backoff_seconds must not be empty")


def retry_call(
    operation: Callable[[], Any],
    config: RetryConfig,
    *,
    is_retryable: Callable[[BaseException], bool],
    on_retry: Optional[Callable[[BaseException, int, int], None]] = None,
) -> Any:
    """Call ``operation``, retrying transient failures up to ``config.max_retries``.

    Args:
        operation: Zero-argument callable whose result is returned.
        config: Retry policy (attempts, backoff, retryable statuses).
        is_retryable: Classifies a raised exception; ``True`` retries
            (after a backoff sleep), ``False`` re-raises immediately.
        on_retry: Optional callback ``(error, attempt, max_retries)``
            invoked before each retry with the 1-based attempt number.

    Raises:
        RetryExhaustedError: After ``max_retries`` failed attempts,
            chaining the last error via ``__cause__``.
    """
    last_error: Optional[BaseException] = None
    for attempt in range(config.max_retries):
        if attempt:
            backoff = config.backoff_seconds[(attempt - 1) % len(config.backoff_seconds)]
            time.sleep(backoff)
        try:
            return operation()
        except Exception as error:
            if not is_retryable(error):
                raise
            last_error = error
            if on_retry is not None:
                on_retry(error, attempt + 1, config.max_retries)
            else:
                log.warning(
                    "Transient failure %s, retry %d/%d",
                    error,
                    attempt + 1,
                    config.max_retries,
                )
    raise RetryExhaustedError(config.max_retries, last_error) from last_error
