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

"""Retry behavior of provider clients through the shared retry layer.

Alibaba retry behavior is covered in test_alibaba_client.py; this file
covers the providers that adopted the common retry layer afterwards.
"""

from unittest.mock import MagicMock, patch

import pytest
import requests
from botocore.exceptions import ClientError, EndpointConnectionError
from huaweicloudsdkcore.exceptions import ServiceResponseException
from tencentcloud.common.exception.tencent_cloud_sdk_exception import (
    TencentCloudSDKException,
)

from cloud_billing.aws_cloud.client import AWSCloudClient
from cloud_billing.azure_cloud.client import AzureCloudClient
from cloud_billing.huawei_cloud.client import HuaweiCloudClient
from cloud_billing.kubecost.client import KubecostClient
from cloud_billing.tencent_cloud.client import TencentCloudClient

RETRY_SLEEP = "cloud_billing.common.retry.time.sleep"


def _mock_huawei_response(items=None):
    resp = MagicMock()
    resp.to_dict.return_value = {
        "bill_sums": items or [],
        "total_count": len(items or []),
        "currency": "CNY",
    }
    return resp


class _SDKError(TencentCloudSDKException):
    """TencentCloudSDKException stand-in with per-instance attributes."""

    def __init__(self, code: str = "InternalError", message: str = "boom"):
        super().__init__()
        self.code = code
        self.message = message
        self.requestId = "req-1"


class _ClientError(ClientError):
    def __init__(self, status: int, code: str):
        super().__init__()
        self.response = {
            "ResponseMetadata": {"HTTPStatusCode": status},
            "Error": {"Code": code},
        }


# ---------------------------------------------------------------------------
# Huawei — ServiceResponseException status-based retry
# ---------------------------------------------------------------------------
class TestHuaweiRetry:
    @pytest.fixture
    def client(self):
        client = HuaweiCloudClient("ak", "sk", "domain-1")
        client._bss_client = MagicMock()
        return client

    def test_retries_5xx_then_succeeds(self, client, monkeypatch):
        sleeps = []
        monkeypatch.setattr(RETRY_SLEEP, sleeps.append)
        client._bss_client.show_customer_monthly_sum.side_effect = [
            ServiceResponseException(status_code=503, error_code="SYS.0503", error_msg="gateway error"),
            _mock_huawei_response(),
        ]

        result, error = client.query_monthly_bill_summary("2025-12")

        assert error is None
        assert result == []
        assert client._bss_client.show_customer_monthly_sum.call_count == 2
        assert sleeps == [1.0]

    def test_retries_network_error_then_succeeds(self, client, monkeypatch):
        sleeps = []
        monkeypatch.setattr(RETRY_SLEEP, sleeps.append)
        client._bss_client.show_customer_monthly_sum.side_effect = [
            ServiceResponseException(status_code=0, error_code="ConnectionError", error_msg="unreachable"),
            _mock_huawei_response(),
        ]

        result, error = client.query_monthly_bill_summary("2025-12")

        assert error is None
        assert result == []
        assert sleeps == [1.0]

    def test_4xx_fails_fast_without_retry(self, client, monkeypatch):
        sleeps = []
        monkeypatch.setattr(RETRY_SLEEP, sleeps.append)
        client._bss_client.show_customer_monthly_sum.side_effect = ServiceResponseException(
            status_code=403, error_code="AUTH.0001", error_msg="forbidden"
        )

        result, error = client.query_monthly_bill_summary("2025-12")

        assert result is None
        assert "forbidden" in error
        assert client._bss_client.show_customer_monthly_sum.call_count == 1
        assert sleeps == []

    def test_exhaustion_returns_last_error(self, client, monkeypatch):
        monkeypatch.setattr(RETRY_SLEEP, lambda s: None)
        client._bss_client.show_customer_monthly_sum.side_effect = ServiceResponseException(
            status_code=500, error_code="SYS.0001", error_msg="internal error"
        )

        result, error = client.query_monthly_bill_summary("2025-12")

        assert result is None
        assert "internal error" in error
        assert client._bss_client.show_customer_monthly_sum.call_count == 3


