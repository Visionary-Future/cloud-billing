# Alibaba Cloud

The Alibaba Cloud billing client provides comprehensive access to billing and cost management data from Alibaba Cloud services.

## Features

- Instance billing data retrieval
- Amortized cost analysis
- Automatic pagination handling
- Instance-level cost details
- Multi-period data fetching

## Basic Usage

### Client Initialization

```python
from cloud_billing.alibaba_cloud import AlibabaCloudClient

# Using explicit credentials
client = AlibabaCloudClient(
    access_key_id="your_access_key_id",
    access_key_secret="your_access_key_secret",
    region_id="cn-hangzhou"
)

# Using environment variables
# Set ALIBABA_CLOUD_ACCESS_KEY_ID and ALIBABA_CLOUD_ACCESS_KEY_SECRET
client = AlibabaCloudClient.from_env(region_id="cn-hangzhou")
```

### Getting Instance Billing Data

```python
# Get billing data for a billing cycle (YYYY-MM format)
billing_items = client.fetch_instance_bill_by_billing_cycle(
    billing_cycle="2024-01"
)

print(f"Number of billing items: {len(billing_items)}")

# Iterate through billing items
for item in billing_items:
    print(f"Service: {item.ProductName}")
    print(f"Instance ID: {item.InstanceID}")
    print(f"Cost: {item.PretaxAmount} {item.Currency}")
    print(f"Usage: {item.Usage}")
    print(f"Billing Date: {item.BillingDate}")
```

### Getting Amortized Costs

```python
# Get amortized costs by amortization period
amortized_items = client.fetch_instance_amortized_cost_by_amortization_period(
    billing_cycle="2024-01"
)

for item in amortized_items:
    print(f"Service: {item.ProductName}")
    print(f"Amortized Amount: {item.CurrentAmortizationPretaxAmount}")
    print(f"Amortization Period: {item.AmortizationPeriod}")
    print(f"Status: {item.AmortizationStatus}")
```

### Unified Billing Model

Both APIs also come in a normalized flavor that returns the
provider-neutral `BillingItem` model from `cloud_billing.common.models`,
so code written against one cloud provider works unchanged with others:

```python
# Normalized instance bill
items = client.fetch_billing_items_by_billing_cycle(billing_cycle="2024-01")
# Normalized amortized cost
amortized = client.fetch_amortized_billing_items(billing_cycle="2024-01")

for item in items:
    print(f"Service: {item.product_name}")
    print(f"Instance ID: {item.instance_id}")
    print(f"Cost: {item.amount} {item.currency}")
    print(f"Tags: {item.tags}")
    print(f"Billing Date: {item.billing_date}")
```

`BillingItem` fields: `billing_cycle`, `billing_date`, `product_name`,
`product_code`, `instance_id`, `amount`, `currency`, `tags`, `region`,
`usage`, `usage_unit`, `subscription_type`, `account_id`, `account_name`.
Fields a provider does not report stay `None` (default values for
`amount` and `tags`). The original provider-typed methods
(`fetch_instance_bill_by_billing_cycle`,
`fetch_instance_amortized_cost_by_amortization_period`) keep their exact
behavior.

## Pagination

The client automatically handles pagination for large datasets:

```python
# Fetch with custom pagination parameters
billing_items = client.fetch_instance_bill_by_billing_cycle(
    billing_cycle="2024-01",
    max_page_size=100  # Results per page (default: 100)
)

# The client automatically fetches all pages and returns combined results
```

## Configuration

### Region Selection

Specify the region when initializing the client:

```python
# Common regions
client = AlibabaCloudClient(
    access_key_id="your_key",
    access_key_secret="your_secret",
    region_id="cn-hangzhou"  # Required parameter
)
```

### Timeout and Retry

Transient failures (network errors, HTTP 5xx) are retried automatically
through the shared retry policy in `cloud_billing.common.retry` — the
same policy every provider client uses. All parameters are configurable
and default to sensible values:

```python
client = AlibabaCloudClient(
    access_key_id="your_key",
    access_key_secret="your_secret",
    region_id="cn-hangzhou",
    timeout=30,                       # read timeout per request, seconds
    max_retries=3,                    # max attempts per request
    retry_backoff_seconds=(1.0, 2.0, 4.0),  # backoff between retries,
                                            # cycles from the start if
                                            # shorter than max_retries
)
```

Non-retryable errors (HTTP 4xx, JSON parse errors) raise immediately.
After exhausting retries the client raises `APIError`, chained to the
last underlying error.

### Async API

Every fetch method has an async twin that runs the sync call in a
worker thread, so asyncio event loops never block on network I/O:

```python
items = await client.fetch_billing_items_by_billing_cycle_async("2025-12")
amortized = await client.fetch_amortized_billing_items_async("2025-12")
```

Same parameters, same return value.

### Authentication

Multiple authentication methods are supported:

#### 1. Direct Credentials
```python
client = AlibabaCloudClient(
    access_key_id="LTAI...",
    access_key_secret="your_secret"
)
```

