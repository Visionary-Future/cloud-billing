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

"""Unit tests for the common BillingItem model."""

import pytest
from pydantic import ValidationError

from cloud_billing.common import BillingItem


class TestBillingItem:
    def test_minimal_item(self):
        item = BillingItem(billing_cycle="2025-12")
        assert item.billing_cycle == "2025-12"
        assert item.product is None
        assert item.instance_id is None
        assert item.amount == 0.0
        assert item.currency == "CNY"
        assert item.tags == {}

    def test_full_item(self):
        item = BillingItem(
            billing_cycle="2025-12",
            product="弹性云服务器",
            instance_id="i-abc123",
            amount=100.5,
            currency="USD",
            tags={"env": "prod"},
        )
        assert item.product == "弹性云服务器"
        assert item.instance_id == "i-abc123"
        assert item.amount == 100.5
        assert item.currency == "USD"
        assert item.tags == {"env": "prod"}

    def test_billing_cycle_required(self):
        with pytest.raises(ValidationError):
            BillingItem()

    def test_invalid_billing_cycle_format(self):
        with pytest.raises(ValidationError, match="Invalid billing cycle format"):
            BillingItem(billing_cycle="202512")

    def test_amount_coerces_strings(self):
        item = BillingItem(billing_cycle="2025-12", amount="12.5")
        assert item.amount == 12.5
        assert isinstance(item.amount, float)

    def test_amount_none_becomes_zero(self):
        item = BillingItem(billing_cycle="2025-12", amount=None)
        assert item.amount == 0.0

    def test_tags_default_is_per_instance(self):
        first = BillingItem(billing_cycle="2025-12")
        second = BillingItem(billing_cycle="2025-12")
        first.tags["env"] = "prod"
        assert second.tags == {}
