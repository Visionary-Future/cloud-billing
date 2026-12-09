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
