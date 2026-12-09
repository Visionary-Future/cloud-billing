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

"""AWS Cloud billing client using Cost Explorer API."""

import logging
import re
from typing import Any, Dict, List, Optional, Sequence

import boto3
from botocore.config import Config as BotoConfig  # type: ignore[import-untyped]
from botocore.exceptions import (  # type: ignore[import-untyped]
    ClientError,
    ConnectionClosedError,
    ConnectTimeoutError,
    EndpointConnectionError,
    ReadTimeoutError,
)

from cloud_billing.common.async_utils import async_call
from cloud_billing.common.models import BillingItem
from cloud_billing.common.retry import (
    DEFAULT_BACKOFF_SECONDS,
    DEFAULT_MAX_RETRIES,
    DEFAULT_RETRYABLE_HTTP_STATUSES,
    RetryConfig,
    RetryExhaustedError,
    retry_call,
)

from .adapter import to_billing_items
from .types import CostAndUsageResponse, ResultByTime

log = logging.getLogger(__name__)

# Retryable AWS error codes beyond 5xx statuses (throttling responses).
RETRYABLE_ERROR_CODES = frozenset(
    {
        "ThrottlingException",
        "RequestLimitExceeded",
        "TooManyRequestsException",
        "LimitExceededException",
    }
)


def _is_retryable(error: BaseException) -> bool:
    """Classify botocore errors for the shared retry loop.

    Network-level exceptions and 5xx/throttling ClientErrors retry;
    auth/parameter errors fail fast. botocore's own retries are disabled
    (max_attempts=1) so this policy is the single source of truth.
    """
    if isinstance(
        error,
        (EndpointConnectionError, ConnectTimeoutError, ReadTimeoutError, ConnectionClosedError),
    ):
        return True
    if isinstance(error, ClientError):
        status = error.response.get("ResponseMetadata", {}).get("HTTPStatusCode")
        if status in DEFAULT_RETRYABLE_HTTP_STATUSES:
            return True
        code = error.response.get("Error", {}).get("Code", "")
        return code in RETRYABLE_ERROR_CODES
    return isinstance(error, (ConnectionError, TimeoutError))


