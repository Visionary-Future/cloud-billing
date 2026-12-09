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

"""Public API freeze tests.

cloud-billing 1.0 promises semantic versioning: the public surface below is
frozen. Renaming or removing any of these names is a breaking change and must
fail CI until the pin is updated deliberately, with a changelog entry (see
docs/api-stability.md).

Adding new names is a minor change and requires extending these lists in the
same PR.
"""

import inspect

import cloud_billing
import cloud_billing.alibaba_cloud as alibaba_cloud
import cloud_billing.aws_cloud as aws_cloud
import cloud_billing.azure_cloud as azure_cloud
import cloud_billing.common as common
import cloud_billing.huawei_cloud as huawei_cloud
import cloud_billing.tencent_cloud as tencent_cloud

PUBLIC_EXPORTS = {
    "cloud_billing": [
        "AWSCloudClient",
        "AlibabaCloudClient",
        "AzureCloudClient",
        "BillingItem",
        "BudgetItem",
        "HuaweiCloudClient",
        "ResourceTagItem",
        "TencentCloudClient",
        "UsageItem",
        "__version__",
        "get_billing_cycle",
    ],
    "cloud_billing.common": [
        "AWSCredentials",
        "AlibabaCredentials",
        "AzureCredentials",
        "BillingItem",
        "BudgetItem",
        "DEFAULT_BACKOFF_SECONDS",
        "DEFAULT_MAX_RETRIES",
        "DEFAULT_RETRYABLE_HTTP_STATUSES",
        "HuaweiCredentials",
        "ProviderCredentials",
        "ResourceTagItem",
        "RetryConfig",
        "RetryExhaustedError",
        "TencentCredentials",
        "UsageItem",
        "async_call",
        "load_credentials",
        "retry_call",
    ],
    "cloud_billing.alibaba_cloud": [
        "AlibabaCloudClient",
        "AlibabaCredentials",
        "parse_aliyun_tag",
    ],
    "cloud_billing.aws_cloud": ["AWSCloudClient", "AWSCredentials", "to_billing_items"],
    "cloud_billing.azure_cloud": ["AzureCloudClient", "AzureCredentials"],
    "cloud_billing.huawei_cloud": ["HuaweiCloudClient", "HuaweiCredentials"],
    "cloud_billing.tencent_cloud": ["TencentCloudClient", "TencentCredentials"],
}

PUBLIC_CLIENT_METHODS = {
    "AlibabaCloudClient": [
        "fetch_amortized_billing_items",
        "fetch_amortized_billing_items_async",
        "fetch_billing_items_by_billing_cycle",
        "fetch_billing_items_by_billing_cycle_async",
        "fetch_budgets",
        "fetch_budgets_async",
        "fetch_instance_amortized_cost_by_amortization_period",
        "fetch_instance_amortized_cost_by_amortization_period_async",
        "fetch_instance_bill_by_billing_cycle",
        "fetch_instance_bill_by_billing_cycle_async",
        "fetch_resource_tags",
        "fetch_resource_tags_async",
        "fetch_usage_metrics",
        "fetch_usage_metrics_async",
        "from_env",
        "get_credentials",
        "make_request",
    ],
    "AWSCloudClient": [
        "fetch_budgets",
        "fetch_budgets_async",
        "fetch_resource_tags",
        "fetch_resource_tags_async",
        "fetch_usage_metrics",
        "fetch_usage_metrics_async",
        "from_env",
        "get_billing_items",
        "get_billing_items_async",
        "get_cost_and_usage",
        "get_cost_and_usage_async",
        "get_credentials",
    ],
    "AzureCloudClient": [
        "check_ri_report_once",
        "check_ri_report_once_async",
        "download_ri_csv",
        "download_ri_csv_stream",
        "from_env",
        "get_access_token",
        "get_access_token_async",
        "get_ri_csv_as_json",
        "get_ri_csv_url",
        "get_ri_csv_url_async",
        "get_ri_location",
        "get_ri_location_async",
        "get_ri_report",
        "get_ri_report_async",
        "refresh_token",
        "refresh_token_async",
    ],
    "HuaweiCloudClient": [
        "fetch_budgets",
        "fetch_resource_tags",
        "fetch_resource_tags_async",
        "fetch_usage_metrics",
        "fetch_usage_metrics_async",
        "from_env",
        "get_credentials",
        "query_monthly_bill_summary",
        "query_monthly_bill_summary_async",
        "query_monthly_bills",
        "query_monthly_bills_async",
    ],
    "TencentCloudClient": [
        "describe_account_balance",
        "describe_account_balance_async",
        "describe_bill_detail",
        "describe_bill_detail_async",
        "describe_bill_resource_summary",
        "describe_bill_resource_summary_async",
        "describe_bill_summary_by_product",
        "describe_bill_summary_by_product_async",
        "fetch_billing_items_by_billing_cycle",
        "fetch_billing_items_by_billing_cycle_async",
        "fetch_budgets",
        "fetch_budgets_async",
        "fetch_product_summary_billing_items",
        "fetch_product_summary_billing_items_async",
        "fetch_resource_summary_billing_items",
        "fetch_resource_summary_billing_items_async",
        "fetch_resource_tags",
        "fetch_resource_tags_async",
        "fetch_usage_metrics",
        "fetch_usage_metrics_async",
        "from_env",
        "get_credentials",
    ],
}

MODULES = {
    "cloud_billing": cloud_billing,
    "cloud_billing.common": common,
    "cloud_billing.alibaba_cloud": alibaba_cloud,
    "cloud_billing.aws_cloud": aws_cloud,
    "cloud_billing.azure_cloud": azure_cloud,
    "cloud_billing.huawei_cloud": huawei_cloud,
    "cloud_billing.tencent_cloud": tencent_cloud,
}

CLIENTS = {
    "AlibabaCloudClient": alibaba_cloud.AlibabaCloudClient,
    "AWSCloudClient": aws_cloud.AWSCloudClient,
    "AzureCloudClient": azure_cloud.AzureCloudClient,
    "HuaweiCloudClient": huawei_cloud.HuaweiCloudClient,
    "TencentCloudClient": tencent_cloud.TencentCloudClient,
}


def _public_method_names(cls) -> list[str]:
    return sorted(
        name
        for name, value in inspect.getmembers(cls)
        if not name.startswith("_") and callable(value)
    )


def test_package_exports_are_frozen():
    for module_name, expected in PUBLIC_EXPORTS.items():
        assert sorted(MODULES[module_name].__all__) == sorted(expected), module_name


def test_client_public_methods_are_frozen():
    for client_name, expected in PUBLIC_CLIENT_METHODS.items():
        assert _public_method_names(CLIENTS[client_name]) == sorted(
            expected
        ), client_name


def test_version_is_semver():
    parts = cloud_billing.__version__.split(".")
    assert len(parts) == 3, cloud_billing.__version__
    assert all(part.isdigit() for part in parts), cloud_billing.__version__
