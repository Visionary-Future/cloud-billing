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
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional, Sequence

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
from cloud_billing.common.credentials import AWSCredentials
from cloud_billing.common.models import BillingItem, BudgetItem, ResourceTagItem, UsageItem
from cloud_billing.common.utils import to_iso_timestamp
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
        access_key_id: Optional[str] = None,
        secret_access_key: Optional[str] = None,
        region_name: str = "us-east-1",
        connect_timeout: Optional[float] = None,
        read_timeout: Optional[float] = None,
        max_retries: int = DEFAULT_MAX_RETRIES,
        retry_backoff_seconds: Sequence[float] = DEFAULT_BACKOFF_SECONDS,
        *,
        credentials: Optional[AWSCredentials] = None,
    ) -> None:
        """Create an AWS billing client.

        Credentials may be passed positionally (backward compatible) or as a
        single ``credentials=AWSCredentials(...)`` object; see
        docs/authentication.md.
        """
        if credentials is None:
            credentials = AWSCredentials(
                access_key_id=access_key_id, secret_access_key=secret_access_key
            )
        self.credentials = credentials
        self.access_key_id = credentials.access_key_id
        self.secret_access_key = credentials.secret_access_key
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
            aws_access_key_id=self.access_key_id,
            aws_secret_access_key=self.secret_access_key,
        )
        boto_config = BotoConfig(retries={"max_attempts": 1}, **config_kwargs)
        # Cost Explorer and Budgets take their partition from region_name.
        # In the `aws` partition both are global: botocore resolves every
        # region to us-east-1, so passing region_name through changes nothing
        # for global accounts. In `aws-cn` they have dedicated endpoints
        # (ce.cn-northwest-1.amazonaws.com.cn); hard-coding us-east-1 sent
        # China-partition credentials to the global endpoint and failed auth.
        self._ce_client = self._session.client(
            "ce",
            region_name=region_name,
            config=boto_config,
        )
        # CloudWatch and the tagging API are regional.
        self._budgets_client = self._session.client(
            "budgets",
            region_name=region_name,
            config=boto_config,
        )
        self._cloudwatch_client = self._session.client(
            "cloudwatch",
            region_name=region_name,
            config=boto_config,
        )
        self._tagging_client = self._session.client(
            "resourcegroupstaggingapi",
            region_name=region_name,
            config=boto_config,
        )

    def get_credentials(self) -> Dict[str, str]:
        return {
            "AccessKeyId": self.access_key_id,
            "SecretAccessKey": self.secret_access_key,
            "RegionName": self.region_name,
        }

    @classmethod
    def from_env(
        cls,
        region_name: str = "us-east-1",
        connect_timeout: Optional[float] = None,
        read_timeout: Optional[float] = None,
        max_retries: int = DEFAULT_MAX_RETRIES,
        retry_backoff_seconds: Sequence[float] = DEFAULT_BACKOFF_SECONDS,
    ) -> "AWSCloudClient":
        """Create a client from AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY."""
        return cls(
            region_name=region_name,
            connect_timeout=connect_timeout,
            read_timeout=read_timeout,
            max_retries=max_retries,
            retry_backoff_seconds=retry_backoff_seconds,
            credentials=AWSCredentials.from_env(),
        )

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
        """Call get_cost_and_usage with transient-failure retry."""
        return self._retry(lambda: self._ce_client.get_cost_and_usage(**params))

    def _retry(self, operation: Callable[[], Any]) -> Any:
        """Run a boto3 operation with the shared retry policy.

        Retryable botocore errors (network failures, 5xx, throttling)
        retry with backoff; after max_retries the last botocore error is
        re-raised so callers see the same exception types as before.
        """
        try:
            return retry_call(
                operation,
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


    def fetch_budgets(self, account_id: str) -> List[BudgetItem]:
        """Fetch AWS Budgets normalized to the provider-neutral BudgetItem.

        Pulls the ``budgets.describe_budgets`` API with automatic
        pagination. Only pulls — comparing actual spend against the budget
        limit is the caller's business.

        Args:
            account_id: AWS account ID that owns the budgets.

        Returns:
            List of normalized BudgetItem objects.
        """
        result: List[BudgetItem] = []
        next_token: Optional[str] = None

        while True:
            params: Dict[str, Any] = {"AccountId": account_id}
            if next_token:
                params["NextToken"] = next_token

            raw = self._retry(lambda: self._budgets_client.describe_budgets(**params))
            for budget in raw.get("Budgets", []):
                limit = (budget.get("BudgetLimit") or {}).get("Amount")
                spend = budget.get("CalculatedSpend") or {}
                actual = (spend.get("ActualSpend") or {}).get("Amount")
                forecast = (spend.get("ForecastedSpend") or {}).get("Amount")
                currency = (spend.get("ActualSpend") or {}).get("Unit") or (
                    budget.get("BudgetLimit") or {}
                ).get("Unit")
                period = budget.get("TimePeriod") or {}
                result.append(
                    BudgetItem(
                        budget_name=budget.get("BudgetName"),
                        budget_type=budget.get("BudgetType"),
                        cycle_type=budget.get("TimeUnit"),
                        period_begin=period.get("Start"),
                        period_end=period.get("End"),
                        budget_limit=limit,
                        actual_spend=actual,
                        forecast_spend=forecast,
                        currency=currency,
                        account_id=account_id,
                    )
                )

            next_token = raw.get("NextToken")
            if not self._has_more_data(next_token):
                break

        return result

    def fetch_usage_metrics(
        self,
        namespace: str,
        metric_name: str,
        statistic: str = "Average",
        start_time: Optional[datetime] = None,
        end_time: Optional[datetime] = None,
        period: int = 300,
        dimensions: Optional[Dict[str, str]] = None,
        unit: Optional[str] = None,
    ) -> List[UsageItem]:
        """Fetch CloudWatch metric datapoints normalized to the provider-neutral UsageItem.

        Pulls the ``cloudwatch.get_metric_statistics`` API. The API returns
        all matching datapoints in one response (no pagination token). Only
        pulls raw metric data — no analysis.

        Args:
            namespace: CloudWatch namespace, e.g. ``AWS/EC2``.
            metric_name: Metric name, e.g. ``CPUUtilization``.
            statistic: Statistic to read per datapoint: ``Average``,
                ``Maximum``, ``Minimum`` or ``Sum``.
            start_time: Start of the query window. Defaults to one hour ago.
            end_time: End of the query window. Defaults to now.
            period: Datapoint period in seconds.
            dimensions: Optional dimension name-value pairs, e.g.
                ``{"InstanceId": "i-0abc..."}``.
            unit: Optional unit override, e.g. ``Percent``.

        Returns:
            List of normalized UsageItem objects, one per datapoint.

        Raises:
            ValueError: When ``start_time`` is not before ``end_time``.
        """
        end = end_time or datetime.now(timezone.utc)
        start = start_time or end - timedelta(hours=1)
        if start >= end:
            raise ValueError("start_time must be before end_time")

        params: Dict[str, Any] = {
            "Namespace": namespace,
            "MetricName": metric_name,
            "Statistics": [statistic],
            "StartTime": start,
            "EndTime": end,
            "Period": period,
        }
        if dimensions:
            params["Dimensions"] = [{"Name": k, "Value": v} for k, v in dimensions.items()]
        if unit:
            params["Unit"] = unit

        raw = self._retry(lambda: self._cloudwatch_client.get_metric_statistics(**params))

        result: List[UsageItem] = []
        for datapoint in raw.get("Datapoints", []):
            result.append(
                UsageItem(
                    metric_name=metric_name,
                    namespace=namespace,
                    instance_id=(dimensions or {}).get("InstanceId"),
                    region=self.region_name,
                    timestamp=to_iso_timestamp(datapoint.get("Timestamp")),
                    value=datapoint.get(statistic),
                    statistic=statistic,
                    unit=datapoint.get("Unit") or unit,
                )
            )
        return result

    def fetch_resource_tags(
        self,
        tag_filters: Optional[List[Dict[str, Any]]] = None,
        resource_type_filters: Optional[List[str]] = None,
    ) -> List[ResourceTagItem]:
        """Fetch resource tags normalized to the provider-neutral ResourceTagItem.

        Pulls the ``resourcegroupstaggingapi.get_resources`` API with
        automatic pagination. Tags are raw provider labels — no attribution
        logic. Mappings without a ResourceARN are skipped with a warning.

        Args:
            tag_filters: Optional filter list, e.g.
                ``[{"Key": "env", "Values": ["prod"]}]``.
            resource_type_filters: Optional resource types, e.g.
                ``["ec2:instance"]``.

        Returns:
            List of normalized ResourceTagItem objects, one per resource.
        """
        result: List[ResourceTagItem] = []
        pagination_token: Optional[str] = None

        while True:
            params: Dict[str, Any] = {}
            if tag_filters:
                params["TagFilters"] = tag_filters
            if resource_type_filters:
                params["ResourceTypeFilters"] = resource_type_filters
            if pagination_token:
                params["PaginationToken"] = pagination_token

            raw = self._retry(lambda: self._tagging_client.get_resources(**params))
            for mapping in raw.get("ResourceTagMappingList", []):
                resource_arn = mapping.get("ResourceARN")
                if not resource_arn:
                    log.warning("Skipping tag mapping without ResourceARN: %r", mapping)
                    continue
                result.append(
                    ResourceTagItem(
                        resource_id=resource_arn,
                        tags=mapping.get("Tags") or [],
                    )
                )

            pagination_token = raw.get("PaginationToken")
            if not self._has_more_data(pagination_token):
                break

        return result

    # Async API: each twin runs its sync method in a worker thread.
    fetch_budgets_async = async_call(fetch_budgets)
    fetch_usage_metrics_async = async_call(fetch_usage_metrics)
    fetch_resource_tags_async = async_call(fetch_resource_tags)

    get_cost_and_usage_async = async_call(get_cost_and_usage)
    get_billing_items_async = async_call(get_billing_items)