class AWSCloudClient:
    def __init__(
        self,
        access_key_id: str,
        secret_access_key: str,
        region_name: str = "us-east-1",
        connect_timeout: Optional[float] = None,
        read_timeout: Optional[float] = None,
        max_retries: int = DEFAULT_MAX_RETRIES,
        retry_backoff_seconds: Sequence[float] = DEFAULT_BACKOFF_SECONDS,
    ) -> None:
        self.access_key_id = access_key_id
        self.secret_access_key = secret_access_key
        self.region_name = region_name
        self.max_retries = max_retries
        self.retry_backoff_seconds = retry_backoff_seconds
        self._retry_config = RetryConfig(
            max_retries=max_retries,
            backoff_seconds=tuple(retry_backoff_seconds),
            retryable_http_statuses=DEFAULT_RETRYABLE_HTTP_STATUSES,
        )

        # max_attempts=1: botocore's built-in retries are disabled so the
        # shared retry policy is the only retry layer (no doubled delays).
        config_kwargs: Dict[str, Any] = {}
        if connect_timeout is not None:
            config_kwargs["connect_timeout"] = connect_timeout
        if read_timeout is not None:
            config_kwargs["read_timeout"] = read_timeout

        self._session = boto3.Session(
            aws_access_key_id=access_key_id,
            aws_secret_access_key=secret_access_key,
        )
        self._ce_client = self._session.client(
            "ce",
            region_name="us-east-1",
            config=BotoConfig(retries={"max_attempts": 1}, **config_kwargs),
        )

    def get_credentials(self) -> Dict[str, str]:
        return {
            "AccessKeyId": self.access_key_id,
            "SecretAccessKey": self.secret_access_key,
            "RegionName": self.region_name,
        }

    def _validate_time_period(self, start: str, end: str) -> None:
        pattern = r"^\d{4}-\d{2}-\d{2}$"
        if not re.match(pattern, start):
            raise ValueError(f"Invalid start date format: {start}, expected YYYY-MM-DD")
        if not re.match(pattern, end):
            raise ValueError(f"Invalid end date format: {end}, expected YYYY-MM-DD")
        if start >= end:
            raise ValueError(f"start date ({start}) must be before end date ({end})")

    def _has_more_data(self, next_token: Optional[str]) -> bool:
        return bool(next_token and next_token.strip())

    def get_cost_and_usage(
        self,
        time_period: Dict[str, str],
        granularity: str = "MONTHLY",
        metrics: Optional[List[str]] = None,
        group_by: Optional[List[Dict[str, str]]] = None,
        filter_expression: Optional[Dict[str, Any]] = None,
    ) -> List[ResultByTime]:
        """Fetch cost and usage data with automatic pagination.

        Args:
            time_period: {"Start": "YYYY-MM-DD", "End": "YYYY-MM-DD"}
            granularity: "MONTHLY" or "DAILY"
            metrics: Cost metrics, defaults to ["UnblendedCost"]
            group_by: e.g. [{"Type": "DIMENSION", "Key": "SERVICE"}]
            filter_expression: AWS Cost Explorer filter dict

        Returns:
            Merged list of ResultByTime objects (all pages).
        """
        self._validate_time_period(time_period["Start"], time_period["End"])

        params: Dict[str, Any] = {
            "TimePeriod": time_period,
            "Granularity": granularity.upper(),
            "Metrics": metrics or ["UnblendedCost"],
        }
        if group_by:
            params["GroupBy"] = group_by
        if filter_expression:
            params["Filter"] = filter_expression

        results: List[ResultByTime] = []
        next_token: Optional[str] = None

        while True:
            if next_token:
                params["NextPageToken"] = next_token

            raw = self._call_with_retry(params)
            parsed = CostAndUsageResponse.model_validate(raw)
            results.extend(parsed.ResultsByTime)

            if not self._has_more_data(parsed.NextPageToken):
                break
            next_token = parsed.NextPageToken

        return results

    def _call_with_retry(self, params: Dict[str, Any]) -> Dict[str, Any]:
        """Call get_cost_and_usage with transient-failure retry.

        Retryable botocore errors (network failures, 5xx, throttling)
        retry with backoff; after max_retries the last botocore error is
        re-raised so callers see the same exception types as before.
        """
        try:
            return retry_call(
                lambda: self._ce_client.get_cost_and_usage(**params),
                self._retry_config,
                is_retryable=_is_retryable,
                on_retry=self._on_retry,
            )
        except RetryExhaustedError as error:
            raise error.last_error from error

    def _on_retry(self, error: BaseException, attempt: int, max_retries: int) -> None:
        log.warning("Request failed (%s), retry %d/%d", error, attempt, max_retries)

    def get_billing_items(
        self,
        time_period: Dict[str, str],
        granularity: str = "MONTHLY",
        metric: str = "UnblendedCost",
        group_by: Optional[List[Dict[str, str]]] = None,
        filter_expression: Optional[Dict[str, Any]] = None,
    ) -> List[BillingItem]:
        """Fetch cost data converted to the unified :class:`BillingItem` model.

        Arguments mirror :meth:`get_cost_and_usage`; ``metric`` selects which
        cost metric becomes ``BillingItem.amount``.

        Returns:
            One BillingItem per Cost Explorer group (or one per period total
            when not grouped), across all paginated pages.
        """
        results = self.get_cost_and_usage(
            time_period=time_period,
            granularity=granularity,
            metrics=[metric],
            group_by=group_by,
            filter_expression=filter_expression,
        )
        return to_billing_items(
            results,
            group_by=group_by,
            metric=metric,
            granularity=granularity,
        )

    # Async API: each twin runs its sync method in a worker thread.
    get_cost_and_usage_async = async_call(get_cost_and_usage)
    get_billing_items_async = async_call(get_billing_items)
