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

"""Pydantic models for Tencent Cloud Billing API responses."""

from typing import Dict, List, Optional, Union

from pydantic import BaseModel

from cloud_billing.common.models import BillingItem

# Tencent billing modes mapped to the vocabulary used across vendors
# (e.g. Alibaba reports ``Subscription`` / ``PayAsYouGo``).
_SUBSCRIPTION_TYPE_MAP = {
    "prePay": "Subscription",
    "riPay": "Subscription",
    "postPay": "PayAsYouGo",
}


def _parse_amount(value: Optional[str]) -> float:
    """Parse a Tencent amount string into a float, missing values become 0.0."""
    if value is None or value == "":
        return 0.0
    return float(value)


def _parse_tags(tags: Optional[List["TagItem"]]) -> Dict[str, str]:
    """Flatten Tencent tag pairs into a key-value dict."""
    if not tags:
        return {}
    return {tag.TagKey: tag.TagValue for tag in tags if tag.TagKey}


def _parse_billing_date(transaction_time: Optional[str]) -> Optional[str]:
    """Extract the YYYY-MM-DD date from a Tencent transaction timestamp."""
    if not transaction_time:
        return None
    return transaction_time[:10]


def _normalize_subscription_type(billing_mode: Optional[str]) -> Optional[str]:
    """Map Tencent billing modes onto the common vocabulary."""
    if not billing_mode:
        return None
    return _SUBSCRIPTION_TYPE_MAP.get(billing_mode, billing_mode)


def _to_billing_item(
    item: Union["BillDetailItem", "BillResourceSummaryItem"],
    billing_cycle: str,
    billing_date: Optional[str] = None,
    usage: Optional[str] = None,
) -> BillingItem:
    """Map fields shared by Tencent bill items onto the common BillingItem.

    The Tencent payload does not carry the billing cycle on the line item,
    so the caller supplies the cycle it requested. Tencent has no account
    display name, so ``account_name`` stays ``None``.
    """
    return BillingItem(
        billing_cycle=billing_cycle,
        billing_date=billing_date,
        product_name=item.ProductName or "",
        product_code=None,
        instance_id=item.InstanceId,
        amount=_parse_amount(item.TotalCost),
        currency=item.Currency,
        tags=_parse_tags(item.Tags),
        region=item.Region,
        usage=usage,
        subscription_type=_normalize_subscription_type(item.BillingMode),
        account_id=item.PayerAccountId,
        account_name=None,
    )


class TagItem(BaseModel):
    """Resource tag key-value pair."""

    TagKey: str
    TagValue: str


class BillDetailItem(BaseModel):
    """Individual bill detail record from DescribeBillDetail."""

    PayerAccountId: Optional[str] = None
    OwnerAccountId: Optional[str] = None
    OperatorAccountId: Optional[str] = None
    ProductName: Optional[str] = None
    SubProductName: Optional[str] = None
    BillingMode: Optional[str] = None
    ProjectName: Optional[str] = None
    Region: Optional[str] = None
    AvailabilityZone: Optional[str] = None
    InstanceId: Optional[str] = None
    InstanceName: Optional[str] = None
    TransactionType: Optional[str] = None
    TransactionId: Optional[str] = None
    TransactionTime: Optional[str] = None
    UsageStartTime: Optional[str] = None
    UsageEndTime: Optional[str] = None
    ComponentType: Optional[str] = None
    ComponentName: Optional[str] = None
    ComponentListPrice: Optional[str] = None
    ComponentPriceMeasurementUnit: Optional[str] = None
    ComponentUsage: Optional[str] = None
    ComponentUsageUnit: Optional[str] = None
    UsageDuration: Optional[str] = None
    DurationUnit: Optional[str] = None
    OriginalCost: Optional[str] = None
    TotalCost: Optional[str] = None
    Currency: Optional[str] = None
    Tags: Optional[List[TagItem]] = None

    def to_billing_item(self, billing_cycle: str) -> BillingItem:
        """Normalize this item to the provider-neutral :class:`BillingItem`.

        Args:
            billing_cycle: Billing month in YYYY-MM format. The Tencent
                payload does not carry the cycle on the line item, so the
                caller supplies the cycle it requested.

        Returns:
            Normalized billing item.
        """
        return _to_billing_item(
            self,
            billing_cycle=billing_cycle,
            billing_date=_parse_billing_date(self.TransactionTime),
            usage=self.ComponentUsage,
        )


