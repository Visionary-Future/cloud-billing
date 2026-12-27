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

"""Unit tests for the ``cloud-billing`` CLI."""

import csv

import pytest

import cloud_billing
import cloud_billing.cli as cli
from cloud_billing.common.models import BillingItem
from cloud_billing.doctor import DoctorResult


def _item(amount: float = 1.5, tags: dict | None = None) -> BillingItem:
    return BillingItem(
        billing_cycle="2026-11",
        product_name="ECS",
        instance_id="i-123",
        amount=amount,
        currency="CNY",
        region="cn-hangzhou",
        tags=tags or {"team": "infra", "env": "prod"},
    )


def test_pull_writes_csv_to_file(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cli, "_pull_items", lambda provider, month, region: [_item()])
    output = tmp_path / "out.csv"

    assert cli.main(["pull", "--provider", "aws", "--month", "2026-11", "--csv", str(output)]) == 0

    rows = list(csv.DictReader(output.read_text(encoding="utf-8").splitlines()))
    assert len(rows) == 1
    assert rows[0]["billing_cycle"] == "2026-11"
    assert rows[0]["product_name"] == "ECS"
    assert rows[0]["amount"] == "1.5"
    assert rows[0]["tags"] == '{"env": "prod", "team": "infra"}'
    assert "Wrote 1 billing item(s)" in capsys.readouterr().err


def test_pull_csv_defuses_formula_cells(monkeypatch, capsys):
    dangerous = BillingItem(
        billing_cycle="2026-11",
        product_name="=SUM(A1:A9)",
        instance_id="i-123",
        amount=-1.5,
        currency="CNY",
        region="cn-hangzhou",
        tags={},
    )
    monkeypatch.setattr(cli, "_pull_items", lambda provider, month, region: [dangerous])

    assert cli.main(["pull", "--provider", "aws", "--month", "2026-11"]) == 0

    rows = list(csv.DictReader(capsys.readouterr().out.splitlines()))
    assert rows[0]["product_name"] == "'=SUM(A1:A9)"
    assert rows[0]["amount"] == "-1.5"


def test_pull_writes_csv_to_stdout(monkeypatch, capsys):
    monkeypatch.setattr(cli, "_pull_items", lambda provider, month, region: [_item(amount=2.0)])

    assert cli.main(["pull", "--provider", "alibaba", "--month", "2026-11"]) == 0

    captured = capsys.readouterr()
    lines = captured.out.splitlines()
    assert lines[0].startswith("billing_cycle,billing_date,product_name")
    assert "2026-11" in lines[1]
    assert "2.0" in lines[1]
    assert captured.err == ""


def test_pull_empty_result_writes_header_only(monkeypatch, capsys):
    monkeypatch.setattr(cli, "_pull_items", lambda provider, month, region: [])

    assert cli.main(["pull", "--provider", "aws", "--month", "2026-11"]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "billing_cycle,billing_date,product_name,product_code,instance_id,amount,"
        "currency,tags,region,usage,usage_unit,subscription_type,account_id,account_name"
    ]


def test_pull_invalid_month_returns_usage_error(capsys):
    with pytest.raises(SystemExit) as exc_info:
        cli.main(["pull", "--provider", "aws", "--month", "2026-13"])
    assert exc_info.value.code == 2
    assert "YYYY-MM" in capsys.readouterr().err


def test_pull_dispatches_alibaba(monkeypatch):
    calls = {}

    class FakeClient:
        @classmethod
        def from_env(cls, **kwargs):
            calls["from_env"] = kwargs
            return cls()

        def fetch_billing_items_by_billing_cycle(self, month):
            calls["month"] = month
            return [_item()]

    monkeypatch.setattr(cloud_billing, "AlibabaCloudClient", FakeClient, raising=False)
    items = cli._pull_items("alibaba", "2026-11", None)
    assert len(items) == 1
    assert calls == {"from_env": {"region_id": "cn-hangzhou"}, "month": "2026-11"}


def test_pull_dispatches_aws_with_month_range_and_service_group(monkeypatch):
    calls = {}

    class FakeClient:
        @classmethod
        def from_env(cls, **kwargs):
            calls["from_env"] = kwargs
            return cls()

        def get_billing_items(self, **kwargs):
            calls["get_billing_items"] = kwargs
            return [_item()]

    monkeypatch.setattr(cloud_billing, "AWSCloudClient", FakeClient, raising=False)
    items = cli._pull_items("aws", "2026-11", "eu-west-1")
    assert len(items) == 1
    assert calls["from_env"] == {"region_name": "eu-west-1"}
    assert calls["get_billing_items"] == {
        "time_period": {"Start": "2026-11-01", "End": "2026-12-01"},
        "group_by": [{"Type": "DIMENSION", "Key": "SERVICE"}],
    }


