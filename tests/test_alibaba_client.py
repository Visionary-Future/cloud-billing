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

"""Unit tests for AlibabaCloudClient."""

import json
from unittest.mock import MagicMock, patch

import pytest

from cloud_billing.alibaba_cloud.client import (
    DEFAULT_MAX_PAGE_SIZE,
    AlibabaCloudClient,
    PaginationParams,
)
from cloud_billing.alibaba_cloud.exceptions import APIError, InvalidResponseError
from cloud_billing.alibaba_cloud.types import AmortizedItem, QueryInstanceBillItem
from cloud_billing.common.models import BillingItem


def _make_bill_item(iid: str = "i-bp1234567890", product: str = "ECS") -> dict:
    return {
        "AfterDiscountAmount": 0.0,
        "InstanceSpec": "ecs.g7.xlarge",
        "ProductName": product,
        "InstanceID": iid,
        "BillAccountID": "123456",
        "DeductedByCashCoupons": 0.0,
        "BillingDate": "2025-12-01",
        "ListPriceUnit": "CNY",
        "PaymentAmount": 100.5,
        "ListPrice": "150.0",
        "DeductedByPrepaidCard": 0.0,
        "InvoiceDiscount": 0.0,
        "Item": product,
        "SubscriptionType": "PayAsYouGo",
        "PretaxGrossAmount": 100.5,
        "InstanceConfig": "4C8G",
        "Currency": "CNY",
        "CommodityCode": "ecs",
        "ItemName": product,
        "CostUnit": "",
        "ResourceGroup": "",
        "AdjustAmount": 0.0,
        "BillingType": "0",
        "DeductedByCoupons": 0.0,
        "Usage": "24",
        "ProductDetail": "",
        "ProductCode": "ecs",
        "Zone": "cn-hangzhou-i",
        "ProductType": "ecs",
        "OutstandingAmount": 0.0,
        "BizType": "",
        "BillingItem": product,
        "NickName": "",
        "PipCode": "ecs",
        "IntranetIP": "",
        "ServicePeriodUnit": "Hour",
        "ServicePeriod": "2025-12-01 00:00~2025-12-01 24:00",
        "DeductedByResourcePackage": "",
        "UsageUnit": "h",
        "InternetIP": "",
        "PretaxAmount": 100.5,
        "OwnerID": "123456",
        "BillAccountName": "test-account",
        "Region": "cn-hangzhou",
        "Tag": "",
        "CashAmount": 0.0,
    }


def _make_bill_response(items: list, next_token: str | None = None) -> dict:
    return {
        "Message": "Success",
        "RequestId": "test-request-id",
        "Data": {
            "BillingCycle": "2025-12",
            "TotalCount": len(items),
            "AccountID": "123456",
            "NextToken": next_token,
            "MaxResults": 100,
            "Items": items,
            "AccountName": "test-account",
        },
        "Code": "Success",
        "Success": True,
    }


