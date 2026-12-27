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

"""Command-line entry point: ``cloud-billing pull`` and ``cloud-billing doctor``.

Vendor SDKs are optional extras, so provider clients are imported lazily and
missing dependencies produce an install/uvx hint instead of a raw traceback.
"""

import argparse
import csv
import json
import re
import sys
from datetime import date
from pathlib import Path
from typing import Any, Optional, Sequence, TextIO

from cloud_billing.common.models import BillingItem
from cloud_billing.common.utils import sanitize_csv_value
from cloud_billing.doctor import (
    DEFAULT_REGIONS,
    DOCTOR_PROVIDERS,
    PROVIDER_EXTRAS,
    run_doctor,
)

PULL_PROVIDERS: tuple[str, ...] = ("alibaba", "aws", "huawei", "tencent")
_MONTH_PATTERN = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
_MONTH_FORMAT = "expected YYYY-MM, e.g. 2026-11"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="cloud-billing",
        description="Pull multi-cloud billing data as CSV and check provider access.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    pull = subparsers.add_parser(
        "pull",
        help="Fetch one month of normalized BillingItem rows as CSV",
        description=(
            "Fetch one month of normalized BillingItem rows. Azure is not "
            "available here because it only exposes the RI billing report."
        ),
    )
    pull.add_argument("--provider", required=True, choices=PULL_PROVIDERS)
    pull.add_argument("--month", required=True, type=_parse_month, help="Billing month in YYYY-MM format")
    pull.add_argument("--csv", metavar="PATH", help="Write CSV to PATH (default: stdout)")
    pull.add_argument("--region", help="Provider region override")
    pull.set_defaults(func=_cmd_pull)

    doctor = subparsers.add_parser(
        "doctor",
        help="Check credentials and billing read permissions for one provider",
    )
    doctor.add_argument("--provider", required=True, choices=DOCTOR_PROVIDERS)
    doctor.add_argument("--region", help="Provider region override")
    doctor.set_defaults(func=_cmd_doctor)

    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


def _parse_month(value: str) -> str:
    if not _MONTH_PATTERN.match(value):
        raise argparse.ArgumentTypeError(_MONTH_FORMAT)
    return value


def _cmd_pull(args: argparse.Namespace) -> int:
    try:
        items = _pull_items(args.provider, args.month, args.region)
        if args.csv:
            path = Path(args.csv)
            with path.open("w", encoding="utf-8", newline="") as handle:
                _write_csv(items, handle)
            print(f"Wrote {len(items)} billing item(s) to {path}", file=sys.stderr)
        else:
            _write_csv(items, sys.stdout)
    except ImportError as exc:
        print(f"error: {_provider_import_error(args.provider, exc)}", file=sys.stderr)
        return 1
    except KeyError as exc:
        detail = exc.args[0] if exc.args else str(exc)
        print(f"error: {detail}; see docs/authentication.md", file=sys.stderr)
        return 1
    except Exception as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


def _cmd_doctor(args: argparse.Namespace) -> int:
    result = run_doctor(args.provider, region=args.region)
    status = "OK" if result.ok else "FAIL"
    print(f"{status} {result.provider}: {result.message}")
    if result.hint:
        print(f"hint: {result.hint}")
    return 0 if result.ok else 1


def _pull_items(provider: str, month: str, region: Optional[str]) -> list[BillingItem]:
    import cloud_billing

    if provider == "alibaba":
        client = cloud_billing.AlibabaCloudClient.from_env(region_id=region or DEFAULT_REGIONS["alibaba"])
        return list(client.fetch_billing_items_by_billing_cycle(month))

    if provider == "aws":
        client = cloud_billing.AWSCloudClient.from_env(region_name=region or DEFAULT_REGIONS["aws"])
        start, end = _month_range(month)
        return list(
            client.get_billing_items(
                time_period={"Start": start, "End": end},
                group_by=[{"Type": "DIMENSION", "Key": "SERVICE"}],
            )
        )

    if provider == "huawei":
        client = cloud_billing.HuaweiCloudClient.from_env(region_id=region or DEFAULT_REGIONS["huawei"])
        items, error = client.query_monthly_bills(month)
        if error:
            raise RuntimeError(error)
        return list(items or [])

    if provider == "tencent":
        client = cloud_billing.TencentCloudClient.from_env(region=region or DEFAULT_REGIONS["tencent"])
        return list(client.fetch_billing_items_by_billing_cycle(month))

    raise ValueError(f"unsupported provider: {provider}")


def _month_range(month: str) -> tuple[str, str]:
    start = date.fromisoformat(f"{month}-01")
    if start.month == 12:
        end = date(start.year + 1, 1, 1)
    else:
        end = date(start.year, start.month + 1, 1)
    return start.isoformat(), end.isoformat()


def _write_csv(items: Sequence[BillingItem], stream: TextIO) -> None:
    fieldnames = list(BillingItem.model_fields)
    writer = csv.DictWriter(stream, fieldnames=fieldnames, lineterminator="\n")
    writer.writeheader()
    for item in items:
        row: dict[str, Any] = item.model_dump()
        row["tags"] = json.dumps(row["tags"], ensure_ascii=False, sort_keys=True)
        writer.writerow({key: sanitize_csv_value(val) for key, val in row.items()})


def _provider_import_error(provider: str, exc: ImportError) -> str:
    extra = PROVIDER_EXTRAS.get(provider)
    if not extra:
        return str(exc)
    return (
        f"{exc}\n"
        f'install the provider extra: pip install "cloud-billing[{extra}]"\n'
        f"or run it without installing: "
        f'uvx --from "cloud-billing[{extra}]" cloud-billing pull --provider {provider} ...'
    )


if __name__ == "__main__":
    raise SystemExit(main())
