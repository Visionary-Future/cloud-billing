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

import csv
import json
import logging
import time
from collections.abc import Generator
from dataclasses import dataclass
from typing import Any, Dict, Optional, Sequence, Tuple

import requests
from requests_toolbelt.multipart import encoder

from cloud_billing.common.async_utils import async_call
from cloud_billing.common.credentials import AzureCredentials
from cloud_billing.common.retry import (
    DEFAULT_BACKOFF_SECONDS,
    DEFAULT_MAX_RETRIES,
    DEFAULT_RETRYABLE_HTTP_STATUSES,
    RetryConfig,
    RetryExhaustedError,
    retry_call,
)

from .types import BillingRecord

logger = logging.getLogger(__name__)


def _is_retryable(error: BaseException) -> bool:
    """Classify HTTP errors for the shared retry loop.

    Only network-level failures retry; HTTP status codes (4xx/5xx) are
    handled by the methods' own response logic, which must stay intact.
    """
    return isinstance(error, requests.RequestException)


@dataclass
class BlobInfo:
    """Blob info data structure."""

    status: str
    manifest: Dict[str, Any]


@dataclass
class RiUrlRequest:
    """Request parameters for the RI billing URL."""

    metric: str
    time_period: Dict[str, str]


class AzureCloudClient:

    """Client for Azure Cost Management Reserved Instance billing reports.

    Endpoints are hard-coded to Azure China (21Vianet:
    ``*.chinacloudapi.cn`` / ``login.partner.microsoftonline.cn``); global
    Azure tenants (``management.azure.com``) are not supported.
    """

    TOKEN_URL_TEMPLATE = "https://login.partner.microsoftonline.cn/{tenant_id}/oauth2/token?api-version=1.0"
    AUTH_RESOURCE = "https://management.chinacloudapi.cn"

    BILLING_API_VERSION = "2023-08-01"
    BILLING_BASE_URL = "https://management.chinacloudapi.cn/providers/Microsoft.Billing/billingAccounts/{}/providers/Microsoft.CostManagement/generateCostDetailsReport"
    POLLING_INTERVAL = 30

    def __init__(
        self,
        tenant_id: Optional[str] = None,
        client_id: Optional[str] = None,
        client_secret: Optional[str] = None,
        max_retries: int = DEFAULT_MAX_RETRIES,
        retry_backoff_seconds: Sequence[float] = DEFAULT_BACKOFF_SECONDS,
        *,
        credentials: Optional[AzureCredentials] = None,
    ):
        """
        Initialize the Azure Cloud client.

        Credentials may be passed positionally (backward compatible) or as a
        single ``credentials=AzureCredentials(...)`` object; see
        docs/authentication.md.

        :param tenant_id: Azure tenant ID.
        :param client_id: Application (client) ID.
        :param client_secret: Client secret.
        :param max_retries: Max attempts per request for transient network failures.
        :param retry_backoff_seconds: Backoff delays between retries; cycled
            from the start if fewer entries than retries.
        :param credentials: AzureCredentials; takes precedence over the
            positional service principal arguments.
        """
        if credentials is None:
            credentials = AzureCredentials(
                tenant_id=tenant_id, client_id=client_id, client_secret=client_secret
            )
        self.credentials = credentials
        self.tenant_id = credentials.tenant_id
        self.client_id = credentials.client_id
        self.client_secret = credentials.client_secret
        self.max_retries = max_retries
        self.retry_backoff_seconds = retry_backoff_seconds
        self._retry_config = RetryConfig(
            max_retries=max_retries,
            backoff_seconds=tuple(retry_backoff_seconds),
            retryable_http_statuses=DEFAULT_RETRYABLE_HTTP_STATUSES,
        )
        self.session = requests.Session()
        self._current_token = None

    @classmethod
    def from_env(
        cls,
        max_retries: int = DEFAULT_MAX_RETRIES,
        retry_backoff_seconds: Sequence[float] = DEFAULT_BACKOFF_SECONDS,
    ) -> "AzureCloudClient":
        """Create a client from AZURE_TENANT_ID / AZURE_CLIENT_ID / AZURE_CLIENT_SECRET."""
        return cls(
            max_retries=max_retries,
            retry_backoff_seconds=retry_backoff_seconds,
            credentials=AzureCredentials.from_env(),
        )

    def _on_retry(self, error: BaseException, attempt: int, max_retries: int) -> None:
        logger.warning("Request failed (%s), retry %d/%d", error, attempt, max_retries)

    def _prepare_auth_form_data(self) -> encoder.MultipartEncoder:
        """Prepare the multipart form data required for authentication."""
        return encoder.MultipartEncoder(
            fields={
                "client_id": self.client_id,
                "client_secret": self.client_secret,
                "grant_type": "client_credentials",
                "Resource": self.AUTH_RESOURCE,
            }
        )

    def _validate_token_response(self, response: requests.Response) -> Tuple[Optional[str], Optional[str]]:
        """Validate and parse the token response."""
        if response.status_code != 200:
            error_msg = f"HTTP request failed with status code: {response.status_code}"
            return None, error_msg

        try:
            token_data = response.json()
            access_token = token_data.get("access_token")
            if not access_token:
                return None, "access_token not found in response"
            return access_token, None
        except json.JSONDecodeError:
            return None, "Response is not valid JSON"
        except Exception as e:
            return None, f"Error parsing response: {str(e)}"

    def get_access_token(self) -> Tuple[Optional[str], Optional[str]]:
        """
        Retrieve an Azure access token.

        :return: Tuple (access_token, error).
                 Returns (token, None) on success.
                 Returns (None, error_message) on failure.
        """
        try:
            token_url = self.TOKEN_URL_TEMPLATE.format(tenant_id=self.tenant_id)
            form = self._prepare_auth_form_data()

            headers = {"Content-Type": form.content_type}
            response = retry_call(
                lambda: requests.post(token_url, data=form, headers=headers),
                self._retry_config,
                is_retryable=_is_retryable,
                on_retry=self._on_retry,
            )

            token, error = self._validate_token_response(response)
            if not error:
                self._current_token = token
            return token, error
        except RetryExhaustedError as e:
            return None, f"Request failed: {e.last_error}"
        except requests.exceptions.RequestException as e:
            return None, f"Request failed: {str(e)}"
        except Exception as e:
            return None, f"Unknown error: {str(e)}"

    def refresh_token(self) -> Tuple[Optional[str], Optional[str]]:
        """
        Refresh the access token.

        :return: Tuple (access_token, error).
        """
        return self.get_access_token()

    def _build_billing_request_url(self, billing_account_id: str) -> str:
        """Build the billing report request URL."""
        return self.BILLING_BASE_URL.format(billing_account_id) + f"?api-version={self.BILLING_API_VERSION}"

    def _prepare_billing_request_params(self, start_date: str, end_date: str, metric: str) -> Dict[str, Any]:
        """Prepare the billing report request parameters."""
        return {"metric": metric, "timePeriod": {"start": start_date, "end": end_date}}

    def get_ri_location(
        self, billing_account_id: str, start_date: str, end_date: str, metric: str, token: Optional[str] = None
    ) -> Tuple[Optional[str], Optional[str]]:
        """
        Request the RI billing report and return the polling location URL.

        :param billing_account_id: Billing account ID.
        :param start_date: Start date (YYYY-MM-DD).
        :param end_date: End date (YYYY-MM-DD).
        :param metric: Cost metric (e.g. ActualCost).
        :param token: Access token (optional; cached token is used if not provided).
        :return: Tuple (location_url, error).
        """
        use_token = token if token else self._current_token
        if not use_token:
            return None, "No valid access token provided"

        try:
            url = self._build_billing_request_url(billing_account_id)
            params = self._prepare_billing_request_params(start_date, end_date, metric)

            headers = {"Authorization": f"Bearer {use_token}", "Content-Type": "application/json"}

            response = retry_call(
                lambda: self.session.post(url, headers=headers, json=params),
                self._retry_config,
                is_retryable=_is_retryable,
                on_retry=self._on_retry,
            )

            if response.status_code == 202:
                location = response.headers.get("Location")
                if location:
                    return location, None
                return None, "Location header not found in response"
            else:
                error_msg = f"Request failed with status code: {response.status_code}"
                try:
                    error_details = response.json()
                    error_msg += f", details: {error_details}"
                except json.JSONDecodeError:
                    pass
                return None, error_msg

        except RetryExhaustedError as e:
            logger.error("Request failed: %s", e.last_error)
            return None, f"Request exception: {e.last_error}"
        except requests.exceptions.RequestException as e:
            logger.error("Request failed: %s", e)
            return None, f"Request exception: {str(e)}"
        except Exception as e:
            return None, f"Error processing request: {str(e)}"

    def get_ri_report(self, location_url: str, token: Optional[str] = None) -> Tuple[Optional[Dict], Optional[str]]:
        """
        Fetch the RI billing report data.

        :param location_url: Polling location URL obtained from get_ri_location.
        :param token: Access token (optional).
        :return: Tuple (report_data, error).
        """
        use_token = token if token else self._current_token
        if not use_token:
            return None, "No valid access token provided"

        try:
            headers = {"Authorization": f"Bearer {use_token}"}
            response = retry_call(
                lambda: self.session.get(location_url, headers=headers, timeout=20),
                self._retry_config,
                is_retryable=_is_retryable,
                on_retry=self._on_retry,
            )

            if response.status_code == 200:
                try:
                    return response.json(), None
                except json.JSONDecodeError:
                    return None, "Failed to parse response JSON"
            elif response.status_code == 202:
                return None, "Report is still being generated, please retry later"
            else:
                error_msg = f"Failed to fetch report, status code: {response.status_code}"
                try:
                    error_details = response.json()
                    error_msg += f", details: {error_details}"
                except json.JSONDecodeError:
                    pass
                return None, error_msg

        except RetryExhaustedError as e:
            return None, f"Request exception: {e.last_error}"
        except requests.exceptions.RequestException as e:
            return None, f"Request exception: {str(e)}"
        except Exception as e:
            return None, f"Error processing request: {str(e)}"

    def check_ri_report_once(
        self, location_url: str, token: Optional[str] = None
    ) -> Tuple[str, Optional[str], Optional[str]]:
        """
        Single non-blocking poll of the RI billing report status.

        Unlike get_ri_csv_url which blocks for up to 300 seconds internally,
        this method makes exactly one HTTP request and returns immediately.
        Intended to be called repeatedly by the client (e.g., a browser polling
        every 10 seconds) rather than looping server-side.

        :param location_url: Polling location URL obtained from get_ri_location.
        :param token: Access token (optional; cached token is used if not provided).
        :return: Tuple (status, csv_url_or_None, error_or_None).
                 status is one of: "pending", "completed", "error".
                 csv_url is set only when status == "completed".
        """
        use_token = token if token else self._current_token
        if not use_token:
            return "error", None, "No valid access token provided"

        try:
            headers = {"Authorization": f"Bearer {use_token}"}
            response = retry_call(
                lambda: self.session.get(location_url, headers=headers, timeout=20),
                self._retry_config,
                is_retryable=_is_retryable,
                on_retry=self._on_retry,
            )

            if response.status_code == 202:
                return "pending", None, None

            if response.status_code == 200:
                if not response.text.strip():
                    # Azure occasionally returns 200 with empty body during interim states;
                    # treat as still-pending rather than a fatal error.
                    return "pending", None, None
                try:
                    blob_info = self._parse_blob_response(response.text)
                    if blob_info.status == "Completed" and blob_info.manifest.get("blobs"):
                        csv_url = blob_info.manifest["blobs"][0].get("blobLink")
                        return "completed", csv_url, None
                    elif blob_info.status == "Completed":
                        return "error", None, "Report completed but no CSV link found"
                    else:
                        return "pending", None, None
                except Exception as e:
                    return "error", None, f"Error parsing response: {str(e)}"

            return "error", None, f"Unexpected status code: {response.status_code}"

        except RetryExhaustedError as e:
            return "error", None, f"Request exception: {e.last_error}"
        except requests.exceptions.RequestException as e:
            return "error", None, f"Request exception: {str(e)}"
        except Exception as e:
            return "error", None, f"Unknown error: {str(e)}"

    def get_ri_csv_url(
        self, location_url: str, token: Optional[str] = None, max_retries: int = 10
    ) -> Tuple[Optional[str], Optional[str]]:
        """
        Retrieve the CSV download URL for the RI billing report.

        :param location_url: Polling location URL obtained from get_ri_location.
        :param token: Access token (optional).
        :param max_retries: Maximum number of polling retries (default 10).
        :return: Tuple (csv_url, error).
        """
        use_token = token if token else self._current_token
        if not use_token:
            return None, "No valid access token provided"
        try:
            headers = {"Authorization": f"Bearer {use_token}"}
            retry_count = 0

            while retry_count < max_retries:
                response = retry_call(
                    lambda: self.session.get(location_url, headers=headers, timeout=20),
                    self._retry_config,
                    is_retryable=_is_retryable,
                    on_retry=self._on_retry,
                )
                if response.status_code == 200:
                    try:
                        blob_info = self._parse_blob_response(response.text)

                        if blob_info.status == "Completed" and blob_info.manifest.get("blobs"):
                            return blob_info.manifest["blobs"][0].get("blobLink"), None
                        elif blob_info.status != "Completed":
                            return None, f"Report generation not finished, current status: {blob_info.status}"
                        else:
                            return None, "No valid CSV download link found in response"
                    except Exception as e:
                        return None, f"Error parsing response: {str(e)}"

                time.sleep(self.POLLING_INTERVAL)
                retry_count += 1

            return None, f"Exceeded maximum retries ({max_retries}), CSV download link not yet available"
        except RetryExhaustedError as e:
            return None, f"Request exception: {e.last_error}"
        except requests.exceptions.RequestException as e:
            return None, f"Request exception: {str(e)}"
        except Exception as e:
            return None, f"Error processing request: {str(e)}"

    def _parse_blob_response(self, response_text: str) -> BlobInfo:
        """Parse the blob status response."""
        try:
            data = json.loads(response_text)
            return BlobInfo(status=data.get("status", ""), manifest=data.get("manifest", {}))
        except json.JSONDecodeError:
            raise ValueError("Failed to parse JSON response")
        except Exception as e:
            raise ValueError(f"Error parsing blob info: {str(e)}")

    def download_ri_csv_stream(
        self, csv_url: str, token: Optional[str] = None
    ) -> Tuple[Optional[requests.Response], Optional[str]]:
        """
        Stream-download the RI billing CSV file, returning a Response object for line-by-line reading.
        This avoids loading the entire CSV into memory.
        :param csv_url: CSV download URL obtained from get_ri_csv_url.
        :param token: Access token (optional).
        :return: Tuple (response, error).
        """
        use_token = token if token else self._current_token
        if not use_token:
            return None, "No valid access token provided"
        try:
            response = retry_call(
                lambda: self.session.get(csv_url, stream=True, timeout=60),
                self._retry_config,
                is_retryable=_is_retryable,
                on_retry=self._on_retry,
            )
            if response.status_code == 200:
                return response, None
            else:
                error_msg = f"Failed to download CSV, status code: {response.status_code}"
                try:
                    error_details = response.json()
                    error_msg += f", details: {error_details}"
                except json.JSONDecodeError:
                    pass
                response.close()
                return None, error_msg
        except RetryExhaustedError as e:
            return None, f"Request exception: {e.last_error}"
        except requests.exceptions.RequestException as e:
            return None, f"Request exception: {str(e)}"
        except Exception as e:
            return None, f"Error processing request: {str(e)}"

    def download_ri_csv(self, csv_url: str, token: Optional[str] = None) -> Tuple[Optional[bytes], Optional[str]]:
        """Download the RI billing CSV file. Prefer ``download_ri_csv_stream`` to avoid memory issues with large files."""
        response, error = self.download_ri_csv_stream(csv_url, token)
        if error:
            return None, error
        if not response:
            return None, "Downloaded CSV content is empty"
        try:
            return response.content, None
        finally:
            response.close()

    # Async API: each twin runs its sync method in a worker thread.
    get_access_token_async = async_call(get_access_token)
    refresh_token_async = async_call(refresh_token)
    get_ri_location_async = async_call(get_ri_location)
    get_ri_report_async = async_call(get_ri_report)
    check_ri_report_once_async = async_call(check_ri_report_once)
    get_ri_csv_url_async = async_call(get_ri_csv_url)

    def get_ri_csv_as_json(
        self, location_url: str, token: Optional[str] = None, max_retries: int = 10
    ) -> Generator[Tuple[Optional[BillingRecord], Optional[str]], None, None]:
        """
        Fetch the RI billing CSV content and yield rows as parsed BillingRecord objects.
        Uses streaming to avoid loading the entire CSV into memory.
        :param location_url: Polling location URL obtained from get_ri_location.
        :param token: Access token (optional).
        :param max_retries: Maximum number of polling retries (default 10).
        :yield: Tuple (row_data, error); (BillingRecord, None) on success, (None, error_message) on failure.
        """
        csv_url, error = self.get_ri_csv_url(location_url, token, max_retries)
        if error:
            yield None, f"Failed to get CSV download URL: {error}"
            return
        if not csv_url:
            yield None, "Unable to obtain a valid CSV download URL"
            return

        response, error = self.download_ri_csv_stream(csv_url, token)
        if error:
            yield None, f"Failed to download CSV content: {error}"
            return
        if not response:
            yield None, "Downloaded CSV content is empty"
            return

        try:
            lines = response.iter_lines()

            first_line = next(lines, None)
            if first_line is not None:
                first_line = first_line.decode("utf-8-sig")

            if not first_line:
                yield None, "CSV content is empty"
                return

            def _line_gen():
                yield first_line
                for line in lines:
                    yield line.decode("utf-8-sig")

            reader = csv.DictReader(_line_gen())
            for row in reader:
                yield BillingRecord.model_validate(row), None
        except UnicodeDecodeError as e:
            yield None, f"CSV decoding failed: {str(e)}"
        except Exception as e:
            yield None, f"Error converting CSV to records: {str(e)}"
        finally:
            response.close()