def _make_amortized_item(instance_id: str = "i-amor-001") -> dict:
    return {
        "CurrentAmortizationPretaxAmount": 100.0,
        "RemainingAmortizationDeductedByCoupons": 0.0,
        "ProductName": "ECS",
        "PreviouslyAmortizedExpenditureAmount": 0.0,
        "InstanceID": instance_id,
        "BillAccountID": 123456,
        "ProductDetailCode": "ecs.g7",
        "PreviouslyAmortizedRoundDownDiscount": 0.0,
        "AmortizationStatus": "Amortized",
        "DeductedByPrepaidCard": 0.0,
        "SplitItemName": "",
        "SubscriptionType": "PayAsYouGo",
        "CurrentAmortizationDeductedByCashCoupons": 0.0,
        "CostUnitCode": "",
        "RemainingAmortizationDeductedByPrepaidCard": 0.0,
        "CostUnit": "",
        "DeductedByCoupons": 0.0,
        "ProductCode": "ecs",
        "BillOwnerID": 123456,
        "BizType": "",
        "PreviouslyAmortizedPretaxAmount": 0.0,
        "IntranetIP": "",
        "CurrentAmortizationPretaxGrossAmount": 100.0,
        "InternetIP": "",
        "RemainingAmortizationExpenditureAmount": 0.0,
        "Region": "cn-hangzhou",
        "RemainingAmortizationInvoiceDiscount": 0.0,
        "PreviouslyAmortizedDeductedByCashCoupons": 0.0,
        "CurrentAmortizationDeductedByCoupons": 0.0,
        "CurrentAmortizationRoundDownDiscount": 0.0,
        "CurrentAmortizationExpenditureAmount": 100.0,
        "RemainingAmortizationRoundDownDiscount": 0.0,
        "PreviouslyAmortizedInvoiceDiscount": 0.0,
        "DeductedByCashCoupons": 0.0,
        "PreviouslyAmortizedDeductedByCoupons": 0.0,
        "RemainingAmortizationDeductedByCashCoupons": 0.0,
        "InvoiceDiscount": 0.0,
        "SplitProductDetail": "",
        "CurrentAmortizationDeductedByPrepaidCard": 0.0,
        "AmortizationPeriod": "2025-12",
        "PretaxGrossAmount": 100.0,
        "PreviouslyAmortizedPretaxGrossAmount": 0.0,
        "ResourceGroup": "",
        "SplitAccountName": "",
        "RoundDownDiscount": 0.0,
        "ProductDetail": "",
        "ConsumePeriod": "2025-12",
        "Zone": "cn-hangzhou-i",
        "BillOwnerName": "",
        "SplitItemID": "",
        "RemainingAmortizationPretaxGrossAmount": 0.0,
        "PretaxAmount": 100.0,
        "CurrentAmortizationInvoiceDiscount": 0.0,
        "ExpenditureAmount": 100.0,
        "RemainingAmortizationPretaxAmount": 0.0,
        "BillAccountName": "test-account",
        "Tag": "",
        "PreviouslyAmortizedDeductedByPrepaidCard": 0.0,
    }


def _make_amortized_response(items: list, next_token: str | None = None) -> dict:
    return {
        "RequestId": "test-request-id",
        "Message": "Success",
        "Data": {
            "TotalCount": len(items),
            "AccountID": "123456",
            "NextToken": next_token,
            "MaxResults": 100,
            "Items": items,
            "AccountName": "test-account",
        },
        "Code": "Success",
        "Success": True,
    }


@pytest.fixture
def client():
    return AlibabaCloudClient(
        access_key_id="test_key_id",
        access_key_secret="test_key_secret",
        region_id="cn-hangzhou",
    )


# ---------------------------------------------------------------------------
# _validate_billing_cycle
# ---------------------------------------------------------------------------
class TestValidateBillingCycle:
    def test_valid_format(self, client):
        client._validate_billing_cycle("2025-12")

    def test_valid_january(self, client):
        client._validate_billing_cycle("2025-01")

    def test_invalid_missing_hyphen(self, client):
        with pytest.raises(ValueError, match="Invalid billing cycle format"):
            client._validate_billing_cycle("202512")

    def test_invalid_short_year(self, client):
        with pytest.raises(ValueError, match="Invalid billing cycle format"):
            client._validate_billing_cycle("25-12")

    def test_invalid_empty_string(self, client):
        with pytest.raises(ValueError, match="Invalid billing cycle format"):
            client._validate_billing_cycle("")

    def test_invalid_single_digit_month(self, client):
        with pytest.raises(ValueError, match="Invalid billing cycle format"):
            client._validate_billing_cycle("2025-1")

    def test_invalid_letters(self, client):
        with pytest.raises(ValueError, match="Invalid billing cycle format"):
            client._validate_billing_cycle("YYYY-MM")


# ---------------------------------------------------------------------------
# _has_more_data
# ---------------------------------------------------------------------------
class TestHasMoreData:
    def test_none_returns_false(self, client):
        assert client._has_more_data(None) is False

    def test_empty_returns_false(self, client):
        assert client._has_more_data("") is False

    def test_whitespace_returns_false(self, client):
        assert client._has_more_data("   ") is False

    def test_token_returns_true(self, client):
        assert client._has_more_data("next-page-token") is True


