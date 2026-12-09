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

"""Tests for unified provider credentials."""

import dataclasses

import pytest

from cloud_billing.alibaba_cloud import AlibabaCloudClient, AlibabaCredentials
from cloud_billing.aws_cloud import AWSCloudClient, AWSCredentials
from cloud_billing.azure_cloud import AzureCloudClient, AzureCredentials
from cloud_billing.common import ProviderCredentials, load_credentials
from cloud_billing.common.credentials import HuaweiCredentials, TencentCredentials
from cloud_billing.huawei_cloud import HuaweiCloudClient
from cloud_billing.tencent_cloud import TencentCloudClient


class TestProviderCredentials:
    def test_construction_requires_all_fields(self):
        with pytest.raises(TypeError, match="access_key_secret"):
            AlibabaCredentials(access_key_id="id", access_key_secret=None)

    def test_credentials_are_immutable(self):
        creds = AlibabaCredentials(access_key_id="id", access_key_secret="secret")
        with pytest.raises(dataclasses.FrozenInstanceError):
            creds.access_key_secret = "other"

    def test_to_dict(self):
        creds = AWSCredentials(access_key_id="id", secret_access_key="secret")
        assert creds.to_dict() == {"access_key_id": "id", "secret_access_key": "secret"}

    def test_redacted_masks_secret_fields_only(self):
        creds = AzureCredentials(
            tenant_id="tenant", client_id="client", client_secret="secret"
        )
        assert creds.redacted() == {
            "tenant_id": "tenant",
            "client_id": "client",
            "client_secret": "***",
        }

    def test_from_env_reads_mapped_variables(self):
        creds = HuaweiCredentials.from_env(
            {
                "HUAWEI_ACCESS_KEY": "ak",
                "HUAWEI_SECRET_KEY": "sk",
                "HUAWEI_DOMAIN_ID": "domain",
            }
        )
        assert creds.access_key == "ak"
        assert creds.secret_key == "sk"
        assert creds.domain_id == "domain"

    def test_from_env_names_all_missing_variables(self):
        with pytest.raises(KeyError) as excinfo:
            HuaweiCredentials.from_env({"HUAWEI_SECRET_KEY": "sk"})
        message = str(excinfo.value)
        assert "HUAWEI_ACCESS_KEY" in message
        assert "HUAWEI_DOMAIN_ID" in message

    def test_from_env_rejects_empty_values(self):
        with pytest.raises(KeyError, match="TENCENT_SECRET_ID"):
            TencentCredentials.from_env(
                {"TENCENT_SECRET_ID": "", "TENCENT_SECRET_KEY": "sk"}
            )


class TestLoadCredentials:
    def test_dispatches_by_provider_name(self):
        creds = load_credentials(
            "alibaba",
            {
                "ALIBABA_CLOUD_ACCESS_KEY_ID": "id",
                "ALIBABA_CLOUD_ACCESS_KEY_SECRET": "secret",
            },
        )
        assert isinstance(creds, AlibabaCredentials)

    def test_normalizes_case_and_separators(self):
        creds = load_credentials(
            "Alibaba Cloud",
            {
                "ALIBABA_CLOUD_ACCESS_KEY_ID": "id",
                "ALIBABA_CLOUD_ACCESS_KEY_SECRET": "secret",
            },
        )
        assert isinstance(creds, AlibabaCredentials)

    def test_unknown_provider_raises(self):
        with pytest.raises(ValueError, match="unknown provider"):
            load_credentials("gcp")


class TestClientCredentialsParameter:
    def test_alibaba_client_accepts_credentials_object(self):
        creds = AlibabaCredentials(access_key_id="id", access_key_secret="secret")
        client = AlibabaCloudClient(credentials=creds, region_id="cn-hangzhou")
        assert client.credentials is creds
        assert client.access_key_id == "id"
        assert client.access_key_secret == "secret"
        assert client.get_credentials()["AccessKeyId"] == "id"
        assert client.get_credentials()["AccessKeySecret"] == "secret"

    def test_alibaba_client_missing_credentials_raises_clearly(self):
        with pytest.raises(TypeError, match="AlibabaCredentials requires"):
            AlibabaCloudClient(region_id="cn-hangzhou")

    def test_aws_client_accepts_credentials_object(self):
        creds = AWSCredentials(access_key_id="id", secret_access_key="secret")
        client = AWSCloudClient(credentials=creds)
        assert client.credentials is creds
        assert client.secret_access_key == "secret"

    def test_azure_client_accepts_credentials_object(self):
        creds = AzureCredentials(
            tenant_id="tenant", client_id="client", client_secret="secret"
        )
        client = AzureCloudClient(credentials=creds)
        assert client.credentials is creds
        assert client.tenant_id == "tenant"

    def test_huawei_client_accepts_credentials_object(self):
        creds = HuaweiCredentials(access_key="ak", secret_key="sk", domain_id="domain")
        client = HuaweiCloudClient(credentials=creds)
        assert client.credentials is creds
        assert client.domain_id == "domain"

    def test_tencent_client_accepts_credentials_object(self):
        creds = TencentCredentials(secret_id="sid", secret_key="skey")
        client = TencentCloudClient(credentials=creds)
        assert client.credentials is creds
        assert client.secret_id == "sid"


class TestClientFromEnv:
    def test_alibaba_from_env(self, monkeypatch):
        monkeypatch.setenv("ALIBABA_CLOUD_ACCESS_KEY_ID", "id")
        monkeypatch.setenv("ALIBABA_CLOUD_ACCESS_KEY_SECRET", "secret")
        client = AlibabaCloudClient.from_env(region_id="cn-hangzhou")
        assert isinstance(client.credentials, AlibabaCredentials)
        assert client.access_key_id == "id"

    def test_alibaba_from_env_requires_env_vars(self):
        with pytest.raises(KeyError, match="ALIBABA_CLOUD_ACCESS_KEY_ID"):
            AlibabaCloudClient.from_env(region_id="cn-hangzhou")

    def test_aws_from_env(self, monkeypatch):
        monkeypatch.setenv("AWS_ACCESS_KEY_ID", "id")
        monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "secret")
        client = AWSCloudClient.from_env()
        assert client.access_key_id == "id"

    def test_azure_from_env(self, monkeypatch):
        monkeypatch.setenv("AZURE_TENANT_ID", "tenant")
        monkeypatch.setenv("AZURE_CLIENT_ID", "client")
        monkeypatch.setenv("AZURE_CLIENT_SECRET", "secret")
        client = AzureCloudClient.from_env()
        assert client.client_id == "client"

    def test_huawei_from_env(self, monkeypatch):
        monkeypatch.setenv("HUAWEI_ACCESS_KEY", "ak")
        monkeypatch.setenv("HUAWEI_SECRET_KEY", "sk")
        monkeypatch.setenv("HUAWEI_DOMAIN_ID", "domain")
        client = HuaweiCloudClient.from_env()
        assert client.access_key == "ak"

    def test_tencent_from_env(self, monkeypatch):
        monkeypatch.setenv("TENCENT_SECRET_ID", "sid")
        monkeypatch.setenv("TENCENT_SECRET_KEY", "skey")
        client = TencentCloudClient.from_env()
        assert client.secret_id == "sid"