def test_pull_dispatches_huawei(monkeypatch):
    calls = {}

    class FakeClient:
        @classmethod
        def from_env(cls, **kwargs):
            calls["from_env"] = kwargs
            return cls()

        def query_monthly_bills(self, month):
            calls["month"] = month
            return [_item()], None

    monkeypatch.setattr(cloud_billing, "HuaweiCloudClient", FakeClient, raising=False)
    items = cli._pull_items("huawei", "2026-11", None)
    assert len(items) == 1
    assert calls == {"from_env": {"region_id": "cn-east-3"}, "month": "2026-11"}


def test_pull_dispatches_tencent(monkeypatch):
    calls = {}

    class FakeClient:
        @classmethod
        def from_env(cls, **kwargs):
            calls["from_env"] = kwargs
            return cls()

        def fetch_billing_items_by_billing_cycle(self, month):
            calls["month"] = month
            return [_item()]

    monkeypatch.setattr(cloud_billing, "TencentCloudClient", FakeClient, raising=False)
    items = cli._pull_items("tencent", "2026-11", None)
    assert len(items) == 1
    assert calls == {"from_env": {"region": "ap-guangzhou"}, "month": "2026-11"}


def test_pull_huawei_error_tuple_returns_failure(monkeypatch, capsys):
    class FakeClient:
        @classmethod
        def from_env(cls, **kwargs):
            return cls()

        def query_monthly_bills(self, month):
            return None, "AccessDenied: no permission"

    monkeypatch.setattr(cloud_billing, "HuaweiCloudClient", FakeClient, raising=False)
    assert cli.main(["pull", "--provider", "huawei", "--month", "2026-11"]) == 1
    assert "AccessDenied: no permission" in capsys.readouterr().err


def test_pull_missing_sdk_hints_uvx_and_extra(monkeypatch, capsys):
    def fake_pull(provider, month, region):
        raise ImportError("missing boto3")

    monkeypatch.setattr(cli, "_pull_items", fake_pull)
    assert cli.main(["pull", "--provider", "aws", "--month", "2026-11"]) == 1
    err = capsys.readouterr().err
    assert "missing boto3" in err
    assert 'pip install "cloud-billing[aws]"' in err
    assert 'uvx --from "cloud-billing[aws]" cloud-billing pull --provider aws ...' in err


def test_pull_missing_env_vars_is_readable(monkeypatch, capsys):
    def fake_pull(provider, month, region):
        raise KeyError("missing environment variable(s): AWS_ACCESS_KEY_ID")

    monkeypatch.setattr(cli, "_pull_items", fake_pull)
    assert cli.main(["pull", "--provider", "aws", "--month", "2026-11"]) == 1
    err = capsys.readouterr().err
    assert "missing environment variable(s): AWS_ACCESS_KEY_ID" in err
    assert "docs/authentication.md" in err


def test_month_range_crosses_year_boundary():
    assert cli._month_range("2026-12") == ("2026-12-01", "2027-01-01")


def test_doctor_success_outputs_ok(monkeypatch, capsys):
    monkeypatch.setattr(
        cli,
        "run_doctor",
        lambda provider, region=None: DoctorResult(provider, True, "api", "all good"),
    )
    assert cli.main(["doctor", "--provider", "azure"]) == 0
    assert capsys.readouterr().out == "OK azure: all good\n"


def test_doctor_failure_outputs_hint(monkeypatch, capsys):
    monkeypatch.setattr(
        cli,
        "run_doctor",
        lambda provider, region=None: DoctorResult(
            provider, False, "api", "AccessDenied", hint="attach AliyunBSSReadOnlyAccess"
        ),
    )
    assert cli.main(["doctor", "--provider", "alibaba"]) == 1
    out = capsys.readouterr().out
    assert "FAIL alibaba: AccessDenied" in out
    assert "hint: attach AliyunBSSReadOnlyAccess" in out


@pytest.mark.parametrize("provider", ["alibaba", "aws", "azure", "huawei", "tencent"])
def test_doctor_parser_accepts_all_five_providers(provider, monkeypatch):
    monkeypatch.setattr(
        cli,
        "run_doctor",
        lambda p, region=None: DoctorResult(p, True, "api", "ok"),
    )
    assert cli.main(["doctor", "--provider", provider]) == 0


def test_parser_accepts_region_override():
    parser = cli.build_parser()
    args = parser.parse_args(["doctor", "--provider", "aws", "--region", "us-east-1"])
    assert args.command == "doctor"
    assert args.provider == "aws"
    assert args.region == "us-east-1"