# ---------------------------------------------------------------------------
# make_request
# ---------------------------------------------------------------------------
class TestMakeRequest:
    def test_success(self, client):
        expected = {"Code": "Success", "Data": {"Items": []}}
        client.client = MagicMock()
        client.client.do_action_with_exception.return_value = json.dumps(expected)

        result = client.make_request(MagicMock())
        assert result == expected

    def test_json_decode_error(self, client):
        client.client = MagicMock()
        client.client.do_action_with_exception.return_value = "not json{{{"

        with pytest.raises(ValueError, match="Failed to parse response JSON"):
            client.make_request(MagicMock())

    def test_empty_response(self, client):
        client.client = MagicMock()
        client.client.do_action_with_exception.return_value = ""

        with pytest.raises(ValueError, match="Empty or invalid response"):
            client.make_request(MagicMock())


# ---------------------------------------------------------------------------
# make_request retry behavior
# ---------------------------------------------------------------------------
class TestMakeRequestRetry:
    def test_retries_then_succeeds_on_5xx(self, client, monkeypatch):
        from aliyunsdkcore.acs_exception.exceptions import ServerException

        client.client = MagicMock()
        client.client.do_action_with_exception.side_effect = [
            ServerException(http_status=500),
            json.dumps({"ok": 2}),
        ]
        monkeypatch.setattr(
            "cloud_billing.alibaba_cloud.client.time.sleep", lambda s: None
        )

        result = client.make_request(MagicMock())

        assert result == {"ok": 2}
        assert client.client.do_action_with_exception.call_count == 2

    def test_raises_after_max_retries_on_5xx(self, client, monkeypatch):
        from aliyunsdkcore.acs_exception.exceptions import ServerException

        client.client = MagicMock()
        client.client.do_action_with_exception.side_effect = [
            ServerException(http_status=503),
            ServerException(http_status=503),
            ServerException(http_status=503),
        ]
        monkeypatch.setattr(
            "cloud_billing.alibaba_cloud.client.time.sleep", lambda s: None
        )

        with pytest.raises(APIError):
            client.make_request(MagicMock())

        assert client.client.do_action_with_exception.call_count == 3

    def test_4xx_raises_immediately_no_retry(self, client, monkeypatch):
        from aliyunsdkcore.acs_exception.exceptions import ServerException

        client.client = MagicMock()
        client.client.do_action_with_exception.side_effect = ServerException(
            http_status=404
        )
        monkeypatch.setattr(
            "cloud_billing.alibaba_cloud.client.time.sleep", lambda s: None
        )

        with pytest.raises(ServerException):
            client.make_request(MagicMock())

        assert client.client.do_action_with_exception.call_count == 1

    def test_retries_on_network_error(self, client, monkeypatch):
        from aliyunsdkcore.acs_exception.exceptions import ClientException

        client.client = MagicMock()
        client.client.do_action_with_exception.side_effect = [
            ClientException(),
            json.dumps({"ok": 3}),
        ]
        monkeypatch.setattr(
            "cloud_billing.alibaba_cloud.client.time.sleep", lambda s: None
        )

        result = client.make_request(MagicMock())

        assert result == {"ok": 3}
        assert client.client.do_action_with_exception.call_count == 2

    def test_network_error_exhausts_retries(self, client, monkeypatch):
        from aliyunsdkcore.acs_exception.exceptions import ClientException

        client.client = MagicMock()
        client.client.do_action_with_exception.side_effect = [
            ClientException(),
            ClientException(),
            ClientException(),
        ]
        monkeypatch.setattr(
            "cloud_billing.alibaba_cloud.client.time.sleep", lambda s: None
        )

        with pytest.raises(APIError):
            client.make_request(MagicMock())

        assert client.client.do_action_with_exception.call_count == 3


