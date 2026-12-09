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

import json
import logging
import re
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence

from aliyunsdkcore.acs_exception.exceptions import (  # type: ignore[import-untyped]
    ClientException,
    ServerException,
)
from aliyunsdkcore.auth.credentials import (
    AccessKeyCredential,  # type: ignore[import-untyped]
)
from aliyunsdkcore.client import (  # type: ignore[import-untyped]
    AcsClient,
    CommonRequest,
)
from pydantic import ValidationError

from cloud_billing.common.async_utils import async_call
from cloud_billing.common.credentials import AlibabaCredentials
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

from .exceptions import APIError, InvalidResponseError
from .types import (
    AmortizedItem,
    AmortizedResponse,
    CostBudgetsSummaryResponse,
    ListTagResourcesResponse,
    QueryInstanceBillItem,
    QueryInstanceBillResponse,
)

DEFAULT_MAX_PAGE_SIZE = 300
API_TIMEOUT_SECONDS = 30

# Transient-failure retry: 3 attempts with exponential backoff 1s/2s/4s.
# Kept as module constants for backward compatibility; the policy itself
# lives in cloud_billing.common.retry and is shared by all providers.
MAX_RETRIES = DEFAULT_MAX_RETRIES
RETRY_BACKOFF_SECONDS = DEFAULT_BACKOFF_SECONDS
RETRYABLE_HTTP_STATUSES = DEFAULT_RETRYABLE_HTTP_STATUSES

log = logging.getLogger(__name__)


def _is_retryable(error: BaseException) -> bool:
    """Classify SDK errors for the shared retry loop.

    Server errors retry only on transient HTTP statuses (5xx); network
    errors (ClientException) always retry. Anything else fails fast.
    """
    if isinstance(error, ServerException):
        return error.http_status in RETRYABLE_HTTP_STATUSES
    return isinstance(error, ClientException)


@dataclass
class PaginationParams:
    """paginator"""

    max_page_size: int = 100
    next_token: Optional[str] = None


