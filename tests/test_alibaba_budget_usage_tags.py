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

"""Unit tests for AlibabaCloudClient budget/usage/tag pull methods."""

import json

import pytest

from cloud_billing.alibaba_cloud.client import AlibabaCloudClient
from cloud_billing.common.models import BudgetItem, ResourceTagItem, UsageItem


@pytest.fixture
def client():
    return AlibabaCloudClient(
        access_key_id="test_key_id",
        access_key_secret="test_key_secret",
        region_id="cn-hangzhou",
    )


def _make_budget_response(items: list, next_token: str | None = None) -> dict:
    return {
        "RequestId": "test-request-id",
        "Message": "Success",
        "Code": "Success",
        "Success": True,
        "Data": {"NextToken": next_token, "Items": items},
    }


def _make_budget_item(name: str = "2025 annual budget") -> dict:
    return {
        "BudgetName": name,
        "BudgetStatus": "notOverdue",
        "BudgetType": "cost",
        "Budget": {
            "BudgetCycleType": "yearly",
            "TotalBudgetAmount": 220.0,
            "BudgetMemo": "memo",
        },
        "CalculatedValues": {
            "ActualConsumeSum": 88.6,
            "ActualAddForecastedAmount": 200.0,
            "ActualAndBudgetComparison": 40.27,
        },
        "ConsumePeriod": {
            "ConsumePeriodBegin": "2025-01-01",
            "ConsumePeriodEnd": "2025-12-31",
        },
    }


# ---------------------------------------------------------------------------
# fetch_budgets
# ---------------------------------------------------------------------------
class TestFetchBudgets:
    def test_single_page(self, client, monkeypatch):
        monkeypatch.setattr(client, "make_request", lambda req: _make_budget_response([_make_budget_item()]))

        result = client.fetch_budgets()
        assert len(result) == 1
        item = result[0]
        assert isinstance(item, BudgetItem)
        assert item.budget_name == "2025 annual budget"
        assert item.budget_type == "cost"
        assert item.cycle_type == "yearly"
        assert item.budget_limit == 220.0
        assert item.actual_spend == 88.6
        assert item.forecast_spend == 200.0
        assert item.period_begin == "2025-01-01"
        assert item.period_end == "2025-12-31"
        assert item.status == "notOverdue"

    def test_multi_page(self, client, monkeypatch):
        page1 = _make_budget_response([_make_budget_item("a")], next_token="page-2")
        page2 = _make_budget_response([_make_budget_item("b")], next_token=None)
        monkeypatch.setattr(client, "make_request", lambda req: page1 if not req.get_query_params().get("NextToken") else page2)

        result = client.fetch_budgets()
        assert [item.budget_name for item in result] == ["a", "b"]

    def test_filters_passed(self, client, monkeypatch):
        captured = {}
        monkeypatch.setattr(client, "make_request", lambda req: (_make_budget_response([]), captured.update(req.get_query_params()))[0])

        client.fetch_budgets(budget_name="annual", budget_type="cost", budget_status="notOverdue")
        assert captured["BudgetName"] == "annual"
        assert captured["BudgetType"] == "cost"
        assert captured["BudgetStatus"] == "notOverdue"

    def test_empty_result(self, client, monkeypatch):
        monkeypatch.setattr(client, "make_request", lambda req: _make_budget_response([]))
        assert client.fetch_budgets() == []


