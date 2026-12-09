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
from huaweicloudsdkcore.auth.credentials import BasicCredentials
from huaweicloudsdkcore.exceptions import (  # type: ignore[import-untyped]
    ServiceResponseException,
)
from huaweicloudsdkcore.http.http_config import HttpConfig

from cloud_billing.common.async_utils import async_call
from cloud_billing.common.models import BillingItem
from cloud_billing.common.retry import (
    DEFAULT_BACKOFF_SECONDS,
    DEFAULT_MAX_RETRIES,
    DEFAULT_RETRYABLE_HTTP_STATUSES,
    RetryConfig,
    retry_call,
)

from .types import MonthlyBillItem, MonthlyBillResponse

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
        access_key: str,
        secret_key: str,
        domain_id: str,
        region_id: str = "cn-east-3",
        timeout: int = 60,
        max_retries: int = DEFAULT_MAX_RETRIES,
        retry_backoff_seconds: Sequence[float] = DEFAULT_BACKOFF_SECONDS,
    ) -> None:
        self.access_key = access_key
        self.secret_key = secret_key
        self.domain_id = domain_id
        self.region_id = region_id
        self.timeout = timeout
        self.max_retries = max_retries
        self.retry_backoff_seconds = retry_backoff_seconds
        self._retry_config = RetryConfig(
            max_retries=max_retries,
            backoff_seconds=tuple(retry_backoff_seconds),
            retryable_http_statuses=DEFAULT_RETRYABLE_HTTP_STATUSES,
        )

        credentials = BasicCredentials(access_key, secret_key, domain_id)
        config = HttpConfig.get_default_config()
        config.ignore_ssl_verification = False
        config.timeout = timeout

        self._bss_client = (
            BssClient.new_builder()
            .with_http_config(config)
            .with_credentials(credentials)
            .with_endpoint("https://bss.myhuaweicloud.com")
            .build()
        )

    def get_credentials(self) -> Dict[str, str]:
        return {
            "AccessKey": self.access_key,
            "SecretKey": self.secret_key,
            "DomainId": self.domain_id,
            "RegionId": self.region_id,
        }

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

    # Async API: each twin runs its sync method in a worker thread.
    query_monthly_bill_summary_async = async_call(query_monthly_bill_summary)
    query_monthly_bills_async = async_call(query_monthly_bills)
