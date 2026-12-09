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

"""Tests for the async API provided by common.async_utils and provider clients."""

import asyncio
import threading
from unittest.mock import MagicMock, patch

import pytest

from cloud_billing.alibaba_cloud.client import AlibabaCloudClient
from cloud_billing.aws_cloud.client import AWSCloudClient
from cloud_billing.azure_cloud.client import AzureCloudClient
from cloud_billing.common.async_utils import async_call
from cloud_billing.huawei_cloud.client import HuaweiCloudClient
from cloud_billing.kubecost.client import KubecostClient
from cloud_billing.tencent_cloud.client import TencentCloudClient


# ---------------------------------------------------------------------------
# async_call unit tests
# ---------------------------------------------------------------------------
class TestAsyncCall:
    def test_runs_in_worker_thread_and_returns_value(self):
        def sync_func(x: int) -> int:
            assert threading.current_thread() is not threading.main_thread()
            return x * 2

        twin = async_call(sync_func)

        assert asyncio.run(twin(21)) == 42

    def test_propagates_exceptions(self):
        def sync_func():
            raise ValueError("sync boom")

        twin = async_call(sync_func)

        with pytest.raises(ValueError, match="sync boom"):
            asyncio.run(twin())

    def test_docstring_is_extended(self):
        def sync_func():
            """Original docstring."""

        twin = async_call(sync_func)

        assert "Original docstring." in twin.__doc__
        assert "Async variant" in twin.__doc__


# ---------------------------------------------------------------------------
# Provider async twins
# ---------------------------------------------------------------------------
class TestAlibabaAsync:
    def test_fetch_billing_items_async(self):
        client = AlibabaCloudClient("ak", "sk", "cn-hangzhou")
        item = {
            "AfterDiscountAmount": 0.0,
            "InstanceSpec": "ecs.g7.xlarge",
            "ProductName": "ECS",
            "InstanceID": "i-001",
            "BillAccountID": "123456",
            "DeductedByCashCoupons": 0.0,
            "BillingDate": "2025-12-01",
            "ListPriceUnit": "CNY",
            "PaymentAmount": 100.5,
            "ListPrice": "150.0",
            "DeductedByPrepaidCard": 0.0,
            "InvoiceDiscount": 0.0,
            "Item": "ECS",
            "SubscriptionType": "PayAsYouGo",
            "PretaxGrossAmount": 100.5,
            "InstanceConfig": "4C8G",
            "Currency": "CNY",
            "CommodityCode": "ecs",
            "ItemName": "ECS",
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
            "BillingItem": "ECS",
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
        client.make_request = MagicMock(
            return_value={
                "Message": "Success",
                "RequestId": "test-request-id",
                "Data": {
                    "BillingCycle": "2025-12",
                    "TotalCount": 1,
                    "AccountID": "123456",
                    "NextToken": None,
                    "MaxResults": 100,
                    "Items": [item],
                    "AccountName": "test-account",
                },
                "Code": "Success",
                "Success": True,
            }
        )

        sync_items = client.fetch_billing_items_by_billing_cycle("2025-12")
        async_items = asyncio.run(client.fetch_billing_items_by_billing_cycle_async("2025-12"))

        assert len(async_items) == 1
        assert async_items[0].instance_id == sync_items[0].instance_id == "i-001"


class TestAWSAsync:
    def test_get_cost_and_usage_async(self):
        with patch("boto3.Session"), patch("boto3.Session.client"):
            client = AWSCloudClient("AKIATEST", "test-secret")
            client._ce_client = MagicMock()
            client._ce_client.get_cost_and_usage.return_value = {
                "ResultsByTime": [],
                "NextPageToken": None,
            }

            result = asyncio.run(client.get_cost_and_usage_async({"Start": "2025-01-01", "End": "2025-02-01"}))

            assert result == []


class TestHuaweiAsync:
    def test_query_monthly_bills_async(self):
        client = HuaweiCloudClient("ak", "sk", "domain-1")
        resp = MagicMock()
        resp.to_dict.return_value = {"bill_sums": [], "total_count": 0, "currency": "CNY"}
        client._bss_client = MagicMock()
        client._bss_client.show_customer_monthly_sum.return_value = resp

        items, error = asyncio.run(client.query_monthly_bills_async("2025-12"))

        assert items == []
        assert error is None


class TestTencentAsync:
    def test_describe_account_balance_async(self):
        client = TencentCloudClient("sid", "skey")
        balance_resp = MagicMock()
        balance_resp.to_json_string.return_value = '{"Balance": 100.0}'
        client._client = MagicMock()
        client._client.DescribeAccountBalance.return_value = balance_resp

        result = asyncio.run(client.describe_account_balance_async())

        assert result.Balance == 100.0


class TestKubecostAsync:
    def test_test_connection_async(self):
        client = KubecostClient("http://fake-kubecost")
        client._make_request = MagicMock(return_value=({}, None))

        ok, error = asyncio.run(client.test_connection_async())

        assert ok is True
        assert error is None


class TestAzureAsync:
    def test_get_access_token_async(self):
        client = AzureCloudClient("tenant", "client", "secret")
        good = MagicMock()
        good.status_code = 200
        good.json.return_value = {"access_token": "tok-1"}
        with patch("cloud_billing.azure_cloud.client.requests.post", return_value=good):
            token, error = asyncio.run(client.get_access_token_async())

        assert token == "tok-1"
        assert error is None
