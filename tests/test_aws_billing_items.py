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

"""Tests for the AWS adapter to the unified BillingItem model."""

from unittest.mock import MagicMock, patch

import pytest

from cloud_billing.aws_cloud.adapter import to_billing_items
from cloud_billing.aws_cloud.client import AWSCloudClient
from cloud_billing.aws_cloud.types import ResultByTime
from cloud_billing.common.models import BillingItem


def _metric(amount: str, unit: str = "USD") -> dict:
    return {"Amount": amount, "Unit": unit}


def _result(
    start: str = "2025-01-01",
    end: str = "2025-02-01",
    total: dict | None = None,
    groups: list | None = None,
) -> dict:
    data = {
        "TimePeriod": {"Start": start, "End": end},
        "Estimated": False,
    }
    if total is not None:
        data["Total"] = total
    if groups is not None:
        data["Groups"] = groups
    return data


def _group(keys: list, metrics: dict) -> dict:
    return {"Keys": keys, "Metrics": metrics}


def _parse(results: list) -> list:
    return [ResultByTime.model_validate(r) for r in results]


# ---------------------------------------------------------------------------
# BillingItem model
# ---------------------------------------------------------------------------
class TestBillingItem:
    def test_required_fields(self):
        item = BillingItem(
            billing_cycle="2025-01",
            product_name="Amazon EC2",
            amount="10.5",
            currency="USD",
        )
        assert item.amount == 10.5
        assert item.instance_id is None
        assert item.tags == {}

    def test_amount_coerced_from_number(self):
        item = BillingItem(billing_cycle="2025-01", amount=10.5, currency="USD")
        assert item.amount == 10.5

    def test_amount_rejects_garbage(self):
        with pytest.raises(Exception):
            BillingItem(
                billing_cycle="2025-01", amount="abc", currency="USD"
            )


# ---------------------------------------------------------------------------
# to_billing_items
# ---------------------------------------------------------------------------
class TestToBillingItems:
    def test_monthly_total(self):
        results = _parse(
            [_result(total={"UnblendedCost": _metric("123.45")})]
        )
        items = to_billing_items(results)
        assert len(items) == 1
        assert items[0].billing_cycle == "2025-01"
        assert items[0].billing_date is None
        assert items[0].product_name is None
        assert items[0].amount == 123.45
        assert items[0].currency == "USD"

    def test_daily_granularity_splits_cycle_and_date(self):
        results = _parse(
            [
                _result(
                    start="2025-01-15",
                    end="2025-01-16",
                    total={"UnblendedCost": _metric("1.0")},
                )
            ]
        )
        items = to_billing_items(results, granularity="DAILY")
        assert items[0].billing_cycle == "2025-01"
        assert items[0].billing_date == "2025-01-15"

    def test_service_group_maps_to_product_code(self):
        results = _parse(
            [
                _result(
                    groups=[_group(["Amazon EC2"], {"UnblendedCost": _metric("10.0")})],
                    total={"UnblendedCost": _metric("10.0")},
                )
            ]
        )
        items = to_billing_items(
            results, group_by=[{"Type": "DIMENSION", "Key": "SERVICE"}]
        )
        assert len(items) == 1
        assert items[0].product_code == "Amazon EC2"

    def test_group_total_not_duplicated(self):
        results = _parse(
            [
                _result(
                    groups=[_group(["Amazon EC2"], {"UnblendedCost": _metric("10.0")})],
                    total={"UnblendedCost": _metric("10.0")},
                )
            ]
        )
        items = to_billing_items(
            results, group_by=[{"Type": "DIMENSION", "Key": "SERVICE"}]
        )
        assert len(items) == 1

    def test_ungrouped_and_grouped_results(self):
        results = _parse(
            [
                _result(total={"UnblendedCost": _metric("30.0")}),
                _result(
                    groups=[_group(["Amazon S3"], {"UnblendedCost": _metric("5.0")})]
                ),
            ]
        )
        items = to_billing_items(results)
        assert [item.product_name for item in items] == [None, "Amazon S3"]

    def test_instance_type_maps_to_instance_id(self):
        results = _parse(
            [
                _result(
                    groups=[
                        _group(
                            ["t3.micro"], {"UnblendedCost": _metric("2.0")}
                        )
                    ]
                )
            ]
        )
        items = to_billing_items(
            results, group_by=[{"Type": "DIMENSION", "Key": "INSTANCE_TYPE"}]
        )
        assert items[0].instance_id == "t3.micro"

    def test_tag_keyed_instance_type_stays_a_tag(self):
        """A TAG group whose key is literally INSTANCE_TYPE must not
        misroute into instance_id (reviewer-reported edge case)."""
        results = _parse(
            [
                _result(
                    groups=[_group(["x"], {"UnblendedCost": _metric("2.0")})]
                )
            ]
        )
        items = to_billing_items(
            results, group_by=[{"Type": "TAG", "Key": "INSTANCE_TYPE"}]
        )
        assert items[0].instance_id is None
        assert items[0].tags == {"INSTANCE_TYPE": "x"}

    def test_tag_group_maps_to_tags(self):
        results = _parse(
            [
                _result(
                    groups=[_group(["billing-team"], {"UnblendedCost": _metric("2.0")})]
                )
            ]
        )
        items = to_billing_items(
            results, group_by=[{"Type": "TAG", "Key": "CostUnit"}]
        )
        assert items[0].tags == {"CostUnit": "billing-team"}

    def test_tag_without_key_falls_back_to_index(self):
        """A TAG entry with Key=None must not create a None dict key."""
        results = _parse(
            [
                _result(
                    groups=[_group(["v"], {"UnblendedCost": _metric("2.0")})]
                )
            ]
        )
        items = to_billing_items(
            results, group_by=[{"Type": "TAG", "Key": None}]
        )
        assert items[0].tags == {"tag_0": "v"}

    def test_multiple_dimensions_split_product_fields(self):
        results = _parse(
            [
                _result(
                    groups=[
                        _group(
                            ["Amazon EC2", "us-east-1"],
                            {"UnblendedCost": _metric("8.0")},
                        )
                    ]
                )
            ]
        )
        items = to_billing_items(
            results,
            group_by=[
                {"Type": "DIMENSION", "Key": "SERVICE"},
                {"Type": "DIMENSION", "Key": "REGION"},
            ],
        )
        assert items[0].product_code == "Amazon EC2"
        assert items[0].product_name == "us-east-1"

    def test_missing_metric_skips_item(self):
        results = _parse(
            [
                _result(
                    groups=[
                        _group(["Amazon EC2"], {"BlendedCost": _metric("9.0")})
                    ]
                )
            ]
        )
        items = to_billing_items(results, metric="UnblendedCost")
        assert items == []

    def test_estimated_results_converted(self):
        result = _result(total={"UnblendedCost": _metric("1.0")})
        result["Estimated"] = True
        items = to_billing_items(_parse([result]))
        assert len(items) == 1

    def test_empty_results(self):
        assert to_billing_items([]) == []

    def test_group_without_group_by_definitions(self):
        results = _parse(
            [
                _result(
                    groups=[
                        _group(
                            ["Amazon EC2"], {"UnblendedCost": _metric("4.0")}
                        )
                    ]
                )
            ]
        )
        items = to_billing_items(results)
        assert items[0].product_name == "Amazon EC2"


