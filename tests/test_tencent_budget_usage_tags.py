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

"""Unit tests for TencentCloudClient budget/usage/tag pull methods."""

import json
from unittest.mock import MagicMock

import pytest

from cloud_billing.common.models import BudgetItem, ResourceTagItem, UsageItem
from cloud_billing.tencent_cloud.client import TencentCloudClient


class _FakeResponse:
    """Stub for a Tencent SDK response object with a JSON payload."""

    def __init__(self, payload: dict) -> None:
        self._payload = payload
        self.RequestId = payload.get("RequestId", "test-request-id")

    def to_json_string(self) -> str:
        return json.dumps(self._payload)


@pytest.fixture
def client():
    client = TencentCloudClient(
        secret_id="test_secret_id",
        secret_key="test_secret_key",
        region="ap-guangzhou",
    )
    client._client = MagicMock()
    client._monitor_client = MagicMock()
    client._tag_client = MagicMock()
    return client


def _make_budget_record(name: str = "daily-budget") -> dict:
    return {
        "BudgetId": "1231",
        "BudgetName": name,
        "BudgetQuota": 100.0,
        "CycleType": "DAY",
        "BillType": "BILL",
        "FeeType": "REAL_COST",
        "PeriodBegin": "2025-12-01",
        "PeriodEnd": "2025-12-31",
        "BudgetStatus": "ACTIVE",
        "MoneyStatus": 1,
        "RealCost": 42.5,
        "ForecastProgress": "80",
    }


def _make_budget_response(records: list, total: int = 1, pages: int = 1) -> dict:
    return {
        "Data": {
            "Pages": pages,
            "Size": 100,
            "Total": total,
            "Current": 1,
            "Records": records,
        },
        "Message": None,
        "Code": 0,
        "RequestId": "test-request-id",
    }


# ---------------------------------------------------------------------------
# fetch_budgets
# ---------------------------------------------------------------------------
class TestFetchBudgets:
    def test_single_page(self, client):
        client._client.DescribeBudget.return_value = _FakeResponse(
            _make_budget_response([_make_budget_record()])
        )

        result = client.fetch_budgets()
        assert len(result) == 1
        item = result[0]
        assert isinstance(item, BudgetItem)
        assert item.budget_name == "daily-budget"
        assert item.budget_type == "REAL_COST"
        assert item.cycle_type == "DAY"
        assert item.period_begin == "2025-12-01"
        assert item.period_end == "2025-12-31"
        assert item.budget_limit == 100.0
        assert item.actual_spend == 42.5
        assert item.status == "ACTIVE"

    def test_pagination(self, client):
        client._client.DescribeBudget.side_effect = [
            _FakeResponse(_make_budget_response([_make_budget_record("a"), _make_budget_record("b")], total=3)),
            _FakeResponse(_make_budget_response([_make_budget_record("c")], total=3)),
        ]

        result = client.fetch_budgets()
        assert [item.budget_name for item in result] == ["a", "b", "c"]

    def test_filters_passed(self, client):
        client._client.DescribeBudget.return_value = _FakeResponse(_make_budget_response([]))

        client.fetch_budgets(
            budget_id="1231",
            budget_name="daily",
            budget_status="ACTIVE",
            cycle_types=["DAY", "MONTH"],
        )
        request = client._client.DescribeBudget.call_args[0][0]
        assert request.BudgetId == "1231"
        assert request.BudgetName == "daily"
        assert request.BudgetStatus == "ACTIVE"
        assert request.CycleTypes == ["DAY", "MONTH"]

    def test_empty_result(self, client):
        client._client.DescribeBudget.return_value = _FakeResponse(_make_budget_response([], total=0))
        assert client.fetch_budgets() == []


# ---------------------------------------------------------------------------
# fetch_usage_metrics
# ---------------------------------------------------------------------------
class TestFetchUsageMetrics:
    def test_returns_normalized_items(self, client):
        payload = {
            "DataPoints": [
                {
                    "Dimensions": [{"Name": "InstanceId", "Value": "ins-001"}],
                    "Timestamps": [1767225600, 1767225660],
                    "Values": [12.5, 13.0],
                }
            ],
            "Period": 60,
            "MetricName": "CpuUsage",
            "RequestId": "test-request-id",
        }
        client._monitor_client.GetMonitorData.return_value = _FakeResponse(payload)

        result = client.fetch_usage_metrics(
            namespace="QCE/CVM",
            metric_name="CpuUsage",
            start_time="2026-01-01 00:00:00",
            end_time="2026-01-01 01:00:00",
            period=60,
        )
        assert len(result) == 2
        item = result[0]
        assert isinstance(item, UsageItem)
        assert item.metric_name == "CpuUsage"
        assert item.namespace == "QCE/CVM"
        assert item.instance_id == "ins-001"
        assert item.region == "ap-guangzhou"
        assert item.timestamp == "2026-01-01T00:00:00Z"
        assert item.value == 12.5
        assert item.statistic is None

    def test_request_params(self, client):
        client._monitor_client.GetMonitorData.return_value = _FakeResponse({"DataPoints": []})

        client.fetch_usage_metrics(
            namespace="QCE/CVM",
            metric_name="CpuUsage",
            start_time="2026-01-01 00:00:00",
            end_time="2026-01-01 01:00:00",
            period=300,
            instances=[{"InstanceId": "ins-001"}],
        )
        request = client._monitor_client.GetMonitorData.call_args[0][0]
        assert request.Namespace == "QCE/CVM"
        assert request.MetricName == "CpuUsage"
        assert request.Period == 300
        assert request.StartTime == "2026-01-01 00:00:00"
        assert request.EndTime == "2026-01-01 01:00:00"
        assert len(request.Instances) == 1
        assert request.Instances[0].Dimensions[0].Name == "InstanceId"
        assert request.Instances[0].Dimensions[0].Value == "ins-001"

    def test_empty_datapoints(self, client):
        client._monitor_client.GetMonitorData.return_value = _FakeResponse({"DataPoints": []})

        result = client.fetch_usage_metrics(
            namespace="QCE/CVM",
            metric_name="CpuUsage",
            start_time="2026-01-01 00:00:00",
            end_time="2026-01-01 01:00:00",
        )
        assert result == []


