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

"""Tencent Cloud billing client using Billing API."""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence

from tencentcloud.billing.v20180709 import billing_client, models
from tencentcloud.monitor.v20180724 import monitor_client, models as monitor_models
from tencentcloud.tag.v20180813 import tag_client, models as tag_models
from tencentcloud.common import credential
from tencentcloud.common.exception.tencent_cloud_sdk_exception import (
    TencentCloudSDKException,
)
from tencentcloud.common.profile.client_profile import ClientProfile
from tencentcloud.common.profile.http_profile import HttpProfile

from cloud_billing.common.async_utils import async_call
from cloud_billing.common.credentials import TencentCredentials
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

from .types import (
    AccountBalanceItem,
    BillDetailItem,
    BillResourceSummaryItem,
    BillSummaryByProductItem,
    DescribeBillDetailResponse,
    DescribeBillResourceSummaryResponse,
    DescribeBillSummaryByProductResponse,
    DescribeBudgetResponse,
    DescribeResourceTagsResponse,
    GetMonitorDataResponse,
)

DEFAULT_MAX_PAGE_SIZE = 300

log = logging.getLogger(__name__)

# Error codes worth retrying. Tencent Cloud does not document a closed
# list of internal error codes, so this is a best-effort set covering
# rate limits and internal failures; auth/parameter errors fail fast.
RETRYABLE_ERROR_CODES = frozenset(
    {
        "InternalError",
        "RequestLimitExceeded",
        "LimitExceeded",
        "ResourceInsufficient",
        "FailedOperation.RequestLimitExceeded",
    }
)


def _is_retryable(error: BaseException) -> bool:
    """Classify SDK errors for the shared retry loop."""
    if not isinstance(error, TencentCloudSDKException):
        return False
    code = getattr(error, "code", "") or ""
    return code in RETRYABLE_ERROR_CODES or code.startswith("InternalError.")


@dataclass
class PaginationParams:
    """Pagination parameters for offset-based Tencent Cloud APIs."""

    offset: int = 0
    limit: int = 100


