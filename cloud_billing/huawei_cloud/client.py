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

"""Huawei Cloud billing client using BSS API."""

import logging
import re
from typing import Dict, List, Optional, Sequence, Tuple

import requests
from huaweicloudsdkbss.v2 import BssClient, ShowCustomerMonthlySumRequest
from huaweicloudsdkces.v1 import (
    BatchListMetricDataRequest,
    BatchListMetricDataRequestBody,
    CesClient,
    MetricInfo,
    MetricsDimension,
)
from huaweicloudsdktms.v1 import ShowResourceTagRequest, TmsClient
from huaweicloudsdkcore.auth.credentials import BasicCredentials, GlobalCredentials

try:  # huaweicloudsdkcore < 3.1.2xx re-exports exceptions from the package root
    from huaweicloudsdkcore.exceptions import ServiceResponseException  # type: ignore[import-untyped]
except ImportError:  # newer versions moved them into a submodule with an empty __init__
    from huaweicloudsdkcore.exceptions.exceptions import ServiceResponseException  # type: ignore[import-untyped]
from huaweicloudsdkcore.http.http_config import HttpConfig

from cloud_billing.common.async_utils import async_call
from cloud_billing.common.credentials import HuaweiCredentials
from cloud_billing.common.models import BillingItem, BudgetItem, ResourceTagItem, UsageItem
from cloud_billing.common.retry import (
    DEFAULT_BACKOFF_SECONDS,
    DEFAULT_MAX_RETRIES,
    DEFAULT_RETRYABLE_HTTP_STATUSES,
    RetryConfig,
    retry_call,
)

from .types import (
    CesBatchMetricDataResponse,
    MonthlyBillItem,
    MonthlyBillResponse,
    TmsShowResourceTagResponse,
)

log = logging.getLogger(__name__)


def _is_retryable(error: BaseException) -> bool:
    """Classify SDK errors for the shared retry loop.

    ServiceResponseException carries the HTTP status; status 0 means the
    request never reached the service (network failure). Both that and
    5xx retry. Raw network exceptions may leak through the SDK wrapper.
    """
    if isinstance(error, ServiceResponseException):
        return error.status_code == 0 or error.status_code in DEFAULT_RETRYABLE_HTTP_STATUSES
    return isinstance(error, (requests.RequestException, ConnectionError, TimeoutError))