# ---------------------------------------------------------------------------
# fetch_resource_tags
# ---------------------------------------------------------------------------
class TestFetchResourceTags:
    def test_returns_normalized_items(self, client):
        payload = {
            "TotalCount": 2,
            "Offset": 0,
            "Limit": 100,
            "Tags": [
                {"TagKey": "env", "TagValue": "prod", "ResourceId": "ins-001", "ServiceType": "cvm"},
                {"TagKey": "team", "TagValue": "a", "ResourceId": "ins-001", "ServiceType": "cvm"},
                {"TagKey": "env", "TagValue": "dev", "ResourceId": "ins-002", "ServiceType": "cvm"},
            ],
            "RequestId": "test-request-id",
        }
        client._tag_client.DescribeResourceTagsByResourceIds.return_value = _FakeResponse(payload)

        result = client.fetch_resource_tags(
            service_type="cvm",
            resource_prefix="instance",
            resource_ids=["ins-001", "ins-002"],
        )
        assert len(result) == 2
        assert isinstance(result[0], ResourceTagItem)
        assert result[0].resource_id == "ins-001"
        assert result[0].resource_type == "cvm"
        assert result[0].tags == {"env": "prod", "team": "a"}
        assert result[1].resource_id == "ins-002"
        assert result[1].tags == {"env": "dev"}

    def test_request_params(self, client):
        client._tag_client.DescribeResourceTagsByResourceIds.return_value = _FakeResponse(
            {"TotalCount": 0, "Offset": 0, "Limit": 100, "Tags": []}
        )

        client.fetch_resource_tags(
            service_type="cvm",
            resource_prefix="instance",
            resource_ids=["ins-001"],
            resource_region="ap-beijing",
            category="Custom",
        )
        request = client._tag_client.DescribeResourceTagsByResourceIds.call_args[0][0]
        assert request.ServiceType == "cvm"
        assert request.ResourcePrefix == "instance"
        assert request.ResourceIds == ["ins-001"]
        assert request.ResourceRegion == "ap-beijing"
        assert request.Category == "Custom"

    def test_chunks_long_resource_lists(self, client):
        client._tag_client.DescribeResourceTagsByResourceIds.return_value = _FakeResponse(
            {"TotalCount": 0, "Offset": 0, "Limit": 100, "Tags": []}
        )

        resource_ids = [f"ins-{i}" for i in range(120)]
        client.fetch_resource_tags(
            service_type="cvm",
            resource_prefix="instance",
            resource_ids=resource_ids,
        )
        calls = client._tag_client.DescribeResourceTagsByResourceIds.call_args_list
        assert len(calls) == 3
        assert len(calls[0][0][0].ResourceIds) == 50
        assert len(calls[2][0][0].ResourceIds) == 20

    def test_empty_ids_rejected(self, client):
        with pytest.raises(ValueError, match="resource_ids must not be empty"):
            client.fetch_resource_tags(
                service_type="cvm",
                resource_prefix="instance",
                resource_ids=[],
            )

    def test_empty_result(self, client):
        client._tag_client.DescribeResourceTagsByResourceIds.return_value = _FakeResponse(
            {"TotalCount": 0, "Offset": 0, "Limit": 100, "Tags": []}
        )
        result = client.fetch_resource_tags(
            service_type="cvm",
            resource_prefix="instance",
            resource_ids=["ins-001"],
        )
        assert result == []


def test_real_sdk_models_accept_attribute_assignment():
    """The real tencentcloud SDK models take no constructor kwargs.

    Guarded by importorskip: runs only where the real SDK is installed
    (CI extras-test job), skipped under the conftest stubs.
    """
    monitor_models = pytest.importorskip("tencentcloud.monitor.v20180724.models")

    dimension = monitor_models.Dimension()
    dimension.Name = "InstanceId"
    dimension.Value = "ins-001"

    instance = monitor_models.Instance()
    instance.Dimensions = [dimension]

    assert instance.Dimensions[0].Name == "InstanceId"
    assert instance.Dimensions[0].Value == "ins-001"
