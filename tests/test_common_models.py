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

"""Unit tests for the provider-neutral BillingItem model."""

import pytest
from pydantic import ValidationError

from cloud_billing import BillingItem as TopLevelBillingItem
from cloud_billing.common.models import BillingItem


class TestBillingItemConstruction:
    def test_minimal_fields_required(self):
        item = BillingItem(billing_cycle="2025-12", product_name="ECS")

        assert item.billing_cycle == "2025-12"
        assert item.product_name == "ECS"
        # Everything else falls back to defaults.
        assert item.billing_date is None
        assert item.product_code is None
        assert item.instance_id is None
        assert item.amount == 0.0
        assert item.currency is None
        assert item.tags == {}
        assert item.region is None
        assert item.usage is None
        assert item.usage_unit is None
        assert item.subscription_type is None
        assert item.account_id is None
        assert item.account_name is None

    def test_missing_billing_cycle_raises(self):
        with pytest.raises(ValidationError):
            BillingItem(product_name="ECS")

    def test_product_name_defaults_to_none(self):
        assert BillingItem(billing_cycle="2025-12").product_name is None

    def test_invalid_billing_cycle_format_raises(self):
        with pytest.raises(ValidationError, match="Invalid billing cycle format"):
            BillingItem(billing_cycle="202512", product_name="ECS")

    def test_amount_coerces_strings(self):
        item = BillingItem(billing_cycle="2025-12", product_name="ECS", amount="12.5")
        assert item.amount == 12.5
        assert isinstance(item.amount, float)

    def test_amount_none_becomes_zero(self):
        item = BillingItem(billing_cycle="2025-12", product_name="ECS", amount=None)
        assert item.amount == 0.0

    def test_full_construction(self):
        item = BillingItem(
            billing_cycle="2025-12",
            billing_date="2025-12-01",
            product_name="ECS",
            product_code="ecs",
            instance_id="i-bp1234567890",
            amount=100.5,
            currency="CNY",
            tags={"Environment": "PROD"},
            region="cn-hangzhou",
            usage="24",
            usage_unit="h",
            subscription_type="PayAsYouGo",
            account_id="123456",
            account_name="test-account",
        )

        assert item.amount == 100.5
        assert item.currency == "CNY"
        assert item.tags == {"Environment": "PROD"}
        assert item.region == "cn-hangzhou"
        assert item.instance_id == "i-bp1234567890"


class TestBillingItemBehavior:
    def test_tags_default_not_shared_between_instances(self):
        first = BillingItem(billing_cycle="2025-12", product_name="ECS")
        second = BillingItem(billing_cycle="2025-12", product_name="RDS")

        first.tags["Environment"] = "PROD"

        assert second.tags == {}

    def test_model_is_frozen(self):
        item = BillingItem(billing_cycle="2025-12", product_name="ECS")

        with pytest.raises(ValidationError):
            item.product_name = "RDS"

    def test_json_roundtrip(self):
        item = BillingItem(
            billing_cycle="2025-12",
            product_name="ECS",
            instance_id="i-bp1234567890",
            amount=100.5,
            currency="CNY",
            tags={"Environment": "PROD"},
        )

        restored = BillingItem.model_validate_json(item.model_dump_json())

        assert restored == item


class TestBillingItemExport:
    def test_exported_from_package_root(self):
        assert TopLevelBillingItem is BillingItem