# ---------------------------------------------------------------------------
# configurable timeout / retry parameters
# ---------------------------------------------------------------------------
class TestClientConfiguration:
    def test_custom_timeout_passed_to_acs_client(self, monkeypatch):
        fake_acs = MagicMock()
        monkeypatch.setattr(
            "cloud_billing.alibaba_cloud.client.AcsClient", fake_acs
        )

        client = AlibabaCloudClient(
            access_key_id="ak",
            access_key_secret="sk",
            region_id="cn-hangzhou",
            timeout=60,
        )

        assert client.timeout == 60
        assert fake_acs.call_args.kwargs["timeout"] == 60

    def test_custom_max_retries_honored(self, monkeypatch):
        from aliyunsdkcore.acs_exception.exceptions import ServerException

        client = AlibabaCloudClient(
            access_key_id="ak",
            access_key_secret="sk",
            region_id="cn-hangzhou",
            max_retries=1,
        )
        client.client = MagicMock()
        client.client.do_action_with_exception.side_effect = ServerException(
            http_status=503
        )
        monkeypatch.setattr(
            "cloud_billing.alibaba_cloud.client.time.sleep", lambda s: None
        )

        with pytest.raises(APIError):
            client.make_request(MagicMock())

        assert client.client.do_action_with_exception.call_count == 1

    def test_custom_backoff_used_between_retries(self, monkeypatch):
        from aliyunsdkcore.acs_exception.exceptions import ServerException

        sleeps = []
        monkeypatch.setattr(
            "cloud_billing.alibaba_cloud.client.time.sleep", sleeps.append
        )
        client = AlibabaCloudClient(
            access_key_id="ak",
            access_key_secret="sk",
            region_id="cn-hangzhou",
            max_retries=4,
            retry_backoff_seconds=(0.5, 1.5),
        )
        client.client = MagicMock()
        client.client.do_action_with_exception.side_effect = [
            ServerException(http_status=500),
            ServerException(http_status=500),
            ServerException(http_status=500),
            json.dumps({"ok": 1}),
        ]

        result = client.make_request(MagicMock())

        assert result == {"ok": 1}
        # 短于重试次数的退避序列从头循环：0.5, 1.5, 0.5
        assert sleeps == [0.5, 1.5, 0.5]

    def test_invalid_max_retries_raises(self):
        with pytest.raises(ValueError, match="max_retries"):
            AlibabaCloudClient("ak", "sk", "cn-hangzhou", max_retries=0)

    def test_empty_backoff_raises(self):
        with pytest.raises(ValueError, match="retry_backoff_seconds"):
            AlibabaCloudClient("ak", "sk", "cn-hangzhou", retry_backoff_seconds=())