# ---------------------------------------------------------------------------
# Tencent — error-code based retry
# ---------------------------------------------------------------------------
class TestTencentRetry:
    @pytest.fixture
    def client(self):
        client = TencentCloudClient("sid", "skey")
        client._client = MagicMock()
        return client

    def test_retries_internal_error_then_succeeds(self, client, monkeypatch):
        sleeps = []
        monkeypatch.setattr(RETRY_SLEEP, sleeps.append)
        operation = MagicMock(side_effect=[_SDKError(code="InternalError"), "ok"])

        result = client._call_with_retry(operation, what="fetch bill detail")

        assert result == "ok"
        assert operation.call_count == 2
        assert sleeps == [1.0]

    def test_retries_request_limit_exceeded(self, client, monkeypatch):
        monkeypatch.setattr(RETRY_SLEEP, lambda s: None)
        operation = MagicMock(side_effect=[_SDKError(code="RequestLimitExceeded"), "ok"])

        result = client._call_with_retry(operation, what="fetch bill detail")

        assert result == "ok"

    def test_non_retryable_code_fails_fast(self, client, monkeypatch):
        sleeps = []
        monkeypatch.setattr(RETRY_SLEEP, sleeps.append)
        operation = MagicMock(side_effect=_SDKError(code="AuthFailure.SecretIdNotFound", message="bad secret"))

        with pytest.raises(TencentCloudSDKException) as exc_info:
            client._call_with_retry(operation, what="fetch bill detail")

        assert operation.call_count == 1
        assert sleeps == []
        assert "Failed to fetch bill detail: bad secret" in str(exc_info.value)

    def test_exhaustion_wraps_last_error_with_context(self, client, monkeypatch):
        monkeypatch.setattr(RETRY_SLEEP, lambda s: None)
        operation = MagicMock(side_effect=_SDKError(code="InternalError", message="still down"))

        with pytest.raises(TencentCloudSDKException) as exc_info:
            client._call_with_retry(operation, what="fetch resource summary")

        error = exc_info.value
        assert operation.call_count == 3
        assert error.code == "InternalError"
        assert "Failed to fetch resource summary: still down" in str(error)
        assert isinstance(error.__cause__, TencentCloudSDKException)


# ---------------------------------------------------------------------------
# AWS — botocore error based retry
# ---------------------------------------------------------------------------
class TestAWSRetry:
    @pytest.fixture
    def client(self):
        with patch("boto3.Session"), patch("boto3.Session.client"):
            client = AWSCloudClient("AKIATEST", "test-secret")
            client._ce_client = MagicMock()
            return client

    @staticmethod
    def _response():
        return {"ResultsByTime": [], "NextPageToken": None}

    def test_retries_network_error_then_succeeds(self, client, monkeypatch):
        sleeps = []
        monkeypatch.setattr(RETRY_SLEEP, sleeps.append)
        client._ce_client.get_cost_and_usage.side_effect = [
            EndpointConnectionError("endpoint unreachable"),
            self._response(),
        ]

        result = client.get_cost_and_usage({"Start": "2025-01-01", "End": "2025-02-01"})

        assert result == []
        assert client._ce_client.get_cost_and_usage.call_count == 2
        assert sleeps == [1.0]

    def test_retries_throttling_client_error(self, client, monkeypatch):
        monkeypatch.setattr(RETRY_SLEEP, lambda s: None)
        client._ce_client.get_cost_and_usage.side_effect = [
            _ClientError(status=429, code="ThrottlingException"),
            self._response(),
        ]

        result = client.get_cost_and_usage({"Start": "2025-01-01", "End": "2025-02-01"})

        assert result == []

    def test_4xx_client_error_fails_fast(self, client, monkeypatch):
        sleeps = []
        monkeypatch.setattr(RETRY_SLEEP, sleeps.append)
        client._ce_client.get_cost_and_usage.side_effect = _ClientError(status=403, code="AccessDenied")

        with pytest.raises(ClientError):
            client.get_cost_and_usage({"Start": "2025-01-01", "End": "2025-02-01"})

        assert client._ce_client.get_cost_and_usage.call_count == 1
        assert sleeps == []

    def test_exhaustion_re_raises_last_botocore_error(self, client, monkeypatch):
        monkeypatch.setattr(RETRY_SLEEP, lambda s: None)
        client._ce_client.get_cost_and_usage.side_effect = _ClientError(status=503, code="ServiceUnavailable")

        with pytest.raises(ClientError) as exc_info:
            client.get_cost_and_usage({"Start": "2025-01-01", "End": "2025-02-01"})

        assert client._ce_client.get_cost_and_usage.call_count == 3
        assert exc_info.value.response["Error"]["Code"] == "ServiceUnavailable"


