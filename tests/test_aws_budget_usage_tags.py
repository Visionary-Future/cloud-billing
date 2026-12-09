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

"""Unit tests for AWSCloudClient budget/usage/tag pull methods."""

from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

import pytest

from cloud_billing.aws_cloud.client import AWSCloudClient
from cloud_billing.common.models import BudgetItem, ResourceTagItem, UsageItem


@pytest.fixture
def client():
    with patch("boto3.Session"), patch("boto3.Session.client"):
        client = AWSCloudClient(
            access_key_id="AKIATEST",
            secret_access_key="test-secret",
            region_name="us-east-1",
        )
        client._ce_client = MagicMock()
        client._budgets_client = MagicMock()
        client._cloudwatch_client = MagicMock()
        client._tagging_client = MagicMock()
        return client


def _make_budget(budget_name: str = "monthly-ec2") -> dict:
    return {
        "BudgetName": budget_name,
        "BudgetType": "COST",
        "TimeUnit": "MONTHLY",
        "TimePeriod": {"Start": "2025-12-01", "End": "2026-01-01"},
        "BudgetLimit": {"Amount": "100.0", "Unit": "USD"},
        "CalculatedSpend": {
            "ActualSpend": {"Amount": "42.5", "Unit": "USD"},
            "ForecastedSpend": {"Amount": "110.0", "Unit": "USD"},
        },
    }


# ---------------------------------------------------------------------------
# fetch_budgets
# ---------------------------------------------------------------------------
class TestFetchBudgets:
    def test_single_page(self, client):
        client._budgets_client.describe_budgets.return_value = {"Budgets": [_make_budget()]}

        result = client.fetch_budgets("123456789012")
        assert len(result) == 1
        item = result[0]
        assert isinstance(item, BudgetItem)
        assert item.budget_name == "monthly-ec2"
        assert item.budget_type == "COST"
        assert item.cycle_type == "MONTHLY"
        assert item.period_begin == "2025-12-01"
        assert item.period_end == "2026-01-01"
        assert item.budget_limit == 100.0
        assert item.actual_spend == 42.5
        assert item.forecast_spend == 110.0
        assert item.currency == "USD"
        assert item.account_id == "123456789012"

    def test_pagination(self, client):
        client._budgets_client.describe_budgets.side_effect = [
            {"Budgets": [_make_budget("a")], "NextToken": "page-2"},
            {"Budgets": [_make_budget("b")]},
        ]

        result = client.fetch_budgets("123456789012")
        assert [item.budget_name for item in result] == ["a", "b"]

    def test_account_id_passed(self, client):
        client._budgets_client.describe_budgets.return_value = {"Budgets": []}
        client.fetch_budgets("123456789012")
        client._budgets_client.describe_budgets.assert_called_once_with(
            AccountId="123456789012"
        )

    def test_empty_result(self, client):
        client._budgets_client.describe_budgets.return_value = {"Budgets": []}
        assert client.fetch_budgets("123456789012") == []