class AlibabaCloudClient:
    def __init__(
        self,
        access_key_id: Optional[str] = None,
        access_key_secret: Optional[str] = None,
        region_id: Optional[str] = None,
        timeout: int = API_TIMEOUT_SECONDS,
        max_retries: int = MAX_RETRIES,
        retry_backoff_seconds: Sequence[float] = RETRY_BACKOFF_SECONDS,
        *,
        credentials: Optional[AlibabaCredentials] = None,
    ) -> None:
        """Create an Alibaba Cloud API client.

        Credentials may be passed positionally (backward compatible) or as a
        single ``credentials=AlibabaCredentials(...)`` object; see
        docs/authentication.md. Positional args default to None so that
        ``credentials=`` alone is enough.

        Args:
            access_key_id: Alibaba Cloud access key ID.
            access_key_secret: Alibaba Cloud access key secret.
            region_id: Default region for API requests.
            timeout: Read timeout in seconds for each API request.
            max_retries: Max attempts per request for transient failures.
            retry_backoff_seconds: Backoff delays between retries; cycled
                from the start if fewer entries than retries.
            credentials: AlibabaCredentials; takes precedence over the
                positional access key arguments.
        """
        if credentials is None:
            credentials = AlibabaCredentials(
                access_key_id=access_key_id, access_key_secret=access_key_secret
            )
        self.credentials = credentials
        self.access_key_id = credentials.access_key_id
        self.access_key_secret = credentials.access_key_secret
        self.region_id = region_id
        self.timeout = timeout
        self.max_retries = max_retries
        self.retry_backoff_seconds = retry_backoff_seconds
        self._retry_config = RetryConfig(
            max_retries=max_retries,
            backoff_seconds=tuple(retry_backoff_seconds),
            retryable_http_statuses=RETRYABLE_HTTP_STATUSES,
        )
        self._sdk_credentials = AccessKeyCredential(
            self.access_key_id, self.access_key_secret
        )
        self.client = AcsClient(
            region_id=region_id, credential=self._sdk_credentials, timeout=self.timeout
        )

    @classmethod
    def from_env(
        cls,
        region_id: str,
        timeout: int = API_TIMEOUT_SECONDS,
        max_retries: int = MAX_RETRIES,
        retry_backoff_seconds: Sequence[float] = RETRY_BACKOFF_SECONDS,
    ) -> "AlibabaCloudClient":
        """Create a client from ALIBABA_CLOUD_ACCESS_KEY_ID / ALIBABA_CLOUD_ACCESS_KEY_SECRET."""
        return cls(
            region_id=region_id,
            timeout=timeout,
            max_retries=max_retries,
            retry_backoff_seconds=retry_backoff_seconds,
            credentials=AlibabaCredentials.from_env(),
        )

    def get_credentials(self) -> Dict[str, str]:
        return {
            "AccessKeyId": self.access_key_id,
            "AccessKeySecret": self.access_key_secret,
            "RegionId": self.region_id,
        }

    def make_request(self, request: CommonRequest) -> Dict[str, Any]:
        """Send request, retrying transient failures (network errors, 5xx).

        Non-retryable errors (4xx, parse errors) raise immediately.
        Retryable errors exhaust max_retries then raise APIError.
        """
        try:
            return retry_call(
                lambda: self._send_once(request),
                self._retry_config,
                is_retryable=_is_retryable,
                on_retry=self._on_retry,
            )
        except RetryExhaustedError as error:
            raise APIError(
                f"Request failed after {self.max_retries} attempts: {error.last_error}"
            ) from error.last_error

    def _send_once(self, request: CommonRequest) -> Dict[str, Any]:
        response = self.client.do_action_with_exception(request)
        if not response:
            raise ValueError("Empty or invalid response")
        try:
            return json.loads(response)
        except json.JSONDecodeError as e:
            raise ValueError(f"Failed to parse response JSON: {e}") from e

    def _on_retry(self, error: BaseException, attempt: int, max_retries: int) -> None:
        if isinstance(error, ServerException):
            log.warning(
                "Request failed with HTTP %s, retry %d/%d",
                error.http_status,
                attempt,
                max_retries,
            )
        else:
            log.warning("Network error %s, retry %d/%d", error, attempt, max_retries)

    def fetch_instance_bill_by_billing_cycle(
        self, billing_cycle: str, billing_date: Optional[str] = None, max_page_size: int = DEFAULT_MAX_PAGE_SIZE
    ) -> List[QueryInstanceBillItem]:
        """Fetch instance bill for the given billing cycle (pagination handled automatically).

        Args:
            billing_cycle: Billing cycle in YYYY-MM format.
            billing_date: Specific billing date in YYYY-MM-DD format.
            max_page_size: Maximum number of records per page (default 100).

        Returns:
            Merged list of bill items.

        Raises:
            ValueError: When the billing cycle format is invalid.
        """
        self._validate_billing_cycle(billing_cycle)
        pagination = PaginationParams(max_page_size=max_page_size)
        result: List[QueryInstanceBillItem] = []

        while True:
            request = self._build_bill_request(
                billing_cycle=billing_cycle, billing_date=billing_date, pagination=pagination
            )

            response = self.make_request(request)
            bill_response = QueryInstanceBillResponse.model_validate(response)

            result.extend(bill_response.Data.Items)

            if not self._has_more_data(bill_response.Data.NextToken):
                break

            pagination.next_token = bill_response.Data.NextToken

        return result

    def fetch_billing_items_by_billing_cycle(
        self, billing_cycle: str, billing_date: Optional[str] = None, max_page_size: int = DEFAULT_MAX_PAGE_SIZE
    ) -> List[BillingItem]:
        """Fetch instance bill normalized to the provider-neutral BillingItem.

        Same validation and pagination as
        :meth:`fetch_instance_bill_by_billing_cycle`; each raw item is
        converted via :meth:`QueryInstanceBillItem.to_billing_item`.
        """
        items = self.fetch_instance_bill_by_billing_cycle(
            billing_cycle=billing_cycle, billing_date=billing_date, max_page_size=max_page_size
        )
        return [item.to_billing_item(billing_cycle=billing_cycle) for item in items]

    def _build_bill_request(
        self, billing_cycle: str, billing_date: Optional[str], pagination: PaginationParams
    ) -> CommonRequest:
        request: CommonRequest = CommonRequest()
        request.set_accept_format("json")
        request.set_domain("business.aliyuncs.com")
        request.set_method("POST")
        request.set_protocol_type("https")
        request.set_version("2017-12-14")
        request.set_action_name("DescribeInstanceBill")

        request.add_query_param("BillingCycle", billing_cycle)
        request.add_query_param("MaxResults", str(pagination.max_page_size))

        if billing_date:
            request.add_query_param("BillingDate", billing_date)
            request.add_query_param("Granularity", "DAILY")

        if pagination.next_token:
            request.add_query_param("NextToken", pagination.next_token)

        return request

    def _validate_billing_cycle(self, billing_cycle: str) -> None:
        if not re.match(r"^\d{4}-\d{2}$", billing_cycle):
            raise ValueError(f"Invalid billing cycle format: {billing_cycle}, expected YYYY-MM")

    def _has_more_data(self, next_token: Optional[str]) -> bool:
        return bool(next_token and next_token.strip())

    def fetch_instance_amortized_cost_by_amortization_period(self, billing_cycle: str) -> List[AmortizedItem]:
        """Fetch instance amortized cost by amortization period.

        Args:
            billing_cycle: Billing cycle in YYYY-MM format.

        Returns:
            List of amortized cost items.

        Raises:
            APIError: When the API request fails.
        """
        self._validate_billing_cycle(billing_cycle)

        items = []
        next_token = None

        while True:
            request = self._build_request(billing_cycle, next_token)
            response = self._send_request(request)
            amortized_response = self._parse_response(response)

            items.extend(amortized_response.Data.Items)
            next_token = amortized_response.Data.NextToken

            if not self._has_more_data(next_token):
                break

        return items

    def fetch_amortized_billing_items(self, billing_cycle: str) -> List[BillingItem]:
        """Fetch amortized cost normalized to the provider-neutral BillingItem.

        Same validation and pagination as
        :meth:`fetch_instance_amortized_cost_by_amortization_period`; each
        raw item is converted via :meth:`AmortizedItem.to_billing_item`.
        """
        items = self.fetch_instance_amortized_cost_by_amortization_period(billing_cycle=billing_cycle)
        return [item.to_billing_item() for item in items]

    def _build_request(self, billing_cycle: str, next_token: str | None = None) -> CommonRequest:
        request = CommonRequest()
        request.set_accept_format("json")
        request.set_domain("business.aliyuncs.com")
        request.set_method("POST")
        request.set_protocol_type("https")
        request.set_version("2017-12-14")
        request.set_action_name("DescribeInstanceAmortizedCostByAmortizationPeriod")

        request.add_query_param("BillingCycle", billing_cycle)
        request.add_query_param("MaxResults", DEFAULT_MAX_PAGE_SIZE)

        if next_token:
            request.add_query_param("NextToken", next_token)

        return request

    def _send_request(self, request: CommonRequest) -> dict[str, Any]:
        try:
            return self.make_request(request=request)
        except Exception as e:
            raise APIError(f"Failed to fetch amortized cost data: {str(e)}")

    def _parse_response(self, response: dict[str, Any]) -> AmortizedResponse:
        try:
            return AmortizedResponse.model_validate(response)
        except ValidationError as e:
            raise InvalidResponseError(message=f"Invalid reponse data format: {str(e)}", response_data=response)


    # ------------------------------------------------------------------
    # DescribeCostBudgetsSummary — cost center budgets
    # ------------------------------------------------------------------

    def fetch_budgets(
        self,
        budget_name: Optional[str] = None,
        budget_type: Optional[str] = None,
        budget_status: Optional[str] = None,
        max_results: int = 10,
    ) -> List[BudgetItem]:
        """Fetch cost center budgets normalized to the provider-neutral BudgetItem.

        Pulls the ``DescribeCostBudgetsSummary`` API with automatic
        pagination. Only pulls — comparing actual spend against the budget
        limit is the caller's business.

        Args:
            budget_name: Optional budget name filter (fuzzy match).
            budget_type: Optional budget type filter, e.g. ``cost``.
            budget_status: Optional status filter, e.g. ``overdue``.
            max_results: Page size (max 10 per Alibaba Cloud API).

        Returns:
            List of normalized BudgetItem objects.
        """
        result: List[BudgetItem] = []
        next_token: Optional[str] = None

        while True:
            request = CommonRequest()
            request.set_accept_format("json")
            request.set_domain("business.aliyuncs.com")
            request.set_method("POST")
            request.set_protocol_type("https")
            request.set_version("2017-12-14")
            request.set_action_name("DescribeCostBudgetsSummary")

            request.add_query_param("MaxResults", str(max_results))
            if budget_name:
                request.add_query_param("BudgetName", budget_name)
            if budget_type:
                request.add_query_param("BudgetType", budget_type)
            if budget_status:
                request.add_query_param("BudgetStatus", budget_status)
            if next_token:
                request.add_query_param("NextToken", next_token)

            response = self.make_request(request)
            parsed = CostBudgetsSummaryResponse.model_validate(response)

            result.extend(item.to_budget_item() for item in parsed.Data.Items)

            if not self._has_more_data(parsed.Data.NextToken):
                break
            next_token = parsed.Data.NextToken

        return result

    # ------------------------------------------------------------------
    # CMS DescribeMetricList — resource usage metrics
    # ------------------------------------------------------------------

    def fetch_usage_metrics(
        self,
        namespace: str,
        metric_name: str,
        start_time: int,
        end_time: int,
        period: int = 60,
        dimensions: Optional[Dict[str, str]] = None,
        statistic: str = "Average",
        max_results_per_page: int = 1000,
    ) -> List[UsageItem]:
        """Fetch usage metric datapoints normalized to the provider-neutral UsageItem.

        Pulls CloudMonitor's ``DescribeMetricList`` (e.g. namespace
        ``acs_ecs_dashboard``, metric ``CPUUtilization``) with automatic
        pagination. Only pulls raw metric data — no analysis.

        Args:
            namespace: CloudMonitor namespace, e.g. ``acs_ecs_dashboard``.
            metric_name: Metric name, e.g. ``CPUUtilization``.
            start_time: Start of the query window as epoch milliseconds.
            end_time: End of the query window as epoch milliseconds.
            period: Datapoint period in seconds.
            dimensions: Optional dimension key-value pairs, e.g.
                ``{"instanceId": "i-bp1..."}``.
            statistic: Which statistic to read per datapoint, e.g.
                ``Average`` or ``Maximum``.
            max_results_per_page: Records per page (max 1000).

        Returns:
            List of normalized UsageItem objects, one per datapoint.
        """
        result: List[UsageItem] = []
        next_token: Optional[str] = None

        while True:
            request = CommonRequest()
            request.set_accept_format("json")
            request.set_domain(f"metrics.{self.region_id}.aliyuncs.com")
            request.set_method("POST")
            request.set_protocol_type("https")
            request.set_version("2019-01-01")
            request.set_action_name("DescribeMetricList")

            request.add_query_param("Namespace", namespace)
            request.add_query_param("MetricName", metric_name)
            request.add_query_param("StartTime", str(start_time))
            request.add_query_param("EndTime", str(end_time))
            request.add_query_param("Period", str(period))
            request.add_query_param("Length", str(max_results_per_page))
            if dimensions:
                request.add_query_param("Dimensions", json.dumps(dimensions))
            if next_token:
                request.add_query_param("NextToken", next_token)

            response = self.make_request(request)
            raw_datapoints = response.get("Datapoints") or "[]"
            datapoints = (
                json.loads(raw_datapoints) if isinstance(raw_datapoints, str) else raw_datapoints
            )
            for datapoint in datapoints:
                result.append(
                    UsageItem(
                        metric_name=metric_name,
                        namespace=namespace,
                        instance_id=datapoint.get("instanceId"),
                        region=self.region_id,
                        timestamp=to_iso_timestamp(datapoint.get("timestamp")),
                        value=datapoint.get(statistic),
                        statistic=statistic,
                    )
                )

            if not self._has_more_data(response.get("NextToken")):
                break
            next_token = response["NextToken"]

        return result

    # ------------------------------------------------------------------
    # TAG ListTagResources — resource tags
    # ------------------------------------------------------------------

    def fetch_resource_tags(
        self,
        resource_arns: Sequence[str],
        category: Optional[str] = None,
        page_size: int = 1000,
    ) -> List[ResourceTagItem]:
        """Fetch tags of the given resources normalized to ResourceTagItem.

        Pulls the TAG service ``ListTagResources`` API with automatic
        pagination. Tags are raw provider labels — no attribution logic.

        Args:
            resource_arns: Resource ARNs, e.g.
                ``arn:acs:ecs:cn-hangzhou:123456:instance/i-bp1...``.
            category: Optional tag category filter: ``Custom`` / ``System``.
            page_size: Page size (max 1000).

        Returns:
            List of normalized ResourceTagItem objects, one per resource.
        """
        if not resource_arns:
            raise ValueError("resource_arns must not be empty")

        result: List[ResourceTagItem] = []
        next_token: Optional[str] = None

        while True:
            request = CommonRequest()
            request.set_accept_format("json")
            request.set_domain("tag.aliyuncs.com")
            request.set_method("POST")
            request.set_protocol_type("https")
            request.set_version("2018-08-28")
            request.set_action_name("ListTagResources")

            request.add_query_param("RegionId", self.region_id)
            request.add_query_param("PageSize", str(page_size))
            for index, arn in enumerate(resource_arns, start=1):
                request.add_query_param(f"ResourceARN.{index}", arn)
            if category:
                request.add_query_param("Category", category)
            if next_token:
                request.add_query_param("NextToken", next_token)

            response = self.make_request(request)
            parsed = ListTagResourcesResponse.model_validate(response)

            result.extend(entry.to_resource_tag_item() for entry in parsed.TagResources)

            if not self._has_more_data(parsed.NextToken):
                break
            next_token = parsed.NextToken

        return result

    # Async API: each twin runs its sync method in a worker thread.
    fetch_budgets_async = async_call(fetch_budgets)
    fetch_usage_metrics_async = async_call(fetch_usage_metrics)
    fetch_resource_tags_async = async_call(fetch_resource_tags)

    # Async API: each twin runs its sync method in a worker thread.
    fetch_instance_bill_by_billing_cycle_async = async_call(fetch_instance_bill_by_billing_cycle)
    fetch_billing_items_by_billing_cycle_async = async_call(fetch_billing_items_by_billing_cycle)
    fetch_instance_amortized_cost_by_amortization_period_async = async_call(
        fetch_instance_amortized_cost_by_amortization_period
    )
    fetch_amortized_billing_items_async = async_call(fetch_amortized_billing_items)