class DescribeBillDetailData(BaseModel):
    """Response data wrapper for DescribeBillDetail."""

    DetailSet: List[BillDetailItem] = []
    Total: Optional[int] = None
    Context: Optional[str] = None


class DescribeBillDetailResponse(BaseModel):
    """Top-level response for DescribeBillDetail."""

    DetailSet: List[BillDetailItem] = []
    Total: Optional[int] = None
    Context: Optional[str] = None
    RequestId: Optional[str] = None


class BillResourceSummaryItem(BaseModel):
    """Resource-level cost summary from DescribeBillResourceSummary."""

    PayerAccountId: Optional[str] = None
    OwnerAccountId: Optional[str] = None
    OperatorAccountId: Optional[str] = None
    ProductName: Optional[str] = None
    BillingMode: Optional[str] = None
    ProjectName: Optional[str] = None
    Region: Optional[str] = None
    AvailabilityZone: Optional[str] = None
    InstanceId: Optional[str] = None
    InstanceName: Optional[str] = None
    OriginalCost: Optional[str] = None
    TotalCost: Optional[str] = None
    Currency: Optional[str] = None
    Tags: Optional[List[TagItem]] = None

    def to_billing_item(self, billing_cycle: str) -> BillingItem:
        """Normalize this item to the provider-neutral :class:`BillingItem`.

        The resource summary carries no transaction timestamp or usage, so
        those fields stay ``None``.

        Args:
            billing_cycle: Billing month in YYYY-MM format, supplied by the
                caller because the Tencent payload does not carry it.

        Returns:
            Normalized billing item.
        """
        return _to_billing_item(self, billing_cycle=billing_cycle)


class DescribeBillResourceSummaryData(BaseModel):
    """Response data wrapper for DescribeBillResourceSummary."""

    ResourceSummarySet: List[BillResourceSummaryItem] = []
    Total: Optional[int] = None


class DescribeBillResourceSummaryResponse(BaseModel):
    """Top-level response for DescribeBillResourceSummary."""

    ResourceSummarySet: List[BillResourceSummaryItem] = []
    Total: Optional[int] = None
    RequestId: Optional[str] = None


class BillSummaryByProductItem(BaseModel):
    """Product-level cost summary."""

    ProductName: Optional[str] = None
    ProductCode: Optional[str] = None
    OriginalCost: Optional[str] = None
    TotalCost: Optional[str] = None
    RealTotalCost: Optional[str] = None
    CashPayAmount: Optional[str] = None
    IncentivePayAmount: Optional[str] = None
    VoucherPayAmount: Optional[str] = None
    TransferPayAmount: Optional[str] = None
    Currency: Optional[str] = None

    def to_billing_item(self, billing_cycle: str) -> BillingItem:
        """Normalize this item to the provider-neutral :class:`BillingItem`.

        The product summary is aggregated per product, so it carries no
        instance, region, tags, usage or charging mode.

        Args:
            billing_cycle: Billing month in YYYY-MM format, supplied by the
                caller because the Tencent payload does not carry it.

        Returns:
            Normalized billing item.
        """
        return BillingItem(
            billing_cycle=billing_cycle,
            product_name=self.ProductName or "",
            product_code=self.ProductCode,
            amount=_parse_amount(self.TotalCost),
            currency=self.Currency,
        )


class DescribeBillSummaryByProductResponse(BaseModel):
    """Top-level response for DescribeBillSummaryByProduct."""

    SummaryDetail: List[BillSummaryByProductItem] = []
    Total: Optional[int] = None
    RequestId: Optional[str] = None


class AccountBalanceItem(BaseModel):
    """Account balance information."""

    Balance: Optional[float] = None
    CashAccountBalance: Optional[float] = None
    CreditBalance: Optional[float] = None
    RealBalance: Optional[float] = None
    FrozenAmount: Optional[float] = None
    AvailableAmount: Optional[float] = None
    Currency: Optional[str] = None
