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

from datetime import datetime, timezone
from typing import Any, Optional, Union

from dateutil.relativedelta import relativedelta


# Spreadsheet programs execute cell text that starts with these characters
# (OWASP CSV injection guidance). Billing strings come from cloud provider
# APIs, so product names and tags are attacker-influenceable in principle.
_FORMULA_PREFIXES = ("=", "+", "@", "\t", "\r")


def sanitize_csv_value(value: Any) -> Any:
    """Defuse spreadsheet formula injection in one CSV cell value.

    String cells beginning with ``=``, ``+``, ``@``, tab or CR get a leading
    apostrophe, which spreadsheet programs display literally instead of
    executing. Strings starting with ``-`` are only defused when the rest is
    not numeric, so values like ``-123.45`` survive untouched. Non-string
    values are returned unchanged.

    Args:
        value: Any cell value from a billing record.

    Returns:
        The value, prefixed with ``'`` when it could execute as a formula.
    """
    if not isinstance(value, str) or not value:
        return value
    first = value[0]
    if first == "-":
        if value[1:].replace(",", "").replace(".", "").isdigit():
            return value
    elif first not in _FORMULA_PREFIXES:
        return value
    return "'" + value


def get_billing_cycle(output: str = "string") -> Union[str, datetime]:
    """Return the previous billing month (``YYYY-MM`` or a ``datetime``).

    Uses the caller's local clock on purpose: "last month" means the month
    that just ended for the user, which matches what cloud billing consoles
    show. Switching to UTC would return a stale month around the boundary.
    """
    current_month = datetime.now() - relativedelta(months=1)
    if output == "string":
        return current_month.strftime("%Y-%m")
    return current_month


def to_iso_timestamp(
    timestamp: Optional[Union[int, float, str, datetime]],
    unit: str = "ms",
) -> Optional[str]:
    """Convert a provider timestamp to ISO 8601 UTC (``YYYY-MM-DDTHH:MM:SSZ``).

    Providers report metric timestamps in three shapes: epoch milliseconds
    (Alibaba, Huawei), epoch seconds (Tencent) and aware datetimes (AWS).
    This is the single conversion entry for all of them so callers consume
    one format across clouds.

    Args:
        timestamp: Epoch milliseconds (``unit="ms"``, default), epoch
            seconds (``unit="s"``), or a :class:`datetime.datetime`. Naive
            datetimes are treated as UTC. ``None`` / empty input yields
            ``None``.
        unit: Unit of an epoch timestamp: ``"ms"`` or ``"s"``. Ignored for
            datetime input.

    Returns:
        ISO 8601 UTC string, or ``None`` when the input is missing or
        unparseable.
    """
    if timestamp is None or timestamp == "":
        return None
    if isinstance(timestamp, datetime):
        if timestamp.tzinfo is None:
            timestamp = timestamp.replace(tzinfo=timezone.utc)
        return timestamp.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    try:
        seconds = int(timestamp) / (1000 if unit == "ms" else 1)
        return datetime.fromtimestamp(seconds, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    except (OverflowError, OSError, ValueError):
        return None
