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

"""cloud-billing: multi-cloud billing data retrieval SDK."""

import importlib
from typing import Any

__version__ = "1.0.0"

# Core modules import eagerly (they only need base dependencies).
from .azure_cloud import AzureCloudClient
from .common.models import BillingItem, BudgetItem, ResourceTagItem, UsageItem
from .common.utils import get_billing_cycle

# Vendor SDK-backed clients load lazily: importing the package must work on a
# bare `pip install cloud-billing`. The vendor module is imported on first
# attribute access and a missing cloud SDK raises a helpful ImportError.
_LAZY_EXPORTS: dict[str, tuple[str, str, str]] = {
    # name -> (module, attribute, extra)
    "alibaba_cloud": ("alibaba_cloud", "", "alibaba"),
    "AlibabaCloudClient": ("alibaba_cloud", "AlibabaCloudClient", "alibaba"),
    "aws_cloud": ("aws_cloud", "", "aws"),
    "AWSCloudClient": ("aws_cloud", "AWSCloudClient", "aws"),
    "huawei_cloud": ("huawei_cloud", "", "huawei"),
    "HuaweiCloudClient": ("huawei_cloud", "HuaweiCloudClient", "huawei"),
    "tencent_cloud": ("tencent_cloud", "", "tencent"),
    "TencentCloudClient": ("tencent_cloud", "TencentCloudClient", "tencent"),
}


def __getattr__(name: str) -> Any:
    try:
        module_name, attribute, extra = _LAZY_EXPORTS[name]
    except KeyError:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}") from None
    try:
        module = importlib.import_module(f".{module_name}", __name__)
    except ImportError as e:
        raise ImportError(
            f"`cloud_billing.{name}` requires cloud SDK dependencies: " f"pip install 'cloud-billing[{extra}]'"
        ) from e
    value = module if not attribute else getattr(module, attribute)
    globals()[name] = value
    return value


__all__ = [
    "AlibabaCloudClient",
    "AWSCloudClient",
    "AzureCloudClient",
    "BillingItem",
    "BudgetItem",
    "HuaweiCloudClient",
    "ResourceTagItem",
    "TencentCloudClient",
    "UsageItem",
    "__version__",
    "get_billing_cycle",
]
