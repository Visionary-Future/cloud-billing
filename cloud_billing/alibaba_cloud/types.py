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

import logging
from enum import Enum
from typing import Dict, List, Optional, Union

from pydantic import BaseModel, Field, field_validator

from cloud_billing.common.models import BillingItem, BudgetItem, ResourceTagItem

from .utils import parse_aliyun_tag

log = logging.getLogger(__name__)


class SUBSCRIPTION_TYPE(Enum):
    SUBSCRIPTION = "Subscription"
    PAYASYOUGO = "PayAsYouGo"


class QueryInstanceBillItem(BaseModel):
    AfterDiscountAmount: Optional[float] = 0.0
    InstanceSpec: str
    ProductName: str
    InstanceID: str
    BillAccountID: str
    DeductedByCashCoupons: Optional[float] = 0.0
    BillingDate: Optional[str]
    ListPriceUnit: Optional[str]
    PaymentAmount: Optional[float] = 0.0
    ListPrice: Optional[str]
    DeductedByPrepaidCard: Optional[float] = 0.0
    InvoiceDiscount: float
    Item: str
    SubscriptionType: str
    PretaxGrossAmount: float
    InstanceConfig: str
    Currency: str
    CommodityCode: str
    ItemName: str
    CostUnit: str
    ResourceGroup: str
    AdjustAmount: Optional[float] = 0.0
    BillingType: str
    DeductedByCoupons: Optional[float] = 0.0
    Usage: Optional[str]
    ProductDetail: str
    ProductCode: str
    Zone: Optional[str]
    ProductType: str
    OutstandingAmount: Optional[float] = 0.0
    BizType: Optional[str]
    BillingItem: Optional[str]
    NickName: Optional[str]
    PipCode: str
    IntranetIP: Optional[str]
    ServicePeriodUnit: str
    ServicePeriod: str
    DeductedByResourcePackage: Optional[str]
    UsageUnit: Optional[str]
    InternetIP: Optional[str]
    PretaxAmount: float
    OwnerID: str
    BillAccountName: str
    Region: str
    Tag: Optional[str]
    CashAmount: Optional[float] = 0.0

    def to_billing_item(self, billing_cycle: str) -> BillingItem:
        """Normalize this item to the provider-neutral :class:`BillingItem`.

        Args:
            billing_cycle: Billing month in YYYY-MM format. The Alibaba
                payload does not carry the cycle on the line item, so the
                caller supplies the cycle it requested.

        Returns:
            Normalized billing item.
        """
        return _to_billing_item(
            self,
            billing_cycle=billing_cycle,
            billing_date=self.BillingDate,
            currency=self.Currency or None,
            usage=self.Usage or None,
            usage_unit=self.UsageUnit or None,
        )


class QueryInstanceBillData(BaseModel):
    BillingCycle: str
    TotalCount: int
    AccountID: str
    NextToken: Optional[str] = None
    MaxResults: int
    Items: List[QueryInstanceBillItem]
    AccountName: str


class QueryInstanceBillResponse(BaseModel):
    Message: str
    RequestId: str
    Data: QueryInstanceBillData
    Code: str
    Success: bool


class AmortizedItem(BaseModel):
    CurrentAmortizationPretaxAmount: float
    RemainingAmortizationDeductedByCoupons: float
    ProductName: str
    PreviouslyAmortizedExpenditureAmount: float
    InstanceID: str
    BillAccountID: str
    ProductDetailCode: str
    PreviouslyAmortizedRoundDownDiscount: float
    AmortizationStatus: str
    DeductedByPrepaidCard: float
    SplitItemName: str
    SubscriptionType: str
    CurrentAmortizationDeductedByCashCoupons: float
    CostUnitCode: str
    RemainingAmortizationDeductedByPrepaidCard: float
    CostUnit: str
    DeductedByCoupons: float
    ProductCode: str
    BillOwnerID: str
    BizType: str
    PreviouslyAmortizedPretaxAmount: float
    IntranetIP: str
    CurrentAmortizationPretaxGrossAmount: float
    InternetIP: str
    RemainingAmortizationExpenditureAmount: float
    Region: str
    RemainingAmortizationInvoiceDiscount: float
    PreviouslyAmortizedDeductedByCashCoupons: float
    CurrentAmortizationDeductedByCoupons: float
    CurrentAmortizationRoundDownDiscount: float
    CurrentAmortizationExpenditureAmount: float
    RemainingAmortizationRoundDownDiscount: float
    PreviouslyAmortizedInvoiceDiscount: float
    DeductedByCashCoupons: float
    PreviouslyAmortizedDeductedByCoupons: float
    RemainingAmortizationDeductedByCashCoupons: float
    InvoiceDiscount: float
    SplitProductDetail: str
    CurrentAmortizationDeductedByPrepaidCard: float
    AmortizationPeriod: str
    PretaxGrossAmount: float
    PreviouslyAmortizedPretaxGrossAmount: float
    ResourceGroup: str
    SplitAccountName: str
    RoundDownDiscount: float
    ProductDetail: str
    ConsumePeriod: str
    Zone: str
    BillOwnerName: str
    SplitItemID: str
    RemainingAmortizationPretaxGrossAmount: float
    PretaxAmount: float
    CurrentAmortizationInvoiceDiscount: float
    ExpenditureAmount: float
    RemainingAmortizationPretaxAmount: float
    BillAccountName: str
    Tag: str
    PreviouslyAmortizedDeductedByPrepaidCard: float

    @field_validator("BillAccountID", mode="before")
    def parse_int(cls, value):
        return str(value)

    @field_validator("BillOwnerID", mode="before")
    def parse_bill_owner_id(cls, value):
        return str(value)

    def to_billing_item(self) -> BillingItem:
        """Normalize this item to the provider-neutral :class:`BillingItem`.

        The amortized payload carries no currency, billing date or usage
        fields, so those stay ``None``.

        Returns:
            Normalized billing item.
        """
        return _to_billing_item(self, billing_cycle=self.AmortizationPeriod)