class HuaweiCloudClient:
    def __init__(
        self,
        access_key: Optional[str] = None,
        secret_key: Optional[str] = None,
        domain_id: Optional[str] = None,
        region_id: str = "cn-east-3",
        timeout: int = 60,
        max_retries: int = DEFAULT_MAX_RETRIES,
        retry_backoff_seconds: Sequence[float] = DEFAULT_BACKOFF_SECONDS,
        project_id: Optional[str] = None,
        *,
        credentials: Optional[HuaweiCredentials] = None,
    ) -> None:
        """Create a Huawei Cloud billing client.

        Credentials may be passed positionally (backward compatible) or as a
        single ``credentials=HuaweiCredentials(...)`` object; see
        docs/authentication.md.
        """
        if credentials is None:
            credentials = HuaweiCredentials(access_key=access_key, secret_key=secret_key, domain_id=domain_id)
        self.credentials = credentials
        self.access_key = credentials.access_key
        self.secret_key = credentials.secret_key
        self.domain_id = credentials.domain_id
        self.region_id = region_id
        self.timeout = timeout
        self.max_retries = max_retries
        self.retry_backoff_seconds = retry_backoff_seconds
        self.project_id = project_id
        self._retry_config = RetryConfig(
            max_retries=max_retries,
            backoff_seconds=tuple(retry_backoff_seconds),
            retryable_http_statuses=DEFAULT_RETRYABLE_HTTP_STATUSES,
        )

        config = HttpConfig.get_default_config()
        config.ignore_ssl_verification = False
        config.timeout = timeout

        # BSS and TMS are global (domain-level) services: their SDK clients
        # only accept GlobalCredentials. CES is project-level and keeps using
        # BasicCredentials.
        self._bss_client = (
            BssClient.new_builder()
            .with_http_config(config)
            .with_credentials(GlobalCredentials(self.access_key, self.secret_key, self.domain_id))
            .with_endpoint("https://bss.myhuaweicloud.com")
            .build()
        )

        # CES is a project-level service; pass the project id when known so
        # the SDK can scope the metric-data endpoint correctly.
        ces_credentials = BasicCredentials(self.access_key, self.secret_key, self.domain_id)
        if project_id:
            ces_credentials = ces_credentials.with_project_id(project_id)
        self._ces_client = (
            CesClient.new_builder()
            .with_http_config(config)
            .with_credentials(ces_credentials)
            .with_endpoint(f"https://ces.{region_id}.myhuaweicloud.com")
            .build()
        )

        self._tms_client = (
            TmsClient.new_builder()
            .with_http_config(config)
            .with_credentials(GlobalCredentials(self.access_key, self.secret_key, self.domain_id))
            .with_endpoint("https://tms.myhuaweicloud.com")
            .build()
        )

    def get_credentials(self) -> Dict[str, str]:
        return {
            "AccessKey": self.access_key,
            "SecretKey": self.secret_key,
            "DomainId": self.domain_id,
            "RegionId": self.region_id,
        }

    @classmethod
    def from_env(
        cls,
        region_id: str = "cn-east-3",
        timeout: int = 60,
        max_retries: int = DEFAULT_MAX_RETRIES,
        retry_backoff_seconds: Sequence[float] = DEFAULT_BACKOFF_SECONDS,
        project_id: Optional[str] = None,
    ) -> "HuaweiCloudClient":
        """Create a client from HUAWEI_ACCESS_KEY / HUAWEI_SECRET_KEY / HUAWEI_DOMAIN_ID."""
        return cls(
            region_id=region_id,
            timeout=timeout,
            max_retries=max_retries,
            retry_backoff_seconds=retry_backoff_seconds,
            project_id=project_id,
            credentials=HuaweiCredentials.from_env(),
        )

    def _validate_billing_cycle(self, bill_cycle: str) -> None:
        if not re.match(r"^\d{4}-\d{2}$", bill_cycle):
            raise ValueError(f"Invalid billing cycle format: {bill_cycle}, expected YYYY-MM")

    def query_monthly_bill_summary(
        self, bill_cycle: str, offset: int = 0, limit: int = 100
    ) -> Tuple[Optional[List[MonthlyBillItem]], Optional[str]]:
        """Query monthly bill summary for the given billing cycle.

        Args:
            bill_cycle: Billing cycle in YYYY-MM format.
            offset: Pagination offset.
            limit: Page size (max 1000).

        Returns:
            Tuple of (bill_items, error). One will be None.
        """
        response, error = self._fetch_monthly_summary(bill_cycle, offset=offset, limit=limit)
        if error:
            return None, error
        return list(response.bill_sums), None

    def query_monthly_bills(
        self, bill_cycle: str, offset: int = 0, limit: int = 100
    ) -> Tuple[Optional[List[BillingItem]], Optional[str]]:
        """Query monthly bill summary normalized to the common BillingItem model.

        Same data as query_monthly_bill_summary, but each row is returned as a
        provider-agnostic BillingItem so callers can aggregate across clouds.

        Args:
            bill_cycle: Billing cycle in YYYY-MM format.
            offset: Pagination offset.
            limit: Page size (max 1000).

        Returns:
            Tuple of (bill_items, error). One will be None.
        """
        try:
            response, error = self._fetch_monthly_summary(bill_cycle, offset=offset, limit=limit)
            if error:
                return None, error
            return [item.to_billing_item(response.currency) for item in response.bill_sums], None
        except Exception as e:
            return None, str(e)

    def _fetch_monthly_summary(
        self, bill_cycle: str, offset: int = 0, limit: int = 100
    ) -> Tuple[Optional[MonthlyBillResponse], Optional[str]]:
        """Fetch all pages of the monthly bill summary for a billing cycle."""
        try:
            self._validate_billing_cycle(bill_cycle)

            request = ShowCustomerMonthlySumRequest()
            request.bill_cycle = bill_cycle
            request.offset = offset
            request.limit = limit

            raw_response = self._call_with_retry(request)
            response_dict = self._response_to_dict(raw_response)
            response = MonthlyBillResponse.model_validate(response_dict)

            all_items = list(response.bill_sums)

            if response.total_count > offset + limit:
                remaining, error = self._fetch_monthly_summary(bill_cycle, offset=offset + limit, limit=limit)
                if error:
                    return None, error
                if remaining:
                    all_items.extend(remaining.bill_sums)

            return (
                MonthlyBillResponse(
                    bill_sums=all_items,
                    total_count=response.total_count,
                    currency=response.currency,
                ),
                None,
            )

        except Exception as e:
            return None, str(e)

    def _call_with_retry(self, request):
        """Call show_customer_monthly_sum with transient-failure retry.

        Retryable errors (network failures, 5xx) are retried with
        backoff; after max_retries the last error propagates and the
        (None, error) contract of _fetch_monthly_summary turns it into
        an error string.
        """
        return retry_call(
            lambda: self._bss_client.show_customer_monthly_sum(request),
            self._retry_config,
            is_retryable=_is_retryable,
            on_retry=self._on_retry,
        )

    def _on_retry(self, error: BaseException, attempt: int, max_retries: int) -> None:
        log.warning("Request failed (%s), retry %d/%d", error, attempt, max_retries)

    def _response_to_dict(self, raw_response) -> dict:
        """Convert SDK response object to a plain dict for Pydantic validation."""
        if hasattr(raw_response, "to_dict"):
            data = raw_response.to_dict()
        else:
            data = {"bill_sums": [], "total_count": 0, "currency": "CNY"}

        bill_sums = data.get("bill_sums") or []
        return {
            "bill_sums": bill_sums,
            "total_count": data.get("total_count", 0),
            "currency": data.get("currency", "CNY"),
        }

    def fetch_budgets(self) -> List[BudgetItem]:
        """Huawei Cloud budget pull is not available.

        Huawei Cloud exposes no public OpenAPI for cost center budgets of a
        regular tenant (``huaweicloudsdkbss`` carries no budget endpoint;
        budget management is console-only, and the partner
        ``list_sub_customer_budget`` API only serves distributor-managed
        sub-accounts). Rather than fabricate a budget from bill summaries —
        which would be analysis, not a pull — this method raises.

        Raises:
            NotImplementedError: Always, until Huawei Cloud opens a budget API.
        """
        raise NotImplementedError(
            "Huawei Cloud exposes no public budget query OpenAPI; " "cost center budgets are console-only."
        )

    def fetch_usage_metrics(
        self,
        namespace: str,
        metric_name: str,
        start_time: int,
        end_time: int,
        period: int = 300,
        statistic: str = "average",
        dimensions: Optional[Dict[str, str]] = None,
    ) -> Tuple[Optional[List[UsageItem]], Optional[str]]:
        """Fetch CES metric datapoints normalized to the provider-neutral UsageItem.

        Pulls CES ``batch_list_metric_data`` (e.g. namespace ``SYS.ECS``,
        metric ``cpu_util``) with transient-failure retry. Only pulls raw
        metric data — no analysis.

        Args:
            namespace: CES namespace, e.g. ``SYS.ECS``.
            metric_name: Metric name, e.g. ``cpu_util``.
            start_time: Start of the query window as epoch milliseconds.
            end_time: End of the query window as epoch milliseconds.
            period: Datapoint period in seconds.
            statistic: Which statistic to read per datapoint: ``average``,
                ``max``, ``min``, ``sum`` or ``variance``.
            dimensions: Optional dimension name-value pairs, e.g.
                ``{"instance_id": "xxx"}``.

        Returns:
            Tuple of (usage_items, error). One will be None.
        """
        try:
            body = BatchListMetricDataRequestBody(
                metrics=[
                    MetricInfo(
                        namespace=namespace,
                        metric_name=metric_name,
                        dimensions=[
                            MetricsDimension(name=key, value=value) for key, value in (dimensions or {}).items()
                        ],
                    )
                ],
                period=str(period),
                filter=statistic,
                _from=start_time,
                to=end_time,
            )
            request = BatchListMetricDataRequest(body=body)
            raw_response = retry_call(
                lambda: self._ces_client.batch_list_metric_data(request),
                self._retry_config,
                is_retryable=_is_retryable,
                on_retry=self._on_retry,
            )
            data = raw_response.to_dict() if hasattr(raw_response, "to_dict") else {"metrics": []}
            parsed = CesBatchMetricDataResponse.model_validate(data)

            items: List[UsageItem] = []
            for metric in parsed.metrics:
                items.extend(metric.to_usage_items(statistic=statistic, region_id=self.region_id))
            return items, None
        except Exception as e:
            return None, str(e)

    def fetch_resource_tags(
        self,
        resource_type: str,
        resource_ids: Sequence[str],
        project_id: Optional[str] = None,
    ) -> Tuple[Optional[List[ResourceTagItem]], Optional[str]]:
        """Fetch tags of the given resources normalized to ResourceTagItem.

        Pulls TMS ``show_resource_tag`` once per resource id (the API is
        per-resource), each call with transient-failure retry. Tags are raw
        provider labels — no attribution logic.

        Args:
            resource_type: TMS resource type, e.g. ``ecs`` or ``vpc``.
            resource_ids: Resource identifiers.
            project_id: Project id, required for region-level resources.

        Returns:
            Tuple of (resource_tag_items, error). One will be None.
        """
        try:
            items: List[ResourceTagItem] = []
            for resource_id in resource_ids:
                request = ShowResourceTagRequest(
                    resource_id=resource_id,
                    resource_type=resource_type,
                    project_id=project_id,
                )
                raw_response = retry_call(
                    lambda: self._tms_client.show_resource_tag(request),
                    self._retry_config,
                    is_retryable=_is_retryable,
                    on_retry=self._on_retry,
                )
                data = raw_response.to_dict() if hasattr(raw_response, "to_dict") else {"tags": []}
                parsed = TmsShowResourceTagResponse.model_validate(data)
                items.append(parsed.to_resource_tag_item(resource_id))
            return items, None
        except Exception as e:
            return None, str(e)

    # Async API: each twin runs its sync method in a worker thread.
    fetch_usage_metrics_async = async_call(fetch_usage_metrics)
    fetch_resource_tags_async = async_call(fetch_resource_tags)

    query_monthly_bill_summary_async = async_call(query_monthly_bill_summary)
    query_monthly_bills_async = async_call(query_monthly_bills)
