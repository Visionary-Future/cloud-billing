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

"""Tests for the playground API entry point (api/index.py).

Skipped when the [saas] extra (fastapi/httpx) is not installed — the bare
install CI job must still be able to import the test suite.
"""

import asyncio

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient  # noqa: E402

import api.index  # noqa: E402


@pytest.fixture(scope="module")
def client():
    with TestClient(api.index.app) as c:
        yield c


def test_health_prefixed(client):
    """Local dev path: uvicorn serves the full /api-prefixed path."""
    assert client.get("/api/health").status_code == 200


def test_health_vercel_stripped_path(client):
    """Vercel mounts api/index.py at /api and strips the prefix from paths."""
    assert client.get("/health").status_code == 200


def test_root_serves_spa(client):
    assert client.get("/").status_code == 200


def test_docs_untouched(client):
    assert client.get("/docs").status_code == 200


def test_unknown_path_still_404(client):
    assert client.get("/definitely-not-a-route").status_code == 404


def test_bare_provider_endpoint_rewritten(client):
    """A stripped POST must reach the handler (422 validation), not the
    static mount (405)."""
    resp = client.post(
        "/alibaba/billing",
        json={
            "access_key_id": "x",
            "access_key_secret": "y",
            "region_id": "cn-shanghai",
            "billing_cycle": "2026-11",
            "billing_date": "not-a-date",
        },
    )
    assert resp.status_code == 422


def test_log_and_raise_detail_is_chinese():
    """Client-facing error details are Chinese (the UI language)."""
    exc = api.index._log_and_raise(502, "AWS", "boom")
    assert "参考编号" in exc.detail
    assert "AWS" in exc.detail


def test_csv_empty_404_detail_is_chinese():
    with pytest.raises(Exception, match="没有找到账单数据") as excinfo:
        api.index._csv_response([], "test.csv")
    assert excinfo.value.status_code == 404


def test_csv_response_defuses_formula_cells():
    """String cells that could execute in a spreadsheet get defused;
    numeric-looking cells are untouched."""
    rows = [{"product_name": "=SUM(A1)", "amount": "-123.45"}]
    response = api.index._csv_response(rows, "test.csv", fieldnames=["product_name", "amount"])

    async def _body() -> str:
        return "".join([chunk async for chunk in response.body_iterator])

    body = asyncio.run(_body())
    assert "'=SUM(A1)" in body
    assert ",-123.45" in body