class TencentCloudClient:
    """Client for retrieving billing data from Tencent Cloud.

    Uses the Billing API (v2018-07-09) with SecretId/SecretKey authentication.
    """

    def __init__(
        self,
        secret_id: Optional[str] = None,
        secret_key: Optional[str] = None,
        region: str = "ap-guangzhou",
        timeout: int = 60,
        max_retries: int = DEFAULT_MAX_RETRIES,
        retry_backoff_seconds: Sequence[float] = DEFAULT_BACKOFF_SECONDS,
        *,
        credentials: Optional[TencentCredentials] = None,
    ) -> None:
        """Create a Tencent Cloud billing client.

        Credentials may be passed positionally (backward compatible) or as a
        single ``credentials=TencentCredentials(...)`` object; see
        docs/authentication.md.
        """
        if credentials is None:
            credentials = TencentCredentials(secret_id=secret_id, secret_key=secret_key)
        self.credentials = credentials
        self.secret_id = credentials.secret_id
        self.secret_key = credentials.secret_key
        self.region = region
        self.timeout = timeout
        self.max_retries = max_retries
        self.retry_backoff_seconds = retry_backoff_seconds
        self._retry_config = RetryConfig(
            max_retries=max_retries,
            backoff_seconds=tuple(retry_backoff_seconds),
            retryable_http_statuses=DEFAULT_RETRYABLE_HTTP_STATUSES,
        )

        cred = credential.Credential(self.secret_id, self.secret_key)

        http_profile = HttpProfile()
        http_profile.endpoint = "billing.tencentcloudapi.com"
        http_profile.reqTimeout = timeout

        client_profile = ClientProfile()
        client_profile.httpProfile = http_profile

        self._client = billing_client.BillingClient(cred, region, client_profile)

        monitor_http_profile = HttpProfile()
        monitor_http_profile.endpoint = "monitor.tencentcloudapi.com"
        monitor_http_profile.reqTimeout = timeout
        monitor_client_profile = ClientProfile()
        monitor_client_profile.httpProfile = monitor_http_profile
        self._monitor_client = monitor_client.MonitorClient(cred, region, monitor_client_profile)

        tag_http_profile = HttpProfile()
        tag_http_profile.endpoint = "tag.tencentcloudapi.com"
        tag_http_profile.reqTimeout = timeout
        tag_client_profile = ClientProfile()
        tag_client_profile.httpProfile = tag_http_profile
        self._tag_client = tag_client.TagClient(cred, region, tag_client_profile)

    def get_credentials(self) -> Dict[str, str]:
        return {
            "SecretId": self.secret_id,
            "SecretKey": self.secret_key,
            "Region": self.region,
        }

    @classmethod
    def from_env(
        cls,
        region: str = "ap-guangzhou",
        timeout: int = 60,
        max_retries: int = DEFAULT_MAX_RETRIES,
        retry_backoff_seconds: Sequence[float] = DEFAULT_BACKOFF_SECONDS,
    ) -> "TencentCloudClient":
        """Create a client from TENCENT_SECRET_ID / TENCENT_SECRET_KEY."""
        return cls(
            region=region,
            timeout=timeout,
            max_retries=max_retries,
            retry_backoff_seconds=retry_backoff_seconds,
            credentials=TencentCredentials.from_env(),
        )

    def _validate_billing_cycle(self, billing_cycle: str) -> None:
        if not re.match(r"^\d{4}-\d{2}$", billing_cycle):
            raise ValueError(f"Invalid billing cycle format: {billing_cycle}, expected YYYY-MM")

    def _response_to_dict(self, response: Any) -> Dict[str, Any]:
        """Convert a Tencent Cloud SDK response object to a plain dict for Pydantic validation."""
        return json.loads(response.to_json_string())

    def _call_with_retry(self, operation, *, what: str) -> Any:
        """Call a Billing API operation with transient-failure retry.

        Retryable error codes (internal errors, rate limits) retry with
        backoff; anything else re-raises immediately. Failures are
        re-raised wrapped with context in the same shape as before.
        """
        try:
            return retry_call(
                operation,
                self._retry_config,
                is_retryable=_is_retryable,
                on_retry=self._on_retry,
            )
        except RetryExhaustedError as error:
            last_error = error.last_error
            raise TencentCloudSDKException(
                code=last_error.code,
                message=f"Failed to {what}: {last_error.message}",
                requestId=last_error.requestId,
            ) from last_error
        except TencentCloudSDKException as error:
            raise TencentCloudSDKException(
                code=error.code,
                message=f"Failed to {what}: {error.message}",
                requestId=error.requestId,
            ) from error

    def _on_retry(self, error: BaseException, attempt: int, max_retries: int) -> None:
        code = getattr(error, "code", "") or "unknown"
        log.warning("Request failed (code %s), retry %d/%d", code, attempt, max_retries)

    # ------------------------------------------------------------------
    # DescribeBillDetail — instance-level billing detail
    # ------------------------------------------------------------------

    def describe_bill_detail(
        self,
        month: str,
        pay_mode: Optional[str] = None,
        resource_id: Optional[str] = None,
        business_code: Optional[str] = None,
        max_page_size: int = DEFAULT_MAX_PAGE_SIZE,
    ) -> List[BillDetailItem]:
        """Fetch bill detail records for the given billing month.

        Automatically paginates through all available records.

        Args:
            month: Billing month in YYYY-MM format (up to 18 months back).
            pay_mode: Optional payment mode filter: "prePay" (subscription) or "postPay" (pay-as-you-go).
            resource_id: Optional specific resource ID (e.g. "ins-xxx").
            business_code: Optional product code filter (e.g. "p_cvm").
            max_page_size: Maximum records per page (default 300, max 300).

        Returns:
            List of BillDetailItem objects.

        Raises:
            ValueError: When the month format is invalid.
            TencentCloudSDKException: When the API request fails.
        """
        self._validate_billing_cycle(month)

        pagination = PaginationParams(limit=max_page_size)
        result: List[BillDetailItem] = []

        while True:
            request = self._build_bill_detail_request(
                month=month,
                pay_mode=pay_mode,
                resource_id=resource_id,
                business_code=business_code,
                pagination=pagination,
            )

            response = self._call_with_retry(
                lambda: self._client.DescribeBillDetail(request),
                what="fetch bill detail",
            )
            response_dict = self._response_to_dict(response)
            parsed = DescribeBillDetailResponse.model_validate(response_dict)

            result.extend(parsed.DetailSet)

            if parsed.Total is not None:
                if len(result) >= parsed.Total:
                    break
                pagination.offset += pagination.limit
            else:
                if len(parsed.DetailSet) < pagination.limit:
                    break
                pagination.offset += pagination.limit

        return result

    def fetch_billing_items_by_billing_cycle(
        self,
        month: str,
        pay_mode: Optional[str] = None,
        resource_id: Optional[str] = None,
        business_code: Optional[str] = None,
        max_page_size: int = DEFAULT_MAX_PAGE_SIZE,
    ) -> List[BillingItem]:
        """Fetch bill detail normalized to the provider-neutral BillingItem.

        Same validation and pagination as :meth:`describe_bill_detail`; each
        raw item is converted via :meth:`BillDetailItem.to_billing_item`.

        Args:
            month: Billing month in YYYY-MM format (up to 18 months back).
            pay_mode: Optional payment mode filter.
            resource_id: Optional specific resource ID (e.g. "ins-xxx").
            business_code: Optional product code filter (e.g. "p_cvm").
            max_page_size: Maximum records per page (default 300, max 300).

        Returns:
            List of normalized BillingItem objects.
        """
        items = self.describe_bill_detail(
            month=month,
            pay_mode=pay_mode,
            resource_id=resource_id,
            business_code=business_code,
            max_page_size=max_page_size,
        )
        return [item.to_billing_item(billing_cycle=month) for item in items]

    def _build_bill_detail_request(
        self,
        month: str,
        pay_mode: Optional[str],
        resource_id: Optional[str],
        business_code: Optional[str],
        pagination: PaginationParams,
    ) -> models.DescribeBillDetailRequest:
        request = models.DescribeBillDetailRequest()
        request.Month = month
        request.Offset = pagination.offset
        request.Limit = pagination.limit
        request.NeedRecordNum = 0

        if pay_mode:
            request.PayMode = pay_mode
        if resource_id:
            request.ResourceId = resource_id
        if business_code:
            request.BusinessCode = business_code

        return request

    # ------------------------------------------------------------------
    # DescribeBillResourceSummary — resource-level cost summary
    # ------------------------------------------------------------------

    def describe_bill_resource_summary(
        self,
        month: str,
        pay_mode: Optional[str] = None,
        max_page_size: int = 300,
    ) -> List[BillResourceSummaryItem]:
        """Fetch resource-level cost summary for the given billing month.

        Args:
            month: Billing month in YYYY-MM format.
            pay_mode: Optional payment mode filter.
            max_page_size: Maximum records per page (max 1000).

        Returns:
            List of BillResourceSummaryItem objects.
        """
        self._validate_billing_cycle(month)

        pagination = PaginationParams(limit=max_page_size)
        result: List[BillResourceSummaryItem] = []

        while True:
            request = models.DescribeBillResourceSummaryRequest()
            request.Month = month
            request.Offset = pagination.offset
            request.Limit = pagination.limit
            request.NeedRecordNum = 0

            if pay_mode:
                request.PayMode = pay_mode

            response = self._call_with_retry(
                lambda: self._client.DescribeBillResourceSummary(request),
                what="fetch resource summary",
            )
            response_dict = self._response_to_dict(response)
            parsed = DescribeBillResourceSummaryResponse.model_validate(response_dict)

            result.extend(parsed.ResourceSummarySet)

            if parsed.Total is not None:
                if len(result) >= parsed.Total:
                    break
                pagination.offset += pagination.limit
            else:
                if len(parsed.ResourceSummarySet) < pagination.limit:
                    break
                pagination.offset += pagination.limit

        return result

    def fetch_resource_summary_billing_items(
        self,
        month: str,
        pay_mode: Optional[str] = None,
        max_page_size: int = 300,
    ) -> List[BillingItem]:
        """Fetch resource summary normalized to the provider-neutral BillingItem.

        Same validation and pagination as
        :meth:`describe_bill_resource_summary`; each raw item is converted
        via :meth:`BillResourceSummaryItem.to_billing_item`.

        Args:
            month: Billing month in YYYY-MM format.
            pay_mode: Optional payment mode filter.
            max_page_size: Maximum records per page (max 1000).

        Returns:
            List of normalized BillingItem objects.
        """
        items = self.describe_bill_resource_summary(
            month=month,
            pay_mode=pay_mode,
            max_page_size=max_page_size,
        )
        return [item.to_billing_item(billing_cycle=month) for item in items]

    # ------------------------------------------------------------------
    # DescribeBillSummaryByProduct — product-level cost summary
    # ------------------------------------------------------------------

    def describe_bill_summary_by_product(
        self,
        month: str,
    ) -> List[BillSummaryByProductItem]:
        """Fetch product-level cost summary for the given billing month.

        Args:
            month: Billing month in YYYY-MM format.

        Returns:
            List of BillSummaryByProductItem objects.
        """
        self._validate_billing_cycle(month)

        request = models.DescribeBillSummaryByProductRequest()
        request.Month = month

        response = self._call_with_retry(
            lambda: self._client.DescribeBillSummaryByProduct(request),
            what="fetch product summary",
        )
        response_dict = self._response_to_dict(response)
        parsed = DescribeBillSummaryByProductResponse.model_validate(response_dict)
        return parsed.SummaryDetail

    def fetch_product_summary_billing_items(self, month: str) -> List[BillingItem]:
        """Fetch product summary normalized to the provider-neutral BillingItem.

        Same validation as :meth:`describe_bill_summary_by_product`; each
        raw item is converted via
        :meth:`BillSummaryByProductItem.to_billing_item`.

        Args:
            month: Billing month in YYYY-MM format.

        Returns:
            List of normalized BillingItem objects.
        """
        items = self.describe_bill_summary_by_product(month=month)
        return [item.to_billing_item(billing_cycle=month) for item in items]

    # ------------------------------------------------------------------
    # DescribeBudget — cost center budgets
    # ------------------------------------------------------------------

    def fetch_budgets(
        self,
        page_size: int = 100,
        budget_id: Optional[str] = None,
        budget_name: Optional[str] = None,
        budget_status: Optional[str] = None,
        cycle_types: Optional[List[str]] = None,
    ) -> List[BudgetItem]:
        """Fetch cost center budgets normalized to the provider-neutral BudgetItem.

        Pulls the billing ``DescribeBudget`` API with automatic pagination.
        Only pulls — comparing actual spend against the budget quota is the
        caller's business.

        Args:
            page_size: Records per page.
            budget_id: Optional budget id filter.
            budget_name: Optional budget name filter.
            budget_status: Optional status filter, e.g. ``ACTIVE``.
            cycle_types: Optional cycle type filters, e.g. ``["MONTH"]``.

        Returns:
            List of normalized BudgetItem objects.

        Raises:
            TencentCloudSDKException: When the API request fails.
        """
        result: List[BudgetItem] = []
        page_no = 1

        while True:
            request = models.DescribeBudgetRequest()
            request.PageNo = page_no
            request.PageSize = page_size
            if budget_id:
                request.BudgetId = budget_id
            if budget_name:
                request.BudgetName = budget_name
            if budget_status:
                request.BudgetStatus = budget_status
            if cycle_types:
                request.CycleTypes = cycle_types

            response = self._call_with_retry(
                lambda: self._client.DescribeBudget(request), what="fetch budgets"
            )
            response_dict = self._response_to_dict(response)
            parsed = DescribeBudgetResponse.model_validate(response_dict)
            records = parsed.Data.Records

            result.extend(record.to_budget_item() for record in records)

            if not records:
                break
            if parsed.Data.Total is not None:
                if len(result) >= parsed.Data.Total:
                    break
            elif len(records) < page_size:
                break
            page_no += 1

        return result

    # ------------------------------------------------------------------
    # GetMonitorData — resource usage metrics
    # ------------------------------------------------------------------

    def fetch_usage_metrics(
        self,
        namespace: str,
        metric_name: str,
        start_time: str,
        end_time: str,
        period: int = 300,
        instances: Optional[List[Dict[str, str]]] = None,
    ) -> List[UsageItem]:
        """Fetch Cloud Monitor datapoints normalized to the provider-neutral UsageItem.

        Pulls the monitor ``GetMonitorData`` API (e.g. namespace ``QCE/CVM``,
        metric ``CpuUsage``). Only pulls raw metric data — no analysis.

        Args:
            namespace: Monitor namespace, e.g. ``QCE/CVM``.
            metric_name: Metric name, e.g. ``CpuUsage``.
            start_time: Start of the query window as ``YYYY-MM-DD HH:MM:SS``.
            end_time: End of the query window as ``YYYY-MM-DD HH:MM:SS``.
            period: Datapoint period in seconds.
            instances: Optional instance dimension maps, e.g.
                ``[{"InstanceId": "ins-xxx"}]``.

        Returns:
            List of normalized UsageItem objects, one per datapoint.

        Raises:
            TencentCloudSDKException: When the API request fails.
        """
        request = monitor_models.GetMonitorDataRequest()
        request.Namespace = namespace
        request.MetricName = metric_name
        request.Period = period
        request.StartTime = start_time
        request.EndTime = end_time
        if instances:
            monitor_instances = []
            for dims in instances:
                # The real SDK models take no constructor kwargs; set
                # attributes one by one (same style as the billing models).
                dimensions = []
                for name, value in dims.items():
                    dimension = monitor_models.Dimension()
                    dimension.Name = name
                    dimension.Value = value
                    dimensions.append(dimension)
                instance = monitor_models.Instance()
                instance.Dimensions = dimensions
                monitor_instances.append(instance)
            request.Instances = monitor_instances

        response = self._call_with_retry(
            lambda: self._monitor_client.GetMonitorData(request), what="fetch usage metrics"
        )
        response_dict = self._response_to_dict(response)
        parsed = GetMonitorDataResponse.model_validate(response_dict)

        result: List[UsageItem] = []
        for datapoint in parsed.DataPoints:
            result.extend(
                datapoint.to_usage_items(
                    metric_name=metric_name,
                    namespace=namespace,
                    region=self.region,
                )
            )
        return result

    # ------------------------------------------------------------------
    # DescribeResourceTagsByResourceIds — resource tags
    # ------------------------------------------------------------------

    def fetch_resource_tags(
        self,
        service_type: str,
        resource_prefix: str,
        resource_ids: List[str],
        resource_region: Optional[str] = None,
        category: Optional[str] = None,
    ) -> List[ResourceTagItem]:
        """Fetch tags of the given resources normalized to ResourceTagItem.

        Pulls the tag ``DescribeResourceTagsByResourceIds`` API with
        automatic pagination. Tags are raw provider labels — no attribution
        logic.

        Args:
            service_type: Tag service type, e.g. ``cvm``.
            resource_prefix: Resource prefix, e.g. ``instance``.
            resource_ids: Resource identifiers (max 50 per API call; longer
                lists are chunked automatically).
            resource_region: Region where the resources live; defaults to the
                client's region.
            category: Optional tag category filter: ``Custom`` / ``System``.

        Returns:
            List of normalized ResourceTagItem objects, one per resource.

        Raises:
            TencentCloudSDKException: When the API request fails.
        """
        if not resource_ids:
            raise ValueError("resource_ids must not be empty")

        region = resource_region or self.region
        result: List[ResourceTagItem] = []

        for chunk_start in range(0, len(resource_ids), 50):
            chunk = resource_ids[chunk_start : chunk_start + 50]
            offset = 0
            while True:
                request = tag_models.DescribeResourceTagsByResourceIdsRequest()
                request.ServiceType = service_type
                request.ResourcePrefix = resource_prefix
                request.ResourceIds = chunk
                request.ResourceRegion = region
                request.Offset = offset
                request.Limit = 100
                if category:
                    request.Category = category

                response = self._call_with_retry(
                    lambda: self._tag_client.DescribeResourceTagsByResourceIds(request),
                    what="fetch resource tags",
                )
                response_dict = self._response_to_dict(response)
                parsed = DescribeResourceTagsResponse.model_validate(response_dict)
                result.extend(parsed.to_resource_tag_items())

                if parsed.TotalCount is not None and offset + parsed.Limit >= parsed.TotalCount:
                    break
                if not parsed.Tags:
                    break
                offset += parsed.Limit or 100

        return result

    # ------------------------------------------------------------------
    # DescribeAccountBalance — account balance
    # ------------------------------------------------------------------

    def describe_account_balance(self) -> AccountBalanceItem:
        """Query the current account balance.

        Returns:
            AccountBalanceItem with balance details.

        Raises:
            TencentCloudSDKException: When the API request fails.
        """
        request = models.DescribeAccountBalanceRequest()

        response = self._call_with_retry(
            lambda: self._client.DescribeAccountBalance(request),
            what="fetch account balance",
        )
        response_dict = self._response_to_dict(response)
        return AccountBalanceItem.model_validate(response_dict)

    # Async API: each twin runs its sync method in a worker thread.
    describe_bill_detail_async = async_call(describe_bill_detail)
    fetch_billing_items_by_billing_cycle_async = async_call(fetch_billing_items_by_billing_cycle)
    describe_bill_resource_summary_async = async_call(describe_bill_resource_summary)
    fetch_resource_summary_billing_items_async = async_call(fetch_resource_summary_billing_items)
    describe_bill_summary_by_product_async = async_call(describe_bill_summary_by_product)
    fetch_product_summary_billing_items_async = async_call(fetch_product_summary_billing_items)
    describe_account_balance_async = async_call(describe_account_balance)
    fetch_budgets_async = async_call(fetch_budgets)
    fetch_usage_metrics_async = async_call(fetch_usage_metrics)
    fetch_resource_tags_async = async_call(fetch_resource_tags)