# ---------------------------------------------------------------------------
# AWSCloudClient.get_billing_items
# ---------------------------------------------------------------------------
class TestGetBillingItems:
    @pytest.fixture
    def client(self):
        with patch("boto3.Session"), patch("boto3.Session.client"):
            client = AWSCloudClient(
                access_key_id="AKIATEST",
                secret_access_key="test-secret",
                region_name="us-east-1",
            )
            client._ce_client = MagicMock()
            return client

    def _cost_response(self, results: list, next_token: str | None = None) -> dict:
        return {"ResultsByTime": results, "NextPageToken": next_token}

    def test_returns_billing_items(self, client):
        client._ce_client.get_cost_and_usage.return_value = self._cost_response(
            [_result(total={"UnblendedCost": _metric("10.0")})]
        )

        items = client.get_billing_items(
            {"Start": "2025-01-01", "End": "2025-02-01"}
        )
        assert len(items) == 1
        assert isinstance(items[0], BillingItem)
        assert items[0].amount == 10.0

    def test_passes_metric_group_by_and_filter(self, client):
        client._ce_client.get_cost_and_usage.return_value = self._cost_response([])
        group_by = [{"Type": "DIMENSION", "Key": "SERVICE"}]
        filter_expr = {"Dimensions": {"Key": "SERVICE", "Values": ["Amazon EC2"]}}

        client.get_billing_items(
            {"Start": "2025-01-01", "End": "2025-02-01"},
            metric="AmortizedCost",
            group_by=group_by,
            filter_expression=filter_expr,
        )
        call_args = client._ce_client.get_cost_and_usage.call_args[1]
        assert call_args["Metrics"] == ["AmortizedCost"]
        assert call_args["GroupBy"] == group_by
        assert call_args["Filter"] == filter_expr

    def test_merges_paginated_results(self, client):
        client._ce_client.get_cost_and_usage.side_effect = [
            self._cost_response(
                [_result(total={"UnblendedCost": _metric("10.0")})],
                next_token="token2",
            ),
            self._cost_response(
                [_result("2025-02-01", "2025-03-01", total={"UnblendedCost": _metric("20.0")})]
            ),
        ]

        items = client.get_billing_items(
            {"Start": "2025-01-01", "End": "2025-03-01"}
        )
        assert [item.billing_cycle for item in items] == ["2025-01", "2025-02"]

    def test_invalid_time_period_raises(self, client):
        with pytest.raises(ValueError, match="Invalid start date format"):
            client.get_billing_items({"Start": "bad", "End": "2025-03-01"})
