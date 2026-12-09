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
from typing import Optional, Union

from dateutil.relativedelta import relativedelta


def get_billing_cycle(output: str = "string") -> Union[str, datetime]:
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
