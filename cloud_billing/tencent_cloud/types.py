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

"""Pydantic models for Tencent Cloud Billing/Monitor/Tag API responses."""

from typing import Dict, List, Optional, Union

from pydantic import BaseModel, Field

from cloud_billing.common.models import BillingItem, BudgetItem, ResourceTagItem, UsageItem
from cloud_billing.common.utils import to_iso_timestamp

# Tencent billing modes mapped to the vocabulary used across vendors
# (e.g. Alibaba reports ``Subscription`` / ``PayAsYouGo``).
_SUBSCRIPTION_TYPE_MAP = {
    "prePay": "Subscription",
    "riPay": "Subscription",
    "postPay": "PayAsYouGo",
}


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
    usage_unit: Optional[str] = None,
) -> BillingItem:
    """Map fields shared by Tencent bill items onto the common BillingItem.

    The Tencent payload does not carry the billing cycle on the line item,
    so the caller supplies the cycle it requested. Tencent has no account
    display name, so ``account_name`` stays ``None``. ``amount`` passes the
    raw ``TotalCost`` string through; the common model parses it to float.
    """
    return BillingItem(
        billing_cycle=billing_cycle,
        billing_date=billing_date,
        product_name=item.ProductName,
        product_code=None,
        instance_id=item.InstanceId,
        amount=item.TotalCost,
        currency=item.Currency,
        tags=_parse_tags(item.Tags),
        region=item.Region,
        usage=usage,
        usage_unit=usage_unit,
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
            usage_unit=self.ComponentUsageUnit,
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
            product_name=self.ProductName,
            product_code=self.ProductCode,
            amount=self.TotalCost,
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


class BudgetRecord(BaseModel):
    """One budget record from DescribeBudget (BudgetExtend)."""

    BudgetId: Optional[str] = None
    BudgetName: Optional[str] = None
    BudgetQuota: Optional[float] = None
    CycleType: Optional[str] = None
    BillType: Optional[str] = None
    FeeType: Optional[str] = None
    PeriodBegin: Optional[str] = None
    PeriodEnd: Optional[str] = None
    BudgetStatus: Optional[str] = None
    MoneyStatus: Optional[int] = None
    RealCost: Optional[float] = None
    ForecastProgress: Optional[str] = None

    def to_budget_item(self) -> BudgetItem:
        """Normalize this record to the provider-neutral :class:`BudgetItem`."""
        return BudgetItem(
            budget_name=self.BudgetName,
            budget_type=self.FeeType,
            cycle_type=self.CycleType,
            period_begin=self.PeriodBegin,
            period_end=self.PeriodEnd,
            budget_limit=self.BudgetQuota,
            actual_spend=self.RealCost,
            status=self.BudgetStatus,
        )


class BudgetInfoPage(BaseModel):
    """Paged budget data returned by DescribeBudget (DataForBudgetInfoPage)."""

    Pages: Optional[int] = None
    Size: Optional[int] = None
    Total: Optional[int] = None
    Current: Optional[int] = None
    Records: List[BudgetRecord] = Field(default_factory=list)


class DescribeBudgetResponse(BaseModel):
    """Top-level response for DescribeBudget."""

    Data: BudgetInfoPage
    Message: Optional[str] = None
    Code: Optional[int] = None
    RequestId: Optional[str] = None


class MonitorDimension(BaseModel):
    """One dimension of a monitor datapoint (Dimension)."""

    Name: str
    Value: Optional[str] = None


class MonitorDataPoint(BaseModel):
    """One monitor series from GetMonitorData (DataPoint)."""

    Dimensions: List[MonitorDimension] = Field(default_factory=list)
    Timestamps: List[int] = Field(default_factory=list)
    Values: List[float] = Field(default_factory=list)

    def to_usage_items(
        self,
        metric_name: str,
        namespace: Optional[str] = None,
        region: Optional[str] = None,
    ) -> List[UsageItem]:
        """Expand this series into one UsageItem per timestamp.

        GetMonitorData returns raw metric values (no statistic dimension), so
        ``statistic`` stays ``None`` on the normalized items.
        """
        instance_id = None
        for dim in self.Dimensions:
            if dim.Name.lower() in ("instanceid", "instance_id", "uninstanceid"):
                instance_id = dim.Value
                break

        return [
            UsageItem(
                metric_name=metric_name,
                namespace=namespace,
                instance_id=instance_id,
                region=region,
                timestamp=to_iso_timestamp(timestamp, unit="s"),
                value=value,
            )
            for timestamp, value in zip(self.Timestamps, self.Values)
        ]


class GetMonitorDataResponse(BaseModel):
    """Top-level response for GetMonitorData."""

    DataPoints: List[MonitorDataPoint] = Field(default_factory=list)
    Period: Optional[int] = None
    MetricName: Optional[str] = None
    StartTime: Optional[str] = None
    EndTime: Optional[str] = None
    RequestId: Optional[str] = None


class TagResourceRecord(BaseModel):
    """One resource-tag pair from DescribeResourceTagsByResourceIds (TagResource)."""

    TagKey: Optional[str] = None
    TagValue: Optional[str] = None
    ResourceId: Optional[str] = None
    ServiceType: Optional[str] = None
    Category: Optional[str] = None


class DescribeResourceTagsResponse(BaseModel):
    """Top-level response for DescribeResourceTagsByResourceIds."""

    TotalCount: Optional[int] = None
    Offset: Optional[int] = None
    Limit: Optional[int] = None
    Tags: List[TagResourceRecord] = Field(default_factory=list)
    RequestId: Optional[str] = None

    def to_resource_tag_items(self) -> List[ResourceTagItem]:
        """Group the flat resource-tag pairs into one item per resource."""
        grouped: Dict[str, Dict[str, str]] = {}
        service_types: Dict[str, str] = {}
        for record in self.Tags:
            if not record.ResourceId:
                continue
            grouped.setdefault(record.ResourceId, {})
            service_types.setdefault(record.ResourceId, record.ServiceType or "")
            if record.TagKey:
                grouped[record.ResourceId][record.TagKey] = record.TagValue or ""
        return [
            ResourceTagItem(
                resource_id=resource_id,
                resource_type=service_types.get(resource_id) or None,
                tags=tags,
            )
            for resource_id, tags in grouped.items()
        ]