# ---------------------------------------------------------------------------
# Kubecost — HTTP based retry
# ---------------------------------------------------------------------------
class TestKubecostRetry:
    @pytest.fixture
    def client(self):
        return KubecostClient("http://fake-kubecost")

    @staticmethod
    def _response():
        resp = MagicMock()
        resp.status_code = 200
        resp.json.return_value = {}
        return resp

    def test_retries_network_error_then_succeeds(self, client, monkeypatch):
        sleeps = []
        monkeypatch.setattr(RETRY_SLEEP, sleeps.append)
        with patch(
            "cloud_billing.kubecost.client.requests.Session.get",
            side_effect=[requests.ConnectionError("down"), self._response()],
        ):
            data, error = client._make_request("/model/allocation")

        assert data == {}
        assert error is None
        assert sleeps == [1.0]

    def test_retries_5xx_then_succeeds(self, client, monkeypatch):
        monkeypatch.setattr(RETRY_SLEEP, lambda s: None)
        resp500 = MagicMock()
        resp500.status_code = 500
        resp500.text = "Internal Server Error"
        with patch(
            "cloud_billing.kubecost.client.requests.Session.get",
            side_effect=[resp500, self._response()],
        ):
            data, error = client._make_request("/model/allocation")

        assert data == {}
        assert error is None

    def test_4xx_fails_fast_without_retry(self, client, monkeypatch):
        sleeps = []
        monkeypatch.setattr(RETRY_SLEEP, sleeps.append)
        resp404 = MagicMock()
        resp404.status_code = 404
        resp404.text = "not found"
        with patch("cloud_billing.kubecost.client.requests.Session.get", return_value=resp404) as mock_get:
            data, error = client._make_request("/model/allocation")

        assert data is None
        assert "404" in error
        assert mock_get.call_count == 1
        assert sleeps == []

    def test_exhaustion_returns_last_error_message(self, client, monkeypatch):
        monkeypatch.setattr(RETRY_SLEEP, lambda s: None)
        resp500 = MagicMock()
        resp500.status_code = 500
        resp500.text = "Internal Server Error"
        with patch("cloud_billing.kubecost.client.requests.Session.get", return_value=resp500):
            data, error = client._make_request("/model/allocation")

        assert data is None
        assert "HTTP 500" in error


# ---------------------------------------------------------------------------
# Azure — network-level retry around HTTP calls
# ---------------------------------------------------------------------------
class TestAzureRetry:
    @pytest.fixture
    def client(self):
        return AzureCloudClient("tenant", "client", "secret")

    def test_token_retries_network_error_then_succeeds(self, client, monkeypatch):
        sleeps = []
        monkeypatch.setattr(RETRY_SLEEP, sleeps.append)
        good = MagicMock()
        good.status_code = 200
        good.json.return_value = {"access_token": "tok-1"}
        with patch(
            "cloud_billing.azure_cloud.client.requests.post",
            side_effect=[requests.ConnectionError("down"), good],
        ) as mock_post:
            token, error = client.get_access_token()

        assert token == "tok-1"
        assert error is None
        assert mock_post.call_count == 2
        assert sleeps == [1.0]

    def test_report_retries_network_error_then_succeeds(self, client, monkeypatch):
        monkeypatch.setattr(RETRY_SLEEP, lambda s: None)
        client._current_token = "tok-1"
        good = MagicMock()
        good.status_code = 200
        good.json.return_value = {"rows": []}
        with patch.object(client.session, "get", side_effect=[requests.ConnectionError("down"), good]):
            data, error = client.get_ri_report("https://poll.url")

        assert data == {"rows": []}
        assert error is None

    def test_non_retryable_exception_propagates(self, client, monkeypatch):
        """Non-RequestException errors (e.g. validation) never retry."""
        sleeps = []
        monkeypatch.setattr(RETRY_SLEEP, sleeps.append)
        client._current_token = "tok-1"
        with patch.object(client.session, "get", side_effect=ValueError("bad call")):
            # check_ri_report_once catches generic Exception into its error slot
            status, csv_url, error = client.check_ri_report_once("https://poll.url")

        assert status == "error"
        assert "bad call" in error
        assert sleeps == []
