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

"""Credential and permission diagnostics for the ``cloud-billing doctor`` command.

Each provider gets one lightweight, read-only probe. The goal is not to fetch
data but to answer two questions: are the credentials present and accepted,
and does the identity have billing read permission?

Permission failures (AccessDenied / 403) are translated into a concrete
provider policy hint so the user knows what to attach in IAM/RAM/CAM.
"""

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Any, Optional

DOCTOR_PROVIDERS: tuple[str, ...] = ("alibaba", "aws", "azure", "huawei", "tencent")

DEFAULT_REGIONS: dict[str, str] = {
    "alibaba": "cn-hangzhou",
    "aws": "us-east-1",
    "huawei": "cn-east-3",
    "tencent": "ap-guangzhou",
}

PROVIDER_EXTRAS: dict[str, str] = {
    "alibaba": "alibaba",
    "aws": "aws",
    "huawei": "huawei",
    "tencent": "tencent",
}

PERMISSION_HINTS: dict[str, str] = {
    "alibaba": "missing permission: attach AliyunBSSReadOnlyAccess to the RAM user",
    "aws": "missing permission: attach ce:GetCostAndUsage (plus budget/tag read permissions) to the IAM user",
    "azure": "missing permission: grant Cost Management Reader to the service principal",
    "huawei": "missing permission: grant BSS ReadOnlyAccess to the IAM user",
    "tencent": "missing permission: grant QcloudBillingReadOnlyAccess to the CAM user",
}

CREDENTIAL_HINTS: dict[str, str] = {
    "alibaba": "credentials rejected: check ALIBABA_CLOUD_ACCESS_KEY_ID / ALIBABA_CLOUD_ACCESS_KEY_SECRET",
    "aws": "credentials rejected: check AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY",
    "azure": "credentials rejected: check AZURE_TENANT_ID / AZURE_CLIENT_ID / AZURE_CLIENT_SECRET",
    "huawei": "credentials rejected: check HUAWEI_ACCESS_KEY / HUAWEI_SECRET_KEY / HUAWEI_DOMAIN_ID",
    "tencent": "credentials rejected: check TENCENT_SECRET_ID / TENCENT_SECRET_KEY",
}

SUCCESS_MESSAGES: dict[str, str] = {
    "alibaba": "credentials accepted and BSS billing read access confirmed",
    "aws": "credentials accepted and Cost Explorer read access confirmed",
    "azure": "credentials accepted and access token acquired (Cost Management role is not probed)",
    "huawei": "credentials accepted and BSS billing read access confirmed",
    "tencent": "credentials accepted and billing read access confirmed",
}

_PERMISSION_MARKERS = (
    "accessdenied",
    "access denied",
    "forbidden",
    "no permission",
    "not authorized",
    "permission denied",
    "unauthorizedoperation",
    "authfailure",
    "403",
)

_AUTH_MARKERS = (
    "invalidaccesskeyid",
    "invalidclienttokenid",
    "signaturedoesnotmatch",
    "invalid_client",
    "invalid client",
    "401",
    "unauthorized",
)


class ProbeError(RuntimeError):
    """Raised when a probe method reports failure via a return tuple."""


@dataclass(frozen=True)
class DoctorResult:
    """Outcome of one doctor check."""

    provider: str
    ok: bool
    stage: str
    message: str
    hint: Optional[str] = None


def run_doctor(provider: str, region: Optional[str] = None) -> DoctorResult:
    """Check credentials and read permission for one provider.

    Args:
        provider: One of ``DOCTOR_PROVIDERS``.
        region: Optional region override; provider default is used otherwise.

    Returns:
        A ``DoctorResult``; never raises for credential or API failures.
    """
    provider = provider.lower()
    if provider not in DOCTOR_PROVIDERS:
        raise ValueError(f"unsupported provider: {provider}")

    selected_region = region or DEFAULT_REGIONS.get(provider)
    try:
        client = _create_client(provider, selected_region)
    except KeyError as exc:
        message = _key_error_message(exc)
        return DoctorResult(
            provider=provider,
            ok=False,
            stage="credentials",
            message=message,
            hint="set the missing environment variables; see docs/authentication.md",
        )
    except ImportError as exc:
        return DoctorResult(
            provider=provider,
            ok=False,
            stage="dependency",
            message=str(exc),
            hint=_install_hint(provider),
        )
    except Exception as exc:
        return DoctorResult(
            provider=provider,
            ok=False,
            stage="credentials",
            message=f"client setup failed: {_format_error(exc)}",
        )

    try:
        _probe(provider, client)
    except Exception as exc:
        message = _format_error(exc)
        return DoctorResult(
            provider=provider,
            ok=False,
            stage="api",
            message=message,
            hint=_hint_for_error(provider, message),
        )

    return DoctorResult(
        provider=provider,
        ok=True,
        stage="api",
        message=SUCCESS_MESSAGES[provider],
    )


