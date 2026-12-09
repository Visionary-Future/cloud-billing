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

"""Unified provider credential handling.

Every cloud provider client accepts a provider-specific credential object in
addition to its positional constructor arguments. The objects share one
behaviour:

- immutable (frozen dataclasses), so credentials cannot be mutated in place
- construction validates that every field is set (no half-built credentials)
- ``from_env()`` loads the fields from the provider's standard environment
  variables and names any variable that is missing
- ``redacted()`` returns a dict safe for logs: secret fields are masked

See docs/authentication.md for the full per-provider reference.
"""

import os
from dataclasses import dataclass, fields
from typing import ClassVar, Mapping, Optional, Type

ProviderEnviron = Optional[Mapping[str, str]]


@dataclass(frozen=True)
class ProviderCredentials:
    """Base class for provider-specific credentials.

    Subclasses declare their fields as dataclass fields and map each field to
    an environment variable in ``ENV_VARS``.
    """

    ENV_VARS: ClassVar[Mapping[str, str]] = {}

    def __post_init__(self) -> None:
        missing = [f.name for f in fields(self) if getattr(self, f.name) is None]
        if missing:
            raise TypeError(f"{type(self).__name__} requires: {', '.join(missing)}")

    @classmethod
    def from_env(cls, environ: ProviderEnviron = None) -> "ProviderCredentials":
        """Build credentials from environment variables.

        Args:
            environ: Optional environment mapping (defaults to ``os.environ``).

        Returns:
            A new instance of the concrete credentials class.

        Raises:
            KeyError: Listing every environment variable that is unset or empty.
        """
        env = os.environ if environ is None else environ
        missing = [name for name in cls.ENV_VARS.values() if not env.get(name)]
        if missing:
            raise KeyError(f"missing environment variable(s): {', '.join(missing)}")
        return cls(
            **{
                field_name: env[var_name]
                for field_name, var_name in cls.ENV_VARS.items()
            }
        )

    def to_dict(self) -> dict[str, str]:
        """Return all fields as a plain dict."""
        return {f.name: getattr(self, f.name) for f in fields(self)}

    def redacted(self) -> dict[str, str]:
        """Return a dict safe for logs: fields with "secret" in the name are masked."""
        return {
            f.name: ("***" if "secret" in f.name else getattr(self, f.name))
            for f in fields(self)
        }


@dataclass(frozen=True)
class AlibabaCredentials(ProviderCredentials):
    """Alibaba Cloud access key credentials."""

    access_key_id: str
    access_key_secret: str

    ENV_VARS: ClassVar[Mapping[str, str]] = {
        "access_key_id": "ALIBABA_CLOUD_ACCESS_KEY_ID",
        "access_key_secret": "ALIBABA_CLOUD_ACCESS_KEY_SECRET",
    }


@dataclass(frozen=True)
class AWSCredentials(ProviderCredentials):
    """AWS IAM user access key credentials."""

    access_key_id: str
    secret_access_key: str

    ENV_VARS: ClassVar[Mapping[str, str]] = {
        "access_key_id": "AWS_ACCESS_KEY_ID",
        "secret_access_key": "AWS_SECRET_ACCESS_KEY",
    }


@dataclass(frozen=True)
class AzureCredentials(ProviderCredentials):
    """Azure service principal (application) credentials."""

    tenant_id: str
    client_id: str
    client_secret: str

    ENV_VARS: ClassVar[Mapping[str, str]] = {
        "tenant_id": "AZURE_TENANT_ID",
        "client_id": "AZURE_CLIENT_ID",
        "client_secret": "AZURE_CLIENT_SECRET",
    }


@dataclass(frozen=True)
class HuaweiCredentials(ProviderCredentials):
    """Huawei Cloud IAM user credentials."""

    access_key: str
    secret_key: str
    domain_id: str

    ENV_VARS: ClassVar[Mapping[str, str]] = {
        "access_key": "HUAWEI_ACCESS_KEY",
        "secret_key": "HUAWEI_SECRET_KEY",
        "domain_id": "HUAWEI_DOMAIN_ID",
    }


@dataclass(frozen=True)
class TencentCredentials(ProviderCredentials):
    """Tencent Cloud API key credentials."""

    secret_id: str
    secret_key: str

    ENV_VARS: ClassVar[Mapping[str, str]] = {
        "secret_id": "TENCENT_SECRET_ID",
        "secret_key": "TENCENT_SECRET_KEY",
    }


_CREDENTIALS_BY_PROVIDER: dict[str, Type[ProviderCredentials]] = {
    "alibaba": AlibabaCredentials,
    "alibabacloud": AlibabaCredentials,
    "aws": AWSCredentials,
    "azure": AzureCredentials,
    "huawei": HuaweiCredentials,
    "huaweicloud": HuaweiCredentials,
    "tencent": TencentCredentials,
    "tencentcloud": TencentCredentials,
}


def load_credentials(
    provider: str, environ: ProviderEnviron = None
) -> ProviderCredentials:
    """Load credentials for a provider from its standard environment variables.

    Args:
        provider: Provider name, case-insensitive and tolerant of "-", "_"
            and spaces ("alibaba", "Alibaba Cloud", "AWS" all work).
        environ: Optional environment mapping (defaults to ``os.environ``).

    Returns:
        The provider's concrete credentials instance.

    Raises:
        ValueError: Unknown provider name.
        KeyError: Missing environment variable(s), all named in the message.
    """
    key = "".join(ch for ch in provider.lower() if ch.isalnum())
    try:
        credentials_class = _CREDENTIALS_BY_PROVIDER[key]
    except KeyError:
        known = ", ".join(sorted(_CREDENTIALS_BY_PROVIDER))
        raise ValueError(
            f"unknown provider {provider!r}; expected one of: {known}"
        ) from None
    return credentials_class.from_env(environ=environ)
