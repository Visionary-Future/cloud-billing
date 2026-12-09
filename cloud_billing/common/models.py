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

"""Provider-neutral billing models shared by all cloud vendor adapters."""

import re
from typing import Dict, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator


class BillingItem(BaseModel):
    """A single bill line item normalized across cloud providers.

    Every provider's bill rows normalize to this shape so callers can
    consume billing data from any cloud with one code path. Fields that a
    provider does not report stay ``None`` (or default values for ``amount``
    and ``tags``).
    """

    model_config = ConfigDict(frozen=True)

    billing_cycle: str
    """Billing month in YYYY-MM format."""

    billing_date: Optional[str] = None
    """Day within the cycle in YYYY-MM-DD format (daily granularity only)."""

    product_name: Optional[str] = None
    """Human-readable product name, e.g. ``ECS``. ``None`` when the provider
    does not report one."""

    product_code: Optional[str] = None
    """Provider product code, e.g. ``ecs``."""

    instance_id: Optional[str] = None
    """Resource instance identifier."""

    amount: float = 0.0
    """Bill amount for the line item as reported by the provider."""

    currency: Optional[str] = None
    """Currency code of ``amount``, e.g. ``CNY``. ``None`` when the provider
    does not report currency per line item."""

    tags: Dict[str, str] = Field(default_factory=dict)
    """Resource tags as key-value pairs. Empty when the provider reports none."""

    region: Optional[str] = None
    """Region where the resource runs."""

    usage: Optional[str] = None
    """Metered usage of the line item."""

    usage_unit: Optional[str] = None
    """Unit of ``usage``, e.g. ``h`` or ``GB``."""

    subscription_type: Optional[str] = None
    """Charging mode, e.g. ``Subscription`` / ``PayAsYouGo``."""

    account_id: Optional[str] = None
    """Provider account ID that owns the resource."""

    account_name: Optional[str] = None
    """Provider account display name."""

    @field_validator("billing_cycle")
    @classmethod
    def validate_billing_cycle(cls, value: str) -> str:
        if not re.match(r"^\d{4}-\d{2}$", value):
            raise ValueError(f"Invalid billing cycle format: {value}, expected YYYY-MM")
        return value

    @field_validator("amount", mode="before")
    @classmethod
    def parse_amount(cls, value) -> float:
        if value is None or value == "":
            return 0.0
        return float(value)


class BudgetItem(BaseModel):
    """A single budget normalized across cloud providers.

    Budgets are *pulled* from each provider's cost center; this model only
    carries what the provider reports. Comparing actual spend against the
    limit is the caller's business.
    """

    model_config = ConfigDict(frozen=True)

    budget_name: Optional[str] = None
    """Budget display name, e.g. ``2025 annual budget``."""

    budget_type: Optional[str] = None
    """Provider budget type, e.g. ``cost`` or ``usage``."""

    cycle_type: Optional[str] = None
    """Budget period unit, e.g. ``MONTHLY`` / ``QUARTERLY`` / ``YEARLY``."""

    period_begin: Optional[str] = None
    """Start of the budget period as reported by the provider."""

    period_end: Optional[str] = None
    """End of the budget period as reported by the provider."""

    budget_limit: Optional[float] = None
    """Budgeted amount."""

    actual_spend: Optional[float] = None
    """Consumed amount so far, as reported by the provider."""

    forecast_spend: Optional[float] = None
    """Provider forecast of total spend for the period, when reported."""

    currency: Optional[str] = None
    """Currency of ``budget_limit`` and ``actual_spend``."""

    status: Optional[str] = None
    """Provider budget status, e.g. ``notOverdue`` / ``ACTIVE``."""

    account_id: Optional[str] = None
    """Provider account ID the budget belongs to."""


class UsageItem(BaseModel):
    """One usage metric datapoint normalized across cloud providers.

    Usage is metered resource consumption (CPU, memory, traffic, storage,
    request counts) — not money. One item is one datapoint of one statistic;
    providers report different statistic sets, so ``statistic`` records which
    one ``value`` is.
    """

    model_config = ConfigDict(frozen=True)

    metric_name: str
    """Metric name, e.g. ``CPUUtilization``."""

    namespace: Optional[str] = None
    """Provider metric namespace, e.g. ``acs_ecs_dashboard`` / ``AWS/EC2``."""

    instance_id: Optional[str] = None
    """Resource instance the datapoint belongs to."""

    region: Optional[str] = None
    """Region where the resource runs."""

    timestamp: Optional[str] = None
    """Datapoint time as ISO 8601 UTC, e.g. ``2025-12-01T00:00:00Z``."""

    value: float = 0.0
    """Datapoint value for ``statistic``."""

    statistic: Optional[str] = None
    """Which statistic ``value`` is, e.g. ``Average`` / ``Maximum``."""

    unit: Optional[str] = None
    """Unit of ``value``, e.g. ``%`` or ``Bytes``."""

    @field_validator("value", mode="before")
    @classmethod
    def parse_value(cls, value) -> float:
        if value is None or value == "":
            return 0.0
        return float(value)


class ResourceTagItem(BaseModel):
    """Tags of one resource normalized across cloud providers.

    Tags are the raw key-value labels a provider stores on a resource; they
    are the caller's base data for cost attribution. Nothing here is derived
    or analyzed.
    """

    model_config = ConfigDict(frozen=True)

    resource_id: str
    """Provider resource identifier, e.g. an instance ID or full ARN."""

    resource_type: Optional[str] = None
    """Provider resource type, e.g. ``cvm`` / ``instance``."""

    region: Optional[str] = None
    """Region where the resource runs."""

    tags: Dict[str, str] = Field(default_factory=dict)
    """Resource tags as key-value pairs. Empty when the provider reports none."""

    account_id: Optional[str] = None
    """Provider account ID that owns the resource."""

    @field_validator("tags", mode="before")
    @classmethod
    def parse_tags(cls, value) -> Dict[str, str]:
        if not value:
            return {}
        if isinstance(value, dict):
            return {
                str(k): str(v) if v is not None else ""
                for k, v in value.items()
                if k is not None
            }
        if isinstance(value, list):
            result: Dict[str, str] = {}
            for entry in value:
                if isinstance(entry, dict) and entry.get("Key") is not None:
                    result[str(entry["Key"])] = str(entry.get("Value") or "")
            return result
        return {}
