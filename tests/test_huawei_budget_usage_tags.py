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

"""Unit tests for HuaweiCloudClient budget/usage/tag pull methods."""

from unittest.mock import MagicMock, patch

import pytest

from cloud_billing.common.models import ResourceTagItem, UsageItem
from cloud_billing.huawei_cloud.client import HuaweiCloudClient


@pytest.fixture
def client():
    with patch("cloud_billing.huawei_cloud.client.BssClient"):
        return HuaweiCloudClient(
            access_key="test-ak",
            secret_key="test-sk",
            domain_id="domain-123",
            region_id="cn-east-3",
        )


def _sdk_response(payload: dict) -> MagicMock:
    resp = MagicMock()
    resp.to_dict.return_value = payload
    return resp


# ---------------------------------------------------------------------------
# fetch_budgets
# ---------------------------------------------------------------------------
class TestFetchBudgets:
    def test_not_supported(self, client):
        with pytest.raises(NotImplementedError, match="no public budget query OpenAPI"):
            client.fetch_budgets()


# ---------------------------------------------------------------------------
# fetch_usage_metrics
# ---------------------------------------------------------------------------
class TestFetchUsageMetrics:
    def test_returns_normalized_items(self, client):
        client._ces_client = MagicMock()
        client._ces_client.batch_list_metric_data.return_value = _sdk_response(
            {
                "metrics": [
                    {
                        "namespace": "SYS.ECS",
                        "metric_name": "cpu_util",
                        "unit": "%",
                        "dimensions": [{"name": "instance_id", "value": "i-hw-001"}],
                        "datapoints": [
                            {"average": 12.5, "timestamp": 1767225600000, "unit": "%"},
                            {"average": 13.0, "timestamp": 1767225660000, "unit": "%"},
                        ],
                    }
                ]
            }
        )

        items, error = client.fetch_usage_metrics(
            namespace="SYS.ECS",
            metric_name="cpu_util",
            start_time=1767225600000,
            end_time=1767229200000,
            period=60,
            statistic="average",
        )
        assert error is None
        assert len(items) == 2
        item = items[0]
        assert isinstance(item, UsageItem)
        assert item.metric_name == "cpu_util"
        assert item.namespace == "SYS.ECS"
        assert item.instance_id == "i-hw-001"
        assert item.region == "cn-east-3"
        assert item.timestamp == "2026-01-01T00:00:00Z"
        assert item.value == 12.5
        assert item.statistic == "average"
        assert item.unit == "%"

    def test_other_statistic(self, client):
        client._ces_client = MagicMock()
        client._ces_client.batch_list_metric_data.return_value = _sdk_response(
            {
                "metrics": [
                    {
                        "namespace": "SYS.ECS",
                        "metric_name": "cpu_util",
                        "unit": "%",
                        "dimensions": [],
                        "datapoints": [{"max": 90.0, "timestamp": 1767225600000, "unit": "%"}],
                    }
                ]
            }
        )

        items, error = client.fetch_usage_metrics(
            namespace="SYS.ECS",
            metric_name="cpu_util",
            start_time=1767225600000,
            end_time=1767229200000,
            statistic="max",
        )
        assert error is None
        assert items[0].value == 90.0
        assert items[0].statistic == "max"
        assert items[0].instance_id is None

    def test_empty_metrics(self, client):
        client._ces_client = MagicMock()
        client._ces_client.batch_list_metric_data.return_value = _sdk_response({"metrics": []})

        items, error = client.fetch_usage_metrics(
            namespace="SYS.ECS",
            metric_name="cpu_util",
            start_time=1,
            end_time=2,
        )
        assert error is None
        assert items == []

    def test_sdk_exception(self, client):
        client._ces_client = MagicMock()
        client._ces_client.batch_list_metric_data.side_effect = RuntimeError("CES down")

        items, error = client.fetch_usage_metrics(
            namespace="SYS.ECS",
            metric_name="cpu_util",
            start_time=1,
            end_time=2,
        )
        assert items is None
        assert "CES down" in error


# ---------------------------------------------------------------------------
# fetch_resource_tags
# ---------------------------------------------------------------------------
class TestFetchResourceTags:
    def test_returns_normalized_items(self, client):
        client._tms_client = MagicMock()
        client._tms_client.show_resource_tag.side_effect = [
            _sdk_response({"tags": [{"key": "env", "value": "prod"}]}),
            _sdk_response({"tags": [{"key": "team", "value": "a"}, {"key": "env", "value": "dev"}]}),
        ]

        items, error = client.fetch_resource_tags(
            resource_type="ecs",
            resource_ids=["i-hw-001", "i-hw-002"],
            project_id="proj-1",
        )
        assert error is None
        assert len(items) == 2
        assert isinstance(items[0], ResourceTagItem)
        assert items[0].resource_id == "i-hw-001"
        assert items[0].tags == {"env": "prod"}
        assert items[1].resource_id == "i-hw-002"
        assert items[1].tags == {"team": "a", "env": "dev"}

    def test_empty_tags(self, client):
        client._tms_client = MagicMock()
        client._tms_client.show_resource_tag.return_value = _sdk_response({"tags": []})

        items, error = client.fetch_resource_tags(resource_type="ecs", resource_ids=["i-hw-001"])
        assert error is None
        assert items == [ResourceTagItem(resource_id="i-hw-001", tags={})]

    def test_sdk_exception(self, client):
        client._tms_client = MagicMock()
        client._tms_client.show_resource_tag.side_effect = RuntimeError("TMS down")

        items, error = client.fetch_resource_tags(resource_type="ecs", resource_ids=["i-hw-001"])
        assert items is None
        assert "TMS down" in error


class TestInitProjectId:
    def test_stores_project_id(self):
        with patch("cloud_billing.huawei_cloud.client.BssClient"):
            client = HuaweiCloudClient("ak", "sk", "domain-123", project_id="proj-1")
            assert client.project_id == "proj-1"
