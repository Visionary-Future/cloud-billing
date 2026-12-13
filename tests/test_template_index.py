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

"""Tests for the frontend template (api/templates/index.html).

Content-level checks on top of the route-level test in test_api_index.py:
tabs/panels stay paired, and the typography cleanup (no emoji, no
letter-spaced Chinese labels, tabular-nums, money columns right-aligned)
does not regress.

Skipped when the [saas] extra (fastapi/httpx) is not installed.
"""

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient  # noqa: E402

import api.index  # noqa: E402

TABS = ["alibaba", "aws", "azure", "huawei", "tencent", "kubecost"]


@pytest.fixture(scope="module")
def client():
    with TestClient(api.index.app) as c:
        yield c


@pytest.fixture(scope="module")
def html(client) -> str:
    resp = client.get("/")
    assert resp.status_code == 200
    assert "text/html" in resp.headers["content-type"]
    return resp.text


def test_lang_is_zh_cn(html):
    assert 'lang="zh-CN"' in html


def test_every_tab_has_button_and_panel(html):
    for tab in TABS:
        assert f'id="tab-{tab}"' in html
        assert f'id="panel-{tab}"' in html
        assert f'id="form-{tab}"' in html


def test_table_renderer_supports_money_columns(html):
    """Money columns get text-right; labels like Currency/CostUnit/InternetIP stay left."""
    assert "function isMoneyColumn" in html
    assert "text-right" in html
    # Labels that share a money token (CostUnit, ListPriceUnit, BudgetName,
    # Currency) and IP fields ("InternetIP" contains "net") stay left.
    assert "/currency|rate|code|unit|name/" in html
    assert "|net|" not in html


def test_no_emoji_decoration(html):
    for emoji in ["☁", "✅", "↓"]:
        assert emoji not in html


def test_no_letter_spaced_chinese_labels(html):
    """uppercase + tracking-wide is a Latin small-caps habit; Chinese has none."""
    assert "uppercase tracking-wide" not in html
    assert "font-bold" not in html


def test_font_stack_and_tabular_nums(html):
    assert "PingFang SC" in html
    assert "tabular-nums" in html


def test_azure_status_uses_fullwidth_ellipsis(html):
    assert "请稍候……" in html
    assert "请求……" in html