def _create_client(provider: str, region: Optional[str]) -> Any:
    import cloud_billing

    if provider == "alibaba":
        return cloud_billing.AlibabaCloudClient.from_env(region_id=region or DEFAULT_REGIONS["alibaba"])
    if provider == "aws":
        return cloud_billing.AWSCloudClient.from_env(region_name=region or DEFAULT_REGIONS["aws"])
    if provider == "azure":
        return cloud_billing.AzureCloudClient.from_env()
    if provider == "huawei":
        return cloud_billing.HuaweiCloudClient.from_env(region_id=region or DEFAULT_REGIONS["huawei"])
    if provider == "tencent":
        return cloud_billing.TencentCloudClient.from_env(region=region or DEFAULT_REGIONS["tencent"])
    raise ValueError(f"unsupported provider: {provider}")


def _probe(provider: str, client: Any) -> None:
    month = _previous_month()
    if provider == "alibaba":
        _probe_alibaba(client, month)
    elif provider == "aws":
        _probe_aws(client)
    elif provider == "azure":
        token, error = client.get_access_token()
        if error or not token:
            raise ProbeError(error or "access token was not returned")
    elif provider == "huawei":
        _probe_huawei(client, month)
    elif provider == "tencent":
        client.describe_account_balance()


def _probe_alibaba(client: Any, month: str) -> None:
    from aliyunsdkcore.client import CommonRequest  # type: ignore[import-untyped]

    request = CommonRequest()
    request.set_accept_format("json")
    request.set_domain("business.aliyuncs.com")
    request.set_method("POST")
    request.set_protocol_type("https")
    request.set_version("2017-12-14")
    request.set_action_name("DescribeInstanceBill")
    request.add_query_param("BillingCycle", month)
    request.add_query_param("MaxResults", "1")
    client.make_request(request)


def _probe_aws(client: Any, today: Optional[date] = None) -> None:
    end = today or datetime.now(timezone.utc).date()
    start = end - timedelta(days=1)
    client.get_cost_and_usage(
        time_period={"Start": start.isoformat(), "End": end.isoformat()},
        granularity="DAILY",
    )


def _probe_huawei(client: Any, month: str) -> None:
    from huaweicloudsdkbss.v2 import ShowCustomerMonthlySumRequest  # type: ignore[import-untyped]

    request = ShowCustomerMonthlySumRequest()
    request.bill_cycle = month
    request.offset = 0
    request.limit = 1
    client._bss_client.show_customer_monthly_sum(request)


def _previous_month(today: Optional[date] = None) -> str:
    current = today or date.today()
    year = current.year
    month = current.month - 1
    if month == 0:
        year -= 1
        month = 12
    return f"{year:04d}-{month:02d}"


def _key_error_message(exc: KeyError) -> str:
    if exc.args:
        return str(exc.args[0])
    return str(exc)


def _install_hint(provider: str) -> Optional[str]:
    extra = PROVIDER_EXTRAS.get(provider)
    if not extra:
        return None
    return f'pip install "cloud-billing[{extra}]" (or run with uvx --from "cloud-billing[{extra}]")'


def _format_error(exc: BaseException) -> str:
    code = _error_code(exc)
    message = _error_message(exc)
    if code and message and code not in message:
        return f"{code}: {message}"
    return message or exc.__class__.__name__


def _error_code(exc: BaseException) -> str:
    response = getattr(exc, "response", None)
    if isinstance(response, dict):
        error = response.get("Error")
        if isinstance(error, dict) and error.get("Code"):
            return str(error["Code"])
    for attr in ("code", "error_code"):
        value = getattr(exc, attr, None)
        if value:
            return str(value)
    for method_name in ("get_error_code", "get_code"):
        method = getattr(exc, method_name, None)
        if callable(method):
            value = method()
            if value:
                return str(value)
    return ""


def _error_message(exc: BaseException) -> str:
    response = getattr(exc, "response", None)
    if isinstance(response, dict):
        error = response.get("Error")
        if isinstance(error, dict) and error.get("Message"):
            return str(error["Message"])
    for attr in ("message", "error_msg"):
        value = getattr(exc, attr, None)
        if value:
            return str(value)
    for method_name in ("get_error_msg", "get_message"):
        method = getattr(exc, method_name, None)
        if callable(method):
            value = method()
            if value:
                return str(value)
    return str(exc)


def _hint_for_error(provider: str, message: str) -> Optional[str]:
    lowered = message.lower()
    if any(marker in lowered for marker in _PERMISSION_MARKERS):
        return PERMISSION_HINTS[provider]
    if any(marker in lowered for marker in _AUTH_MARKERS):
        return CREDENTIAL_HINTS[provider]
    if provider == "azure" and "status code: 400" in lowered:
        return CREDENTIAL_HINTS[provider]
    return None