# ---------------------------------------------------------------------------
# fetch_instance_bill_by_billing_cycle
# ---------------------------------------------------------------------------
class TestFetchInstanceBill:
    def test_single_page(self, client):
        items = [_make_bill_item("i-001"), _make_bill_item("i-002", "RDS")]
        client.make_request = MagicMock(return_value=_make_bill_response(items))

        result = client.fetch_instance_bill_by_billing_cycle("2025-12")
        assert len(result) == 2
        assert isinstance(result[0], QueryInstanceBillItem)
        assert result[0].InstanceID == "i-001"
        assert result[1].ProductName == "RDS"

    def test_multi_page(self, client):
        page1 = [_make_bill_item("i-001")]
        page2 = [_make_bill_item("i-002")]
        client.make_request = MagicMock(
            side_effect=[
                _make_bill_response(page1, next_token="token-page2"),
                _make_bill_response(page2),
            ]
        )

        result = client.fetch_instance_bill_by_billing_cycle("2025-12")
        assert len(result) == 2
        assert result[0].InstanceID == "i-001"
        assert result[1].InstanceID == "i-002"

    def test_empty_result(self, client):
        client.make_request = MagicMock(return_value=_make_bill_response([]))

        result = client.fetch_instance_bill_by_billing_cycle("2025-12")
        assert result == []

    def test_invalid_billing_cycle_raises(self, client):
        with pytest.raises(ValueError, match="Invalid billing cycle format"):
            client.fetch_instance_bill_by_billing_cycle("bad-cycle")

    def test_with_billing_date(self, client):
        items = [_make_bill_item("i-001")]
        mock_request = MagicMock()
        client._build_bill_request = MagicMock(return_value=mock_request)
        client.make_request = MagicMock(return_value=_make_bill_response(items))

        result = client.fetch_instance_bill_by_billing_cycle("2025-12", billing_date="2025-12-15")
        assert len(result) == 1
        client._build_bill_request.assert_called_once()
        call_kwargs = client._build_bill_request.call_args[1]
        assert call_kwargs["billing_date"] == "2025-12-15"

    def test_default_max_page_size(self, client):
        client._build_bill_request = MagicMock(return_value=MagicMock())
        client.make_request = MagicMock(return_value=_make_bill_response([]))

        client.fetch_instance_bill_by_billing_cycle("2025-12")
        call_pagination = client._build_bill_request.call_args[1]["pagination"]
        assert call_pagination.max_page_size == DEFAULT_MAX_PAGE_SIZE

    def test_custom_max_page_size(self, client):
        client._build_bill_request = MagicMock(return_value=MagicMock())
        client.make_request = MagicMock(return_value=_make_bill_response([]))

        client.fetch_instance_bill_by_billing_cycle("2025-12", max_page_size=50)
        call_pagination = client._build_bill_request.call_args[1]["pagination"]
        assert call_pagination.max_page_size == 50


# ---------------------------------------------------------------------------
# _build_bill_request
# ---------------------------------------------------------------------------
class TestBuildBillRequest:
    def test_basic_request(self, client):
        pagination = PaginationParams(max_page_size=100)
        req = client._build_bill_request("2025-12", billing_date=None, pagination=pagination)

        assert req.get_action_name() == "DescribeInstanceBill"
        assert req.get_domain() == "business.aliyuncs.com"
        # BillingCycle query param is set
        params = req.get_query_params()
        assert params["BillingCycle"] == "2025-12"
        assert params["MaxResults"] == "100"

    def test_request_with_billing_date(self, client):
        pagination = PaginationParams(max_page_size=100)
        req = client._build_bill_request("2025-12", billing_date="2025-12-15", pagination=pagination)

        params = req.get_query_params()
        assert params["BillingDate"] == "2025-12-15"
        assert params["Granularity"] == "DAILY"

    def test_request_with_next_token(self, client):
        pagination = PaginationParams(max_page_size=100, next_token="token-xyz")
        req = client._build_bill_request("2025-12", billing_date=None, pagination=pagination)

        params = req.get_query_params()
        assert params["NextToken"] == "token-xyz"


# ---------------------------------------------------------------------------
# fetch_instance_amortized_cost_by_amortization_period
# ---------------------------------------------------------------------------
class TestFetchAmortizedCost:
    def test_single_page(self, client):
        items = [_make_amortized_item("i-amor-001")]
        client.make_request = MagicMock(return_value=_make_amortized_response(items))

        result = client.fetch_instance_amortized_cost_by_amortization_period("2025-12")
        assert len(result) == 1
        assert isinstance(result[0], AmortizedItem)
        assert result[0].InstanceID == "i-amor-001"
        assert result[0].PretaxAmount == 100.0

    def test_multi_page(self, client):
        page1 = [_make_amortized_item("i-page1")]
        page2 = [_make_amortized_item("i-page2")]
        client.make_request = MagicMock(
            side_effect=[
                _make_amortized_response(page1, next_token="token-next"),
                _make_amortized_response(page2),
            ]
        )

        result = client.fetch_instance_amortized_cost_by_amortization_period("2025-12")
        assert len(result) == 2

    def test_empty_result(self, client):
        client.make_request = MagicMock(return_value=_make_amortized_response([]))

        result = client.fetch_instance_amortized_cost_by_amortization_period("2025-12")
        assert result == []

    def test_invalid_billing_cycle(self, client):
        with pytest.raises(ValueError, match="Invalid billing cycle format"):
            client.fetch_instance_amortized_cost_by_amortization_period("invalid")

    def test_api_error_wraps_exception(self, client):
        client.make_request = MagicMock(side_effect=RuntimeError("connection timeout"))

        with pytest.raises(APIError, match="Failed to fetch amortized cost data"):
            client.fetch_instance_amortized_cost_by_amortization_period("2025-12")


