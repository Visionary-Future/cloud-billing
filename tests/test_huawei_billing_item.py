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

"""Unit tests for the Huawei adapter to the common BillingItem model."""

from unittest.mock import MagicMock, patch

import pytest

from cloud_billing.common import BillingItem
from cloud_billing.huawei_cloud.client import HuaweiCloudClient
from cloud_billing.huawei_cloud.types import MonthlyBillItem


def _make_bill_item(bill_cycle: str = "2025-12", consume_amount: float = 100.0) -> dict:
    return {
        "bill_cycle": bill_cycle,
        "consume_amount": consume_amount,
        "service_type_code": "hws.service.type.ec2",
        "service_type_name": "弹性云服务器",
        "resource_type_code": "hws.resource.type.vm",
        "resource_type_name": "云主机",
    }


def _make_mock_sdk_response(items: list, total_count: int = 1, currency: str = "CNY") -> MagicMock:
    resp = MagicMock()
    resp.to_dict.return_value = {
        "bill_sums": items,
        "total_count": total_count,
        "currency": currency,
    }
    return resp


@pytest.fixture
def client():
    with patch("cloud_billing.huawei_cloud.client.BssClient") as mock_bss_cls:
        mock_bss = MagicMock()
        mock_bss_cls.new_builder.return_value.with_http_config.return_value.with_credentials.return_value.with_endpoint.return_value.build.return_value = (
            mock_bss
        )
        return HuaweiCloudClient(
            access_key="test-ak",
            secret_key="test-sk",
            domain_id="domain-123",
            region_id="cn-east-3",
        )


class TestToBillingItem:
    def test_maps_canonical_fields(self):
        item = MonthlyBillItem.model_validate(_make_bill_item())
        billing_item = item.to_billing_item(currency="USD")

        assert isinstance(billing_item, BillingItem)
        assert billing_item.billing_cycle == "2025-12"
        assert billing_item.product_name == "弹性云服务器"
        assert billing_item.instance_id is None
        assert billing_item.amount == 100.0
        assert billing_item.currency == "USD"
        assert billing_item.tags == {}

    def test_product_falls_back_to_resource_type_name(self):
        raw = _make_bill_item()
        raw["service_type_name"] = None
        item = MonthlyBillItem.model_validate(raw)
        assert item.to_billing_item().product_name == "云主机"

    def test_product_none_when_both_names_missing(self):
        raw = _make_bill_item()
        raw["service_type_name"] = None
        raw["resource_type_name"] = None
        item = MonthlyBillItem.model_validate(raw)
        assert item.to_billing_item().product_name is None


class TestQueryMonthlyBills:
    def test_single_page(self, client):
        mock_resp = _make_mock_sdk_response([_make_bill_item("2025-12", 100.0)], total_count=1, currency="USD")
        client._bss_client.show_customer_monthly_sum.return_value = mock_resp

        result, error = client.query_monthly_bills("2025-12")
        assert error is None
        assert len(result) == 1
        assert isinstance(result[0], BillingItem)
        assert result[0].billing_cycle == "2025-12"
        assert result[0].product_name == "弹性云服务器"
        assert result[0].amount == 100.0
        assert result[0].currency == "USD"

    def test_multi_page(self, client):
        page1 = [_make_bill_item("2025-12", float(i)) for i in range(100)]
        page2 = [_make_bill_item("2025-12", float(i + 100)) for i in range(100)]

        client._bss_client.show_customer_monthly_sum.side_effect = [
            _make_mock_sdk_response(page1, total_count=200),
            _make_mock_sdk_response(page2, total_count=200),
        ]

        result, error = client.query_monthly_bills("2025-12")
        assert error is None
        assert len(result) == 200
        assert all(isinstance(item, BillingItem) for item in result)

    def test_empty_result(self, client):
        client._bss_client.show_customer_monthly_sum.return_value = _make_mock_sdk_response([], total_count=0)

        result, error = client.query_monthly_bills("2025-12")
        assert error is None
        assert result == []

    def test_invalid_billing_cycle(self, client):
        result, error = client.query_monthly_bills("bad-cycle")
        assert result is None
        assert error is not None

    def test_sdk_exception(self, client):
        client._bss_client.show_customer_monthly_sum.side_effect = RuntimeError("API error")

        result, error = client.query_monthly_bills("2025-12")
        assert result is None
        assert "API error" in error

    def test_default_currency_is_cny(self, client):
        mock_resp = _make_mock_sdk_response([_make_bill_item()], total_count=1, currency="CNY")
        client._bss_client.show_customer_monthly_sum.return_value = mock_resp

        result, error = client.query_monthly_bills("2025-12")
        assert error is None
        assert result[0].currency == "CNY"

    def test_malformed_row_returns_error_not_exception(self, client):
        # MonthlyBillItem has no bill_cycle validation, so a malformed row
        # passes the SDK model but fails BillingItem validation. The public
        # method must return (None, error) instead of raising.
        mock_resp = _make_mock_sdk_response([_make_bill_item("2025/12")], total_count=1)
        client._bss_client.show_customer_monthly_sum.return_value = mock_resp

        result, error = client.query_monthly_bills("2025-12")
        assert result is None
        assert error is not None
        assert "Invalid billing cycle format" in error
