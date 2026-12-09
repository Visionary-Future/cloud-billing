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

from cloud_billing.common.models import BillingItem

from .types import Group, MetricValue, ResultByTime

# Group-by dimension keys that map onto BillingItem fields.
_INSTANCE_DIMENSION = "INSTANCE_TYPE"
_PRODUCT_CODE_DIMENSION = "SERVICE"


def _metric_amount(
    metrics: Dict[str, MetricValue], metric: str
) -> Optional[Tuple[Decimal, str]]:
    """Return (amount, currency) for the requested metric, or None if absent."""
    value = metrics.get(metric)
    if value is None or value.Amount is None:
        return None
    return Decimal(value.Amount), value.Unit


def _period_parts(start: str, granularity: str) -> Tuple[str, Optional[str]]:
    """Split a period start into (billing_cycle, billing_date).

    MONTHLY: ``YYYY-MM`` cycle, no date. DAILY: ``YYYY-MM`` cycle plus the
    full ``YYYY-MM-DD`` date, matching the canonical model's validator.
    """
    if granularity.upper() == "MONTHLY":
        return start[:7], None
    return start[:7], start


def _join_product(product: str, key: str) -> str:
    parts = [part for part in (product, key) if part]
    return " / ".join(parts)


def _group_to_item(
    billing_cycle: str,
    billing_date: Optional[str],
    group: Group,
    group_by: Optional[List[Dict[str, str]]],
    metric: str,
) -> Optional[BillingItem]:
    amount = _metric_amount(group.Metrics, metric)
    if amount is None:
        return None

    product_name: Optional[str] = None
    product_code: Optional[str] = None
    instance_id: Optional[str] = None
    tags: Dict[str, str] = {}

    for index, key_value in enumerate(group.Keys):
        entry = group_by[index] if group_by and index < len(group_by) else None
        if entry is None:
            product_name = _join_product(product_name or "", key_value)
            continue
        entry_type = entry.get("Type")
        entry_key = entry.get("Key")
        if entry_type == "TAG":
            tags[entry_key or f"tag_{index}"] = key_value
        elif entry_type == "DIMENSION" and entry_key == _INSTANCE_DIMENSION:
            instance_id = key_value
        elif entry_type == "DIMENSION" and entry_key == _PRODUCT_CODE_DIMENSION:
            product_code = key_value
        else:
            product_name = _join_product(product_name or "", key_value)

    return BillingItem(
        billing_cycle=billing_cycle,
        billing_date=billing_date,
        product_name=product_name,
        product_code=product_code,
        instance_id=instance_id,
        amount=float(amount[0]),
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
            to interpret group keys: ``TAG`` entries become ``tags``, the
            ``INSTANCE_TYPE`` dimension becomes ``instance_id``, the
            ``SERVICE`` dimension becomes ``product_code`` and everything
            else folds into ``product_name``.
        metric: Which cost metric maps to ``BillingItem.amount``. Other
            metrics in the response are ignored.
        granularity: "MONTHLY" (default) or "DAILY"; controls whether
            ``billing_date`` is populated.

    Returns:
        One BillingItem per group. For results without groups, one item is
        produced from the period total with no product attribution.
    """
    items: List[BillingItem] = []
    for result in results:
        billing_cycle, billing_date = _period_parts(
            result.TimePeriod["Start"], granularity
        )

        if result.Groups:
            for group in result.Groups:
                item = _group_to_item(
                    billing_cycle, billing_date, group, group_by, metric
                )
                if item is not None:
                    items.append(item)
        elif result.Total is not None:
            amount = _metric_amount(result.Total, metric)
            if amount is not None:
                items.append(
                    BillingItem(
                        billing_cycle=billing_cycle,
                        billing_date=billing_date,
                        amount=float(amount[0]),
                        currency=amount[1],
                    )
                )

    return items
