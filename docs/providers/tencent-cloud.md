# Tencent Cloud

The Tencent Cloud billing client provides access to bill data, budgets, usage
metrics and resource tags through the Billing, Monitor and Tag APIs.

## Features

- Instance-level bill detail via `describe_bill_detail()`
- Resource-level and product-level cost summaries
- Account balance query
- Budget pull via `fetch_budgets()` (billing `DescribeBudget`)
- Usage metric pull via `fetch_usage_metrics()` (monitor `GetMonitorData`)
- Resource tag pull via `fetch_resource_tags()` (tag `DescribeResourceTagsByResourceIds`)
- All bill methods normalize to the unified `BillingItem` model

## Basic Usage

### Client Initialization

```python
from cloud_billing.tencent_cloud import TencentCloudClient

client = TencentCloudClient(
    secret_id="your_secret_id",
    secret_key="your_secret_key",
    region="ap-guangzhou",  # Optional, defaults to ap-guangzhou
)
```

### Getting Billing Data

```python
# Instance-level bill detail, normalized to the unified model.
items = client.fetch_billing_items_by_billing_cycle("2025-12")

# Resource-level cost summary.
summary = client.fetch_resource_summary_billing_items("2025-12")

# Product-level cost summary.
products = client.fetch_product_summary_billing_items("2025-12")

# Current account balance.
balance = client.describe_account_balance()
```

## Budget / Usage / Tag 拉取

账单之外，SDK 还能拉预算、云监控用量和资源标签，归一化到
`cloud_billing.common.models` 里的 `BudgetItem` / `UsageItem` / `ResourceTagItem`。
SDK 只负责"拉"，预算执行率对比、闲置分析等是使用方的事。

```python
# 预算（费用中心 DescribeBudget）
budgets = client.fetch_budgets(budget_status="ACTIVE")
for b in budgets:
    print(b.budget_name, b.budget_limit, b.actual_spend)

# 用量（云监控 GetMonitorData，时间格式 "YYYY-MM-DD HH:MM:SS"）
usage = client.fetch_usage_metrics(
    namespace="QCE/CVM",
    metric_name="CpuUsage",
    start_time="2026-01-01 00:00:00",
    end_time="2026-01-01 01:00:00",
    period=60,
    instances=[{"InstanceId": "ins-xxx"}],
)

# 资源标签（标签服务 DescribeResourceTagsByResourceIds）
tags = client.fetch_resource_tags(
    service_type="cvm",
    resource_prefix="instance",
    resource_ids=["ins-001", "ins-002"],
    resource_region="ap-guangzhou",
)
```

## Configuration

### Authentication

| Variable | Description |
|---|---|
| `TENCENTCLOUD_SECRET_ID` | Secret ID |
| `TENCENTCLOUD_SECRET_KEY` | Secret Key |

SDK credentials can also be passed directly to the client constructor.

## Error Handling

SDK errors raise `TencentCloudSDKException` with the provider's `code`,
`message` and `requestId` attached. Bill detail, budgets, usage and tag
methods all paginate automatically; a month outside the supported window
(up to 18 months back for bill detail) raises a provider error.

## See Also

- [Billing API documentation](https://cloud.tencent.com/document/product/555/19170)
- [Monitor GetMonitorData](https://cloud.tencent.com/document/api/248/31014)
- [Tag DescribeResourceTagsByResourceIds](https://cloud.tencent.com/document/api/651/35326)