# ---------------------------------------------------------------------------
# fetch_usage_metrics
# ---------------------------------------------------------------------------
class TestFetchUsageMetrics:
    def test_returns_normalized_items(self, client, monkeypatch):
        datapoints = json.dumps(
            [
                {"timestamp": 1767225600000, "instanceId": "i-bp1", "Average": 42.5, "userId": "1"},
                {"timestamp": 1767225660000, "instanceId": "i-bp1", "Average": 43.0, "userId": "1"},
            ]
        )
        monkeypatch.setattr(
            client,
            "make_request",
            lambda req: {"Datapoints": datapoints, "NextToken": None, "Success": True},
        )

        result = client.fetch_usage_metrics(
            namespace="acs_ecs_dashboard",
            metric_name="CPUUtilization",
            start_time=1767225600000,
            end_time=1767229200000,
            period=60,
            statistic="Average",
        )
        assert len(result) == 2
        item = result[0]
        assert isinstance(item, UsageItem)
        assert item.metric_name == "CPUUtilization"
        assert item.namespace == "acs_ecs_dashboard"
        assert item.instance_id == "i-bp1"
        assert item.region == "cn-hangzhou"
        assert item.timestamp == "2026-01-01T00:00:00Z"
        assert item.value == 42.5
        assert item.statistic == "Average"

    def test_dimensions_and_next_token_passed(self, client, monkeypatch):
        captured = {}
        monkeypatch.setattr(
            client,
            "make_request",
            lambda req: (_make_usage_response(), captured.update(req.get_query_params()))[0],
        )

        client.fetch_usage_metrics(
            namespace="acs_ecs_dashboard",
            metric_name="CPUUtilization",
            start_time=1000,
            end_time=2000,
            dimensions={"instanceId": "i-bp1"},
        )
        assert captured["Namespace"] == "acs_ecs_dashboard"
        assert captured["MetricName"] == "CPUUtilization"
        assert captured["StartTime"] == "1000"
        assert captured["EndTime"] == "2000"
        assert json.loads(captured["Dimensions"]) == {"instanceId": "i-bp1"}

    def test_multi_page(self, client, monkeypatch):
        page1 = _make_usage_response(next_token="page-2")
        page2 = _make_usage_response(next_token=None)
        monkeypatch.setattr(
            client, "make_request", lambda req: page1 if not req.get_query_params().get("NextToken") else page2
        )

        result = client.fetch_usage_metrics(
            namespace="acs_ecs_dashboard",
            metric_name="CPUUtilization",
            start_time=1,
            end_time=2,
        )
        assert len(result) == 2

    def test_empty_datapoints(self, client, monkeypatch):
        monkeypatch.setattr(
            client, "make_request", lambda req: {"Datapoints": "[]", "NextToken": None}
        )
        result = client.fetch_usage_metrics(
            namespace="acs_ecs_dashboard",
            metric_name="CPUUtilization",
            start_time=1,
            end_time=2,
        )
        assert result == []


def _make_usage_response(next_token: str | None = None) -> dict:
    datapoints = json.dumps([{"timestamp": 1767225600000, "instanceId": "i-bp1", "Average": 1.0}])
    return {"Datapoints": datapoints, "NextToken": next_token, "Success": True}


# ---------------------------------------------------------------------------
# fetch_resource_tags
# ---------------------------------------------------------------------------
class TestFetchResourceTags:
    def test_returns_normalized_items(self, client, monkeypatch):
        response = {
            "RequestId": "test-request-id",
            "NextToken": None,
            "TagResources": [
                {
                    "ResourceARN": "arn:acs:ecs:cn-hangzhou:123456:instance/i-bp1",
                    "Tags": [
                        {"Key": "env", "Value": "prod", "Category": "Custom"},
                        {"Key": "cost", "Value": "team-a", "Category": "Custom"},
                    ],
                }
            ],
        }
        monkeypatch.setattr(client, "make_request", lambda req: response)

        result = client.fetch_resource_tags(
            ["arn:acs:ecs:cn-hangzhou:123456:instance/i-bp1"]
        )
        assert len(result) == 1
        item = result[0]
        assert isinstance(item, ResourceTagItem)
        assert item.resource_id == "arn:acs:ecs:cn-hangzhou:123456:instance/i-bp1"
        assert item.tags == {"env": "prod", "cost": "team-a"}

    def test_request_params(self, client, monkeypatch):
        captured = {}
        monkeypatch.setattr(
            client,
            "make_request",
            lambda req: (
                {"TagResources": [], "NextToken": None, "RequestId": "test-request-id"},
                captured.update(req.get_query_params()),
            )[0],
        )

        client.fetch_resource_tags(
            ["arn:acs:ecs:cn-hangzhou:123456:instance/i-bp1", "arn:acs:ecs:cn-hangzhou:123456:instance/i-bp2"],
            category="Custom",
        )
        assert captured["RegionId"] == "cn-hangzhou"
        assert captured["ResourceARN.1"] == "arn:acs:ecs:cn-hangzhou:123456:instance/i-bp1"
        assert captured["ResourceARN.2"] == "arn:acs:ecs:cn-hangzhou:123456:instance/i-bp2"
        assert captured["Category"] == "Custom"

    def test_empty_arns_rejected(self, client):
        with pytest.raises(ValueError, match="resource_arns must not be empty"):
            client.fetch_resource_tags([])

    def test_empty_result(self, client, monkeypatch):
        monkeypatch.setattr(
            client,
            "make_request",
            lambda req: {"TagResources": [], "NextToken": None, "RequestId": "test-request-id"},
        )
        assert client.fetch_resource_tags(["arn:acs:ecs:cn-hangzhou:123456:instance/i-bp1"]) == []