class AmortizedDealedResponse(BaseModel):
    Items: List[AmortizedItem]
    AccountName: str
    AccountID: str


class AmortizedData(BaseModel):
    TotalCount: int
    AccountID: str
    NextToken: Optional[str] = None
    MaxResults: int
    Items: List[AmortizedItem]
    AccountName: str


class AmortizedResponse(BaseModel):
    RequestId: str
    Message: str
    Data: AmortizedData
    Code: str
    Success: bool


def _parse_tags(tag: Optional[str]) -> Dict[str, str]:
    """Parse an Alibaba tag string into a dict, tolerating malformed input."""
    if not tag:
        return {}
    try:
        return parse_aliyun_tag(tag)
    except ValueError:
        log.warning("Skipping malformed tag string: %r", tag)
        return {}


class CostBudgetInfo(BaseModel):
    """The ``Budget`` object inside a DescribeCostBudgetsSummary item."""

    BudgetCycleType: Optional[str] = None
    TotalBudgetAmount: Optional[float] = None
    BudgetMemo: Optional[str] = None


class BudgetCalculatedValues(BaseModel):
    """The ``CalculatedValues`` object inside a cost budget summary item."""

    ActualConsumeSum: Optional[float] = None
    ActualAddForecastedAmount: Optional[float] = None
    ActualAndBudgetComparison: Optional[float] = None


class BudgetConsumePeriod(BaseModel):
    """The ``ConsumePeriod`` object inside a cost budget summary item."""

    ConsumePeriodBegin: Optional[str] = None
    ConsumePeriodEnd: Optional[str] = None


class CostBudgetSummaryItem(BaseModel):
    """One cost budget summary item from DescribeCostBudgetsSummary."""

    BudgetName: str
    BudgetStatus: Optional[str] = None
    BudgetType: Optional[str] = None
    Budget: Optional[CostBudgetInfo] = None
    CalculatedValues: Optional[BudgetCalculatedValues] = None
    ConsumePeriod: Optional[BudgetConsumePeriod] = None

    def to_budget_item(self) -> BudgetItem:
        """Normalize this item to the provider-neutral :class:`BudgetItem`."""
        budget = self.Budget or CostBudgetInfo()
        calculated = self.CalculatedValues or BudgetCalculatedValues()
        period = self.ConsumePeriod or BudgetConsumePeriod()
        return BudgetItem(
            budget_name=self.BudgetName,
            budget_type=self.BudgetType,
            cycle_type=budget.BudgetCycleType,
            period_begin=period.ConsumePeriodBegin,
            period_end=period.ConsumePeriodEnd,
            budget_limit=budget.TotalBudgetAmount,
            actual_spend=calculated.ActualConsumeSum,
            forecast_spend=calculated.ActualAddForecastedAmount,
            status=self.BudgetStatus,
        )


class CostBudgetsSummaryData(BaseModel):
    NextToken: Optional[str] = None
    Items: List[CostBudgetSummaryItem] = Field(default_factory=list)


class CostBudgetsSummaryResponse(BaseModel):
    RequestId: str
    Message: str
    Data: CostBudgetsSummaryData
    Code: str
    Success: bool


class TagEntry(BaseModel):
    """One key-value tag on a resource."""

    Key: str
    Value: Optional[str] = None


class TagResourceEntry(BaseModel):
    """One resource and its tags from the TAG service ListTagResources."""

    ResourceARN: str
    Tags: List[TagEntry] = Field(default_factory=list)

    def to_resource_tag_item(self) -> ResourceTagItem:
        """Normalize this entry to the provider-neutral :class:`ResourceTagItem`."""
        return ResourceTagItem(
            resource_id=self.ResourceARN,
            tags={tag.Key: tag.Value or "" for tag in self.Tags},
        )


class ListTagResourcesResponse(BaseModel):
    NextToken: Optional[str] = None
    TagResources: List[TagResourceEntry] = Field(default_factory=list)
    RequestId: str


def _to_billing_item(
    item: Union[QueryInstanceBillItem, AmortizedItem],
    billing_cycle: str,
    billing_date: Optional[str] = None,
    currency: Optional[str] = None,
    usage: Optional[str] = None,
    usage_unit: Optional[str] = None,
) -> BillingItem:
    """Map fields shared by both Alibaba bill item types onto BillingItem."""
    return BillingItem(
        billing_cycle=billing_cycle,
        billing_date=billing_date,
        product_name=item.ProductName,
        product_code=item.ProductCode or None,
        instance_id=item.InstanceID or None,
        amount=item.PretaxAmount,
        currency=currency,
        tags=_parse_tags(item.Tag),
        region=item.Region or None,
        usage=usage,
        usage_unit=usage_unit,
        subscription_type=item.SubscriptionType or None,
        account_id=item.BillAccountID or None,
        account_name=item.BillAccountName or None,
    )
