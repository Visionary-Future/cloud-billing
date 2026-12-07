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

"""Tests for lazy vendor loading in cloud_billing/__init__.py."""

import sys

import pytest


def test_bare_import_does_not_require_vendor_sdks():
    """Importing the package itself must not pull in any vendor SDK."""
    import cloud_billing

    assert cloud_billing.__version__
    # Core (no vendor SDK) names resolve eagerly.
    assert cloud_billing.get_billing_cycle is not None
    assert cloud_billing.AzureCloudClient is not None


def _simulate_bare_install(monkeypatch):
    """Unload vendor modules and block SDK imports, like a bare install."""
    import cloud_billing

    for key in list(sys.modules):
        if key == "cloud_billing.alibaba_cloud" or key.startswith(
            "cloud_billing.alibaba_cloud."
        ):
            monkeypatch.delitem(sys.modules, key, raising=False)
        if key == "aliyunsdkcore" or key.startswith("aliyunsdkcore."):
            monkeypatch.delitem(sys.modules, key, raising=False)
    monkeypatch.delattr(cloud_billing, "alibaba_cloud", raising=False)
    cloud_billing.__dict__.pop("AlibabaCloudClient", None)
    # None in sys.modules halts imports of that module.
    monkeypatch.setitem(sys.modules, "aliyunsdkcore", None)
    return cloud_billing


def test_vendor_attr_raises_helpful_import_error(monkeypatch):
    """Missing vendor SDK raises ImportError with the extra to install."""
    cloud_billing = _simulate_bare_install(monkeypatch)

    with pytest.raises(ImportError, match=r"cloud-billing\[alibaba\]"):
        cloud_billing.AlibabaCloudClient


def test_vendor_submodule_raises_helpful_import_error(monkeypatch):
    """Accessing the submodule attribute gives the same helpful error."""
    cloud_billing = _simulate_bare_install(monkeypatch)

    with pytest.raises(ImportError, match=r"cloud-billing\[alibaba\]"):
        cloud_billing.alibaba_cloud


def test_vendor_attr_resolves_when_sdk_available(monkeypatch):
    """With the SDK importable, lazy access resolves the client."""
    import cloud_billing

    monkeypatch.delattr(cloud_billing, "AlibabaCloudClient", raising=False)

    from cloud_billing.alibaba_cloud import AlibabaCloudClient as Direct

    # conftest stubs make the aliyun SDK importable in this environment.
    assert cloud_billing.AlibabaCloudClient is Direct


def test_unknown_attr_raises_attribute_error():
    import cloud_billing

    with pytest.raises(AttributeError):
        cloud_billing.NoSuchThing