# ---------------------------------------------------------------------------
# _parse_response
# ---------------------------------------------------------------------------
class TestParseResponse:
    def test_valid_response(self, client):
        items = [_make_amortized_item()]
        response = _make_amortized_response(items)
        result = client._parse_response(response)
        assert len(result.Data.Items) == 1

    def test_invalid_response_raises(self, client):
        with pytest.raises(InvalidResponseError):
            client._parse_response({"not": "valid"})


# ---------------------------------------------------------------------------
# get_credentials
# ---------------------------------------------------------------------------
class TestGetCredentials:
    def test_returns_credentials(self, client):
        creds = client.get_credentials()
        assert creds["AccessKeyId"] == "test_key_id"
        assert creds["AccessKeySecret"] == "test_key_secret"
        assert creds["RegionId"] == "cn-hangzhou"


# ---------------------------------------------------------------------------
# to_billing_item normalization
# ---------------------------------------------------------------------------
class TestQueryInstanceBillItemToBillingItem:
    def _item(self, **overrides) -> QueryInstanceBillItem:
        payload = _make_bill_item("i-001", "ECS")
        payload.update(overrides)
        return QueryInstanceBillItem(**payload)

    def test_full_mapping(self):
        item = self._item(
            Tag="key:Environment value:PROD; key:Role value:App",
        )

        billing = item.to_billing_item("2025-12")

        assert isinstance(billing, BillingItem)
        assert billing.billing_cycle == "2025-12"
        assert billing.billing_date == "2025-12-01"
        assert billing.product_name == "ECS"
        assert billing.product_code == "ecs"
        assert billing.instance_id == "i-001"
        assert billing.amount == 100.5
        assert billing.currency == "CNY"
        assert billing.tags == {"Environment": "PROD", "Role": "App"}
        assert billing.region == "cn-hangzhou"
        assert billing.usage == "24"
        assert billing.usage_unit == "h"
        assert billing.subscription_type == "PayAsYouGo"
        assert billing.account_id == "123456"
        assert billing.account_name == "test-account"

    def test_empty_tag_gives_empty_dict(self):
        billing = self._item(Tag="").to_billing_item("2025-12")
        assert billing.tags == {}

    def test_malformed_tag_gives_empty_dict(self, caplog):
        billing = self._item(Tag="not-a-tag-string").to_billing_item("2025-12")
        assert billing.tags == {}
        assert any("malformed tag" in r.message for r in caplog.records)

    def test_empty_strings_normalized_to_none(self):
        item = self._item(
            Currency="", Usage="", UsageUnit="", Region="", SubscriptionType="", BillAccountName=""
        )
        billing = item.to_billing_item("2025-12")
        assert billing.currency is None
        assert billing.usage is None
        assert billing.usage_unit is None
        assert billing.region is None
        assert billing.subscription_type is None
        assert billing.account_name is None


class TestAmortizedItemToBillingItem:
    def test_full_mapping(self):
        payload = _make_amortized_item("i-amor-001")
        payload["Tag"] = "key:Environment value:PROD"
        item = AmortizedItem(**payload)

        billing = item.to_billing_item()

        assert isinstance(billing, BillingItem)
        assert billing.billing_cycle == "2025-12"
        assert billing.billing_date is None
        assert billing.product_name == "ECS"
        assert billing.product_code == "ecs"
        assert billing.instance_id == "i-amor-001"
        assert billing.amount == 100.0
        assert billing.currency is None
        assert billing.tags == {"Environment": "PROD"}
        assert billing.region == "cn-hangzhou"
        assert billing.usage is None
        assert billing.usage_unit is None
        assert billing.subscription_type == "PayAsYouGo"
        assert billing.account_id == "123456"
        assert billing.account_name == "test-account"


