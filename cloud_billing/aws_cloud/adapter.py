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

"""Adapter that converts AWS Cost Explorer responses into common BillingItem."""

from decimal import Decimal
from typing import Dict, List, Optional, Tuple

from cloud_billing.common.types import BillingItem

from .types import Group, MetricValue, ResultByTime

# Group-by dimension keys that map onto BillingItem fields.
_INSTANCE_DIMENSION = "INSTANCE_TYPE"


def _metric_amount(
    metrics: Dict[str, MetricValue], metric: str
) -> Optional[Tuple[Decimal, str]]:
    """Return (amount, currency) for the requested metric, or None if absent."""
    value = metrics.get(metric)
    if value is None or value.Amount is None:
        return None
    return Decimal(value.Amount), value.Unit


def _period_label(start: str, granularity: str) -> str:
    if granularity.upper() == "MONTHLY":
        return start[:7]
    return start


def _join_product(product: str, key: str) -> str:
    parts = [part for part in (product, key) if part]
    return " / ".join(parts)


def _group_to_item(
    period: str, group: Group, group_by: Optional[List[Dict[str, str]]], metric: str
) -> Optional[BillingItem]:
    amount = _metric_amount(group.Metrics, metric)
    if amount is None:
        return None

    product = ""
    instance_id: Optional[str] = None
    tags: Dict[str, str] = {}

    for index, key_value in enumerate(group.Keys):
        entry = group_by[index] if group_by and index < len(group_by) else None
        if entry is not None and entry.get("Type") == "TAG":
            tags[entry.get("Key", f"tag_{index}")] = key_value
        elif entry is not None and entry.get("Key") == _INSTANCE_DIMENSION:
            instance_id = key_value
        else:
            product = _join_product(product, key_value)

    return BillingItem(
        billing_period=period,
        product=product,
        instance_id=instance_id,
        amount=amount[0],
        currency=amount[1],
        tags=tags,
    )


def to_billing_items(
    results: List[ResultByTime],
    group_by: Optional[List[Dict[str, str]]] = None,
    metric: str = "UnblendedCost",
    granularity: str = "MONTHLY",
) -> List[BillingItem]:
    """Convert Cost Explorer results into unified BillingItem objects.

    Args:
        results: Merged results from :meth:`AWSCloudClient.get_cost_and_usage`.
        group_by: The same group-by definitions passed to the API call. Used
            to interpret group keys: ``TAG`` entries become ``tags``,
            ``INSTANCE_TYPE`` becomes ``instance_id`` and everything else
            folds into ``product``.
        metric: Which cost metric maps to ``BillingItem.amount``. Other
            metrics in the response are ignored.
        granularity: "MONTHLY" (default) or "DAILY"; controls whether
            ``billing_period`` is ``YYYY-MM`` or ``YYYY-MM-DD``.

    Returns:
        One BillingItem per group. For results without groups, one item is
        produced from the period total with an empty ``product``.
    """
    items: List[BillingItem] = []
    for result in results:
        period = _period_label(result.TimePeriod["Start"], granularity)

        if result.Groups:
            for group in result.Groups:
                item = _group_to_item(period, group, group_by, metric)
                if item is not None:
                    items.append(item)
        elif result.Total is not None:
            amount = _metric_amount(result.Total, metric)
            if amount is not None:
                items.append(
                    BillingItem(
                        billing_period=period,
                        product="",
                        amount=amount[0],
                        currency=amount[1],
                    )
                )

    return items
