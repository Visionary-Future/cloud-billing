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

"""Unit tests for cloud_billing.common.retry."""

import pytest

from cloud_billing.common.retry import RetryConfig, RetryExhaustedError, retry_call


class _Boom(Exception):
    pass


def _always_retryable(error: BaseException) -> bool:
    return isinstance(error, _Boom)


# ---------------------------------------------------------------------------
# RetryConfig validation
# ---------------------------------------------------------------------------
class TestRetryConfig:
    def test_defaults(self):
        config = RetryConfig()
        assert config.max_retries == 3
        assert config.backoff_seconds == (1.0, 2.0, 4.0)
        assert config.retryable_http_statuses == (500, 502, 503, 504)

    def test_max_retries_must_be_positive(self):
        with pytest.raises(ValueError, match="max_retries"):
            RetryConfig(max_retries=0)

    def test_backoff_must_not_be_empty(self):
        with pytest.raises(ValueError, match="retry_backoff_seconds"):
            RetryConfig(backoff_seconds=())


# ---------------------------------------------------------------------------
# retry_call behavior
# ---------------------------------------------------------------------------
class TestRetryCall:
    def test_success_first_attempt(self):
        result = retry_call(lambda: 42, RetryConfig(), is_retryable=_always_retryable)
        assert result == 42

    def test_retries_then_succeeds(self, monkeypatch):
        sleeps = []
        monkeypatch.setattr("cloud_billing.common.retry.time.sleep", sleeps.append)

        calls = iter([_Boom(), _Boom(), "ok"])

        def operation():
            error = next(calls)
            if isinstance(error, Exception):
                raise error
            return error

        result = retry_call(operation, RetryConfig(), is_retryable=_always_retryable)

        assert result == "ok"
        # Two failures, so two backoff sleeps from the default sequence.
        assert sleeps == [1.0, 2.0]

    def test_backoff_sequence_cycles_from_start(self, monkeypatch):
        """Shorter backoff sequences restart at the beginning, they do not
        hold their last value."""
        sleeps = []
        monkeypatch.setattr("cloud_billing.common.retry.time.sleep", sleeps.append)

        config = RetryConfig(max_retries=4, backoff_seconds=(0.5, 1.5))
        calls = iter([_Boom(), _Boom(), _Boom(), "ok"])

        def operation():
            error = next(calls)
            if isinstance(error, Exception):
                raise error
            return error

        result = retry_call(operation, config, is_retryable=_always_retryable)

        assert result == "ok"
        assert sleeps == [0.5, 1.5, 0.5]

    def test_non_retryable_raises_immediately(self, monkeypatch):
        sleeps = []
        monkeypatch.setattr("cloud_billing.common.retry.time.sleep", sleeps.append)

        def operation():
            raise ValueError("bad input")

        with pytest.raises(ValueError, match="bad input"):
            retry_call(operation, RetryConfig(), is_retryable=_always_retryable)

        assert sleeps == []

    def test_exhaustion_raises_with_last_error_chain(self, monkeypatch):
        monkeypatch.setattr("cloud_billing.common.retry.time.sleep", lambda s: None)

        config = RetryConfig(max_retries=3)

        def operation():
            raise _Boom("still down")

        with pytest.raises(RetryExhaustedError) as exc_info:
            retry_call(operation, config, is_retryable=_always_retryable)

        error = exc_info.value
        assert error.attempts == 3
        assert isinstance(error.last_error, _Boom)
        assert "3 attempts" in str(error)
        # Exception chain keeps the real cause reachable.
        assert isinstance(error.__cause__, _Boom)

    def test_on_retry_receives_attempt_numbers(self, monkeypatch):
        monkeypatch.setattr("cloud_billing.common.retry.time.sleep", lambda s: None)

        attempts = []
        calls = iter([_Boom(), _Boom(), "ok"])

        def operation():
            error = next(calls)
            if isinstance(error, Exception):
                raise error
            return error

        retry_call(
            operation,
            RetryConfig(),
            is_retryable=_always_retryable,
            on_retry=lambda error, attempt, max_retries: attempts.append((attempt, max_retries)),
        )

        assert attempts == [(1, 3), (2, 3)]

    def test_max_retries_one_means_no_retry(self, monkeypatch):
        sleeps = []
        monkeypatch.setattr("cloud_billing.common.retry.time.sleep", sleeps.append)

        config = RetryConfig(max_retries=1)

        def operation():
            raise _Boom("once")

        with pytest.raises(RetryExhaustedError):
            retry_call(operation, config, is_retryable=_always_retryable)

        assert sleeps == []