#### 2. Environment Variables
```bash
export ALIBABA_CLOUD_ACCESS_KEY_ID="LTAI..."
export ALIBABA_CLOUD_ACCESS_KEY_SECRET="your_secret"
```

```python
client = AlibabaCloudClient.from_env(region_id="cn-hangzhou")
```

#### 3. Unified credential objects

Credentials can also be passed as a single object, or loaded from
environment variables — see [Authentication](../authentication.md) for the
full reference.

```python
from cloud_billing.alibaba_cloud import AlibabaCredentials

client = AlibabaCloudClient(
    credentials=AlibabaCredentials(access_key_id="LTAI...", access_key_secret="..."),
    region_id="cn-hangzhou",
)
```

## Error Handling

The client raises exceptions for various error scenarios:

```python
from cloud_billing.alibaba_cloud.exceptions import (
    APIError,
    InvalidResponseError
)

try:
    billing_items = client.fetch_instance_bill_by_billing_cycle("2024-01")
except APIError as e:
    print(f"API error: {e}")
    # Handle API failures
except InvalidResponseError as e:
    print(f"Invalid response format: {e}")
    # Handle malformed responses
except ValueError as e:
    print(f"Invalid billing cycle format: {e}")
    # Ensure billing_cycle is in YYYY-MM format
```

## Advanced Features

### Filtering and Analysis

```python
# Group billing items by product
from collections import defaultdict

billing_items = client.fetch_instance_bill_by_billing_cycle(billing_cycle="2024-01")

product_costs = defaultdict(float)
for item in billing_items:
    product_costs[item.ProductName] += item.PretaxAmount

for product, cost in sorted(product_costs.items(), key=lambda x: x[1], reverse=True):
    print(f"{product}: ¥{cost:.2f}")

# Analyze by region
region_costs = defaultdict(float)
for item in billing_items:
    region_costs[item.Region] += item.PretaxAmount

for region, cost in sorted(region_costs.items(), key=lambda x: x[1], reverse=True):
    print(f"{region}: ¥{cost:.2f}")
```

## Best Practices

1. **Credentials Security**: Never hardcode credentials in source code
2. **Error Handling**: Always handle APIError and InvalidResponseError
3. **Caching**: Cache billing data for frequently accessed billing cycles
4. **Pagination**: Let the client handle pagination automatically
5. **Billing Cycle Format**: Always validate billing_cycle format before requests

## Troubleshooting

### Common Issues

**Authentication Errors**
- Verify access key ID and secret are correct
- Check if keys have billing API permissions
- Ensure region is correctly specified

**Invalid Billing Cycle Format**
- Use YYYY-MM format (e.g., "2024-01")
- Do not include day component
- Ensure hyphen is included

**Empty Results**
- Verify billing cycle exists and contains data
- Check that credentials have permission to access billing data
- Note that billing data may have a 1-2 day delay

### Billing Cycle Format

Always use YYYY-MM format for billing cycles:

```python
# Correct format
billing_items = client.fetch_instance_bill_by_billing_cycle("2024-01")

# Incorrect formats will raise ValueError
# client.fetch_instance_bill_by_billing_cycle("2024-01-01")  # ❌ Too detailed
# client.fetch_instance_bill_by_billing_cycle("202401")      # ❌ No hyphen
```

## See Also

- [API Reference](../api/alibaba-cloud.md) - Detailed API documentation
- [Examples](../examples.md) - More usage examples
- [Common Utilities](../api/common.md) - Shared utilities and helpers

## Budget / Usage / Tag 拉取

账单金额之外，SDK 还能拉预算、资源用量和资源标签三类数据，全部归一化到
`cloud_billing.common.models` 里的 `BudgetItem` / `UsageItem` / `ResourceTagItem`。
SDK 只负责"拉"，预算执行率对比、闲置分析等是使用方的事。

```python
from cloud_billing.alibaba_cloud import AlibabaCloudClient

client = AlibabaCloudClient("ak", "sk", region_id="cn-hangzhou")

# 预算（成本管理-预算概要，DescribeCostBudgetsSummary）
budgets = client.fetch_budgets(budget_status="notOverdue")
for b in budgets:
    print(b.budget_name, b.budget_limit, b.actual_spend)

# 资源用量（云监控 DescribeMetricList，时间参数为 epoch 毫秒）
usage = client.fetch_usage_metrics(
    namespace="acs_ecs_dashboard",
    metric_name="CPUUtilization",
    start_time=1767225600000,
    end_time=1767229200000,
    period=60,
    dimensions={"instanceId": "i-bp1..."},
    statistic="Average",
)

# 资源标签（标签服务 ListTagResources）
tags = client.fetch_resource_tags(
    ["arn:acs:ecs:cn-hangzhou:123456:instance/i-bp1..."]
)
```

注意：`fetch_budgets` 依赖 `DescribeCostBudgetsSummary`，该接口目前灰度开放，
未开通的账号会收到 API 报错；`fetch_usage_metrics` 的 namespace/metric 需与
云监控产品线一致（ECS 为 `acs_ecs_dashboard`）。
