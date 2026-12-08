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

"""Provider-agnostic billing models shared by all cloud provider adapters."""

import re
from typing import Dict, Optional

from pydantic import BaseModel, Field, field_validator


class BillingItem(BaseModel):
    """Canonical bill line item every provider normalizes its responses into.

    Field semantics:
        billing_cycle: bill period in YYYY-MM format.
        product: human-readable product/service name.
        instance_id: resource instance id when the provider reports
            per-instance granularity; None for aggregated rows.
        amount: payable amount in the billing currency.
        currency: billing currency code (e.g. "CNY", "USD").
        tags: resource tags, empty when the provider does not expose them.
    """

    billing_cycle: str
    product: Optional[str] = None
    instance_id: Optional[str] = None
    amount: float = 0.0
    currency: str = "CNY"
    tags: Dict[str, str] = Field(default_factory=dict)

    @field_validator("billing_cycle")
    @classmethod
    def validate_billing_cycle(cls, v: str) -> str:
        if not re.match(r"^\d{4}-\d{2}$", v):
            raise ValueError(f"Invalid billing cycle format: {v}, expected YYYY-MM")
        return v

    @field_validator("amount", mode="before")
    @classmethod
    def parse_amount(cls, v) -> float:
        if v is None or v == "":
            return 0.0
        return float(v)