# ---------------------------------------------------------------------------
# fetch_billing_items_by_billing_cycle
# ---------------------------------------------------------------------------
class TestFetchBillingItems:
    def test_single_page_normalized(self, client):
        client.make_request = MagicMock(return_value=_make_bill_response([_make_bill_item("i-001")]))

        result = client.fetch_billing_items_by_billing_cycle("2025-12")

        assert len(result) == 1
        assert isinstance(result[0], BillingItem)
        assert result[0].billing_cycle == "2025-12"
        assert result[0].instance_id == "i-001"

    def test_multi_page(self, client):
        page1 = [_make_bill_item("i-001")]
        page2 = [_make_bill_item("i-002", "RDS")]
        client.make_request = MagicMock(
            side_effect=[
                _make_bill_response(page1, next_token="token-page2"),
                _make_bill_response(page2),
            ]
        )

        result = client.fetch_billing_items_by_billing_cycle("2025-12")

        assert len(result) == 2
        assert all(isinstance(item, BillingItem) for item in result)
        assert [item.instance_id for item in result] == ["i-001", "i-002"]

    def test_empty_result(self, client):
        client.make_request = MagicMock(return_value=_make_bill_response([]))

        result = client.fetch_billing_items_by_billing_cycle("2025-12")

        assert result == []

    def test_invalid_billing_cycle_raises(self, client):
        with pytest.raises(ValueError, match="Invalid billing cycle format"):
            client.fetch_billing_items_by_billing_cycle("bad-cycle")

    def test_delegates_billing_date_and_page_size(self, client):
        client.fetch_instance_bill_by_billing_cycle = MagicMock(
            return_value=[QueryInstanceBillItem(**_make_bill_item("i-001"))]
        )

        result = client.fetch_billing_items_by_billing_cycle(
            "2025-12", billing_date="2025-12-15", max_page_size=50
        )

        client.fetch_instance_bill_by_billing_cycle.assert_called_once_with(
            billing_cycle="2025-12", billing_date="2025-12-15", max_page_size=50
        )
        assert isinstance(result[0], BillingItem)


# ---------------------------------------------------------------------------
# fetch_amortized_billing_items
# ---------------------------------------------------------------------------
class TestFetchAmortizedBillingItems:
    def test_single_page_normalized(self, client):
        client.make_request = MagicMock(
            return_value=_make_amortized_response([_make_amortized_item("i-amor-001")])
        )

        result = client.fetch_amortized_billing_items("2025-12")

        assert len(result) == 1
        assert isinstance(result[0], BillingItem)
        assert result[0].billing_cycle == "2025-12"
        assert result[0].instance_id == "i-amor-001"

    def test_multi_page(self, client):
        page1 = [_make_amortized_item("i-page1")]
        page2 = [_make_amortized_item("i-page2")]
        client.make_request = MagicMock(
            side_effect=[
                _make_amortized_response(page1, next_token="token-next"),
                _make_amortized_response(page2),
            ]
        )

        result = client.fetch_amortized_billing_items("2025-12")

        assert len(result) == 2
        assert all(isinstance(item, BillingItem) for item in result)

    def test_empty_result(self, client):
        client.make_request = MagicMock(return_value=_make_amortized_response([]))

        result = client.fetch_amortized_billing_items("2025-12")

        assert result == []

    def test_invalid_billing_cycle_raises(self, client):
        with pytest.raises(ValueError, match="Invalid billing cycle format"):
            client.fetch_amortized_billing_items("invalid")

    def test_api_error_propagates(self, client):
        client.make_request = MagicMock(side_effect=RuntimeError("connection timeout"))

        with pytest.raises(APIError, match="Failed to fetch amortized cost data"):
            client.fetch_amortized_billing_items("2025-12")