# ---------------------------------------------------------------------------
# fetch_usage_metrics
# ---------------------------------------------------------------------------
class TestFetchUsageMetrics:
    def test_returns_normalized_items(self, client):
        start = datetime(2025, 12, 1, 0, 0, tzinfo=timezone.utc)
        client._cloudwatch_client.get_metric_statistics.return_value = {
            "Label": "CPUUtilization",
            "Datapoints": [
                {
                    "Timestamp": start,
                    "Average": 12.5,
                    "Maximum": 20.0,
                    "Unit": "Percent",
                },
                {
                    "Timestamp": start + timedelta(minutes=5),
                    "Average": 13.0,
                    "Maximum": 22.0,
                    "Unit": "Percent",
                },
            ],
        }

        result = client.fetch_usage_metrics(
            namespace="AWS/EC2",
            metric_name="CPUUtilization",
            statistic="Average",
            start_time=start,
            end_time=start + timedelta(hours=1),
            period=300,
            dimensions={"InstanceId": "i-0abc"},
        )
        assert len(result) == 2
        item = result[0]
        assert isinstance(item, UsageItem)
        assert item.metric_name == "CPUUtilization"
        assert item.namespace == "AWS/EC2"
        assert item.instance_id == "i-0abc"
        assert item.region == "us-east-1"
        assert item.timestamp == "2025-12-01T00:00:00Z"
        assert item.value == 12.5
        assert item.statistic == "Average"
        assert item.unit == "Percent"

    def test_request_params(self, client):
        start = datetime(2025, 12, 1, tzinfo=timezone.utc)
        end = start + timedelta(hours=1)
        client._cloudwatch_client.get_metric_statistics.return_value = {"Datapoints": []}

        client.fetch_usage_metrics(
            namespace="AWS/EC2",
            metric_name="CPUUtilization",
            statistic="Maximum",
            start_time=start,
            end_time=end,
            period=60,
            dimensions={"InstanceId": "i-0abc"},
            unit="Percent",
        )
        _, kwargs = client._cloudwatch_client.get_metric_statistics.call_args
        assert kwargs["Namespace"] == "AWS/EC2"
        assert kwargs["MetricName"] == "CPUUtilization"
        assert kwargs["Statistics"] == ["Maximum"]
        assert kwargs["Period"] == 60
        assert kwargs["Dimensions"] == [{"Name": "InstanceId", "Value": "i-0abc"}]
        assert kwargs["Unit"] == "Percent"

    def test_invalid_time_range(self, client):
        now = datetime.now(timezone.utc)
        with pytest.raises(ValueError, match="start_time must be before end_time"):
            client.fetch_usage_metrics(
                namespace="AWS/EC2",
                metric_name="CPUUtilization",
                start_time=now,
                end_time=now - timedelta(hours=1),
            )

    def test_single_call_no_pagination_token(self, client):
        # get_metric_statistics has no pagination token; one call returns
        # all datapoints in the window.
        start = datetime(2025, 12, 1, tzinfo=timezone.utc)
        client._cloudwatch_client.get_metric_statistics.return_value = {
            "Datapoints": [
                {"Timestamp": start, "Average": 1.0},
                {"Timestamp": start + timedelta(minutes=5), "Average": 2.0},
            ]
        }

        result = client.fetch_usage_metrics(
            namespace="AWS/EC2",
            metric_name="CPUUtilization",
            start_time=start,
            end_time=start + timedelta(hours=1),
        )
        assert [item.value for item in result] == [1.0, 2.0]
        assert client._cloudwatch_client.get_metric_statistics.call_count == 1


# ---------------------------------------------------------------------------
# fetch_resource_tags
# ---------------------------------------------------------------------------
class TestFetchResourceTags:
    def test_returns_normalized_items(self, client):
        client._tagging_client.get_resources.return_value = {
            "ResourceTagMappingList": [
                {
                    "ResourceARN": "arn:aws:ec2:us-east-1:123456789012:instance/i-0abc",
                    "Tags": [{"Key": "env", "Value": "prod"}, {"Key": "team", "Value": "a"}],
                }
            ]
        }

        result = client.fetch_resource_tags(tag_filters=[{"Key": "env", "Values": ["prod"]}])
        assert len(result) == 1
        item = result[0]
        assert isinstance(item, ResourceTagItem)
        assert item.resource_id == "arn:aws:ec2:us-east-1:123456789012:instance/i-0abc"
        assert item.tags == {"env": "prod", "team": "a"}

    def test_filters_passed(self, client):
        client._tagging_client.get_resources.return_value = {"ResourceTagMappingList": []}

        client.fetch_resource_tags(
            tag_filters=[{"Key": "env", "Values": ["prod"]}],
            resource_type_filters=["ec2:instance"],
        )
        _, kwargs = client._tagging_client.get_resources.call_args
        assert kwargs["TagFilters"] == [{"Key": "env", "Values": ["prod"]}]
        assert kwargs["ResourceTypeFilters"] == ["ec2:instance"]

    def test_pagination(self, client):
        client._tagging_client.get_resources.side_effect = [
            {"ResourceTagMappingList": [{"ResourceARN": "arn:a", "Tags": []}], "PaginationToken": "t2"},
            {"ResourceTagMappingList": [{"ResourceARN": "arn:b", "Tags": []}]},
        ]

        result = client.fetch_resource_tags()
        assert [item.resource_id for item in result] == ["arn:a", "arn:b"]

    def test_empty_result(self, client):
        client._tagging_client.get_resources.return_value = {"ResourceTagMappingList": []}
        assert client.fetch_resource_tags() == []
