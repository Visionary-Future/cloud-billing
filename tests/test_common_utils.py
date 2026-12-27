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

"""Unit tests for common utilities."""

from datetime import datetime

from cloud_billing.common.utils import get_billing_cycle, sanitize_csv_value


def test_get_billing_cycle_string():
    result = get_billing_cycle()
    assert isinstance(result, str)
    assert len(result) == 7  # YYYY-MM


def test_get_billing_cycle_datetime():
    result = get_billing_cycle(output="datetime")
    assert isinstance(result, datetime)


def test_sanitize_csv_value_defuses_formula_prefixes():
    for raw in ("=1+1", "+cmd", "@SUM(A1)", "\tx", "\rx", "-cmd"):
        assert sanitize_csv_value(raw) == "'" + raw


def test_sanitize_csv_value_keeps_numeric_looking_values():
    assert sanitize_csv_value("-123.45") == "-123.45"
    assert sanitize_csv_value("-1,234") == "-1,234"
    assert sanitize_csv_value("-42") == "-42"
    assert sanitize_csv_value("42") == "42"


def test_sanitize_csv_value_passes_through_safe_values():
    assert sanitize_csv_value("ECS") == "ECS"
    assert sanitize_csv_value("") == ""
    assert sanitize_csv_value(1.5) == 1.5
    assert sanitize_csv_value(None) is None
