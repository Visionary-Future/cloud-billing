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

"""Unit tests for provider diagnostics (``cloud-billing doctor``)."""

from datetime import date
from unittest.mock import MagicMock

import pytest

import cloud_billing.doctor as doctor


def _fake_client_factory(monkeypatch):
    monkeypatch.setattr(doctor, "_create_client", lambda provider, region: object())


def test_missing_credentials_names_env_vars(monkeypatch):
    def create(provider, region):
        raise KeyError("missing environment variable(s): AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY")

    monkeypatch.setattr(doctor, "_create_client", create)
    result = doctor.run_doctor("aws")
    assert result.ok is False
    assert result.stage == "credentials"
    assert result.message == "missing environment variable(s): AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY"
    assert "docs/authentication.md" in result.hint


def test_missing_sdk_dependency_hints_extra(monkeypatch):
    def create(provider, region):
        raise ImportError("No module named 'boto3'")

    monkeypatch.setattr(doctor, "_create_client", create)
    result = doctor.run_doctor("aws")
    assert result.ok is False
    assert result.stage == "dependency"
    assert 'cloud-billing[aws]' in result.hint
    assert 'uvx --from "cloud-billing[aws]"' in result.hint


def test_azure_missing_dependency_has_no_extra_hint(monkeypatch):
    def create(provider, region):
        raise ImportError("No module named 'requests'")

    monkeypatch.setattr(doctor, "_create_client", create)
    result = doctor.run_doctor("azure")
    assert result.ok is False
    assert result.hint is None


@pytest.mark.parametrize(
    ("provider", "error_message", "expected_hint"),
    [
        ("alibaba", "AccessDenied: User not authorized to perform DescribeInstanceBill", "AliyunBSSReadOnlyAccess"),
        ("aws", "AccessDeniedException: User is not authorized to perform ce:GetCostAndUsage", "ce:GetCostAndUsage"),
        ("azure", "HTTP request failed with status code: 403, details: Forbidden", "Cost Management Reader"),
        ("huawei", "ServiceResponseException: 403 AccessDenied", "BSS ReadOnlyAccess"),
        (
            "tencent",
            "AuthFailure.UnauthorizedOperation: The request has failed due to unauthorized",
            "QcloudBillingReadOnlyAccess",
        ),
    ],
)
def test_access_denied_maps_to_provider_policy_hint(monkeypatch, provider, error_message, expected_hint):
    _fake_client_factory(monkeypatch)

    def probe(provider_name, client):
        raise RuntimeError(error_message)

    monkeypatch.setattr(doctor, "_probe", probe)
    result = doctor.run_doctor(provider)
    assert result.ok is False
    assert result.stage == "api"
    assert expected_hint in result.hint


def test_credentials_rejected_maps_to_env_var_hint(monkeypatch):
    _fake_client_factory(monkeypatch)

    def probe(provider_name, client):
        raise RuntimeError("HTTP request failed with status code: 401")

    monkeypatch.setattr(doctor, "_probe", probe)
    result = doctor.run_doctor("azure")
    assert result.ok is False
    assert "AZURE_TENANT_ID" in result.hint


def test_azure_bad_client_400_maps_to_env_var_hint(monkeypatch):
    _fake_client_factory(monkeypatch)

    def probe(provider_name, client):
        raise RuntimeError("HTTP request failed with status code: 400")

    monkeypatch.setattr(doctor, "_probe", probe)
    result = doctor.run_doctor("azure")
    assert result.ok is False
    assert "AZURE_TENANT_ID" in result.hint


def test_unknown_error_has_no_hint(monkeypatch):
    _fake_client_factory(monkeypatch)

    def probe(provider_name, client):
        raise RuntimeError("connection reset by peer")

    monkeypatch.setattr(doctor, "_probe", probe)
    result = doctor.run_doctor("aws")
    assert result.ok is False
    assert result.hint is None
    assert "connection reset" in result.message


@pytest.mark.parametrize(
    ("provider", "expected"),
    [
        ("alibaba", "BSS billing read access confirmed"),
        ("aws", "Cost Explorer read access confirmed"),
        ("azure", "access token acquired"),
        ("huawei", "BSS billing read access confirmed"),
        ("tencent", "billing read access confirmed"),
    ],
)
def test_success_for_all_five_providers(monkeypatch, provider, expected):
    _fake_client_factory(monkeypatch)
    monkeypatch.setattr(doctor, "_probe", lambda provider_name, client: None)
    result = doctor.run_doctor(provider)
    assert result.ok is True
    assert expected in result.message
    assert result.hint is None


def test_unsupported_provider_raises():
    with pytest.raises(ValueError, match="unsupported provider"):
        doctor.run_doctor("gcp")


def test_azure_probe_reports_token_error(monkeypatch):
    client = MagicMock()
    client.get_access_token.return_value = (None, "HTTP request failed with status code: 401")
    monkeypatch.setattr(doctor, "_create_client", lambda provider, region: client)
    result = doctor.run_doctor("azure")
    assert result.ok is False
    assert "401" in result.message
    assert "AZURE_TENANT_ID" in result.hint


def test_alibaba_probe_requests_one_bill_row(monkeypatch):
    client = MagicMock()
    doctor._probe_alibaba(client, "2026-11")
    request = client.make_request.call_args.args[0]
    assert request.get_action_name() == "DescribeInstanceBill"
    params = request.get_query_params()
    assert params["BillingCycle"] == "2026-11"
    assert params["MaxResults"] == "1"


def test_aws_probe_queries_one_day():
    client = MagicMock()
    doctor._probe_aws(client, today=date(2026, 12, 19))
    client.get_cost_and_usage.assert_called_once_with(
        time_period={"Start": "2026-12-18", "End": "2026-12-19"},
        granularity="DAILY",
    )


def test_aws_probe_uses_utc_date_by_default(monkeypatch):
    class FixedDatetime(doctor.datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 12, 19, 1, 0, tzinfo=tz)

    monkeypatch.setattr(doctor, "datetime", FixedDatetime)
    client = MagicMock()
    doctor._probe_aws(client)
    client.get_cost_and_usage.assert_called_once_with(
        time_period={"Start": "2026-12-18", "End": "2026-12-19"},
        granularity="DAILY",
    )


def test_huawei_probe_queries_single_row():
    client = MagicMock()
    doctor._probe_huawei(client, "2026-11")
    request = client._bss_client.show_customer_monthly_sum.call_args.args[0]
    assert request.bill_cycle == "2026-11"
    assert request.offset == 0
    assert request.limit == 1


def test_region_override_is_forwarded_to_client_factory(monkeypatch):
    seen = {}

    def create(provider, region):
        seen["provider"] = provider
        seen["region"] = region
        return object()

    monkeypatch.setattr(doctor, "_create_client", create)
    monkeypatch.setattr(doctor, "_probe", lambda provider_name, client: None)
    result = doctor.run_doctor("aws", region="ap-southeast-1")
    assert result.ok is True
    assert seen == {"provider": "aws", "region": "ap-southeast-1"}


def test_tencent_probe_uses_account_balance():
    client = MagicMock()
    doctor._probe("tencent", client)
    client.describe_account_balance.assert_called_once_with()


def test_previous_month_handles_january():
    assert doctor._previous_month(date(2026, 1, 15)) == "2025-12"
    assert doctor._previous_month(date(2026, 12, 1)) == "2026-11"
