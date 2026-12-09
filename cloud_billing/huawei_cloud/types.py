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

"""Pydantic models for Huawei Cloud BSS/CES/TMS API responses."""

from typing import Dict, List, Optional

from pydantic import BaseModel, Field, field_validator

from cloud_billing.common.models import BillingItem, ResourceTagItem, UsageItem
from cloud_billing.common.utils import to_iso_timestamp


class MonthlyBillItem(BaseModel):
    """A single bill line item from the monthly bill summary (BillSumRecordInfoV2)."""

    bill_cycle: str
    consume_amount: float = 0.0
    cash_amount: Optional[float] = 0.0
    credit_amount: Optional[float] = 0.0
    coupon_amount: Optional[float] = 0.0
    debt_amount: Optional[float] = 0.0
    flexipurchase_coupon_amount: Optional[float] = 0.0
    stored_value_card_amount: Optional[float] = 0.0
    writeoff_amount: Optional[float] = 0.0
    service_type_code: Optional[str] = None
    service_type_name: Optional[str] = None
    resource_type_code: Optional[str] = None
    resource_type_name: Optional[str] = None
    customer_id: Optional[str] = None
    account_name: Optional[str] = None
    bill_type: Optional[int] = None
    charging_mode: Optional[int] = None
    measure_id: Optional[int] = None
    official_amount: Optional[float] = 0.0
    official_discount_amount: Optional[float] = 0.0
    truncated_amount: Optional[float] = 0.0

    @field_validator(
        "consume_amount",
        "cash_amount",
        "credit_amount",
        "coupon_amount",
        "debt_amount",
        "flexipurchase_coupon_amount",
        "stored_value_card_amount",
        "writeoff_amount",
        "official_amount",
        "official_discount_amount",
        "truncated_amount",
        mode="before",
    )
    @classmethod
    def parse_float(cls, v):
        if v is None or v == "":
            return 0.0
        return float(v)

    def to_billing_item(self, currency: str = "CNY") -> BillingItem:
        """Normalize this Huawei bill row to the common BillingItem model.

        The monthly summary is aggregated per service type, so it carries no
        instance id and no resource tags at this granularity.
        """
        return BillingItem(
            billing_cycle=self.bill_cycle,
            product_name=self.service_type_name or self.resource_type_name,
            instance_id=None,
            amount=self.consume_amount,
            currency=currency,
        )


class MonthlyBillResponse(BaseModel):
    """Wrapper for the ShowCustomerMonthlySum API response."""

    bill_sums: List[MonthlyBillItem] = []
    total_count: int = 0
    currency: str = "CNY"


class CesDatapoint(BaseModel):
    """One CES metric datapoint (Datapoint in the CES API)."""

    max: Optional[float] = None
    min: Optional[float] = None
    average: Optional[float] = None
    sum: Optional[float] = None
    variance: Optional[float] = None
    timestamp: Optional[int] = None
    unit: Optional[str] = None


class CesMetricData(BaseModel):
    """One metric series returned by BatchListMetricData (BatchMetricData)."""

    namespace: Optional[str] = None
    metric_name: Optional[str] = None
    unit: Optional[str] = None
    dimensions: List[Dict[str, str]] = Field(default_factory=list)
    datapoints: List[CesDatapoint] = Field(default_factory=list)

    def to_usage_items(
        self,
        statistic: str = "average",
        region_id: Optional[str] = None,
    ) -> List[UsageItem]:
        """Normalize the datapoints of this series to UsageItem objects.

        The ``dimensions`` list carries ``{"name": ..., "value": ...}``
        entries; the first value becomes the instance id when present.
        """
        instance_id = next(
            (dim.get("value") for dim in self.dimensions if dim.get("name") == "instance_id"),
            None,
        )
        if instance_id is None:
            instance_id = next(
                (dim.get("value") for dim in self.dimensions if dim.get("value") is not None),
                None,
            )

        return [
            UsageItem(
                metric_name=self.metric_name or "",
                namespace=self.namespace,
                instance_id=instance_id,
                region=region_id,
                timestamp=to_iso_timestamp(datapoint.timestamp),
                value=getattr(datapoint, statistic, None),
                statistic=statistic,
                unit=datapoint.unit or self.unit,
            )
            for datapoint in self.datapoints
        ]


class CesBatchMetricDataResponse(BaseModel):
    """Wrapper for the BatchListMetricData API response."""

    metrics: List[CesMetricData] = Field(default_factory=list)


class TmsTagVo(BaseModel):
    """One resource tag from the TMS ShowResourceTag API."""

    key: str
    value: Optional[str] = None


class TmsShowResourceTagResponse(BaseModel):
    """Wrapper for the TMS ShowResourceTag API response."""

    tags: List[TmsTagVo] = Field(default_factory=list)

    def to_resource_tag_item(self, resource_id: str) -> ResourceTagItem:
        """Normalize the tag list to the provider-neutral :class:`ResourceTagItem`."""
        return ResourceTagItem(
            resource_id=resource_id,
            tags={tag.key: tag.value or "" for tag in self.tags},
        )
