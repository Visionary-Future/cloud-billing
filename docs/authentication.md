# Authentication

One reference for every cloud provider's credential configuration. All
providers share the same three-step pattern:

1. Pass credentials positionally to the client constructor (backward
   compatible), **or** as a single immutable credential object.
2. Load credentials from environment variables with `from_env()` — on the
   credential class or directly on the client.
3. Never put secrets in source code or logs; use `redacted()` for log output.

## Credential objects

`cloud_billing.common.credentials` defines one immutable (frozen) dataclass
per provider. Construction fails with a `TypeError` if any field is missing.

| Provider | Credential class | Fields | Environment variables | Extra |
|---|---|---|---|---|
| Alibaba Cloud | `AlibabaCredentials` | `access_key_id`, `access_key_secret` | `ALIBABA_CLOUD_ACCESS_KEY_ID`, `ALIBABA_CLOUD_ACCESS_KEY_SECRET` | `cloud-billing[alibaba]` |
| AWS | `AWSCredentials` | `access_key_id`, `secret_access_key` | `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` | `cloud-billing[aws]` |
| Azure | `AzureCredentials` | `tenant_id`, `client_id`, `client_secret` | `AZURE_TENANT_ID`, `AZURE_CLIENT_ID`, `AZURE_CLIENT_SECRET` | core (no extra) |
| Huawei Cloud | `HuaweiCredentials` | `access_key`, `secret_key`, `domain_id` | `HUAWEI_ACCESS_KEY`, `HUAWEI_SECRET_KEY`, `HUAWEI_DOMAIN_ID` | `cloud-billing[huawei]` |
| Tencent Cloud | `TencentCredentials` | `secret_id`, `secret_key` | `TENCENT_SECRET_ID`, `TENCENT_SECRET_KEY` | `cloud-billing[tencent]` |

All classes are also re-exported from their provider package, e.g.
`from cloud_billing.alibaba_cloud import AlibabaCredentials`, and from
`cloud_billing.common`.

Common behaviour:

- **`from_env(environ=None)`** — build from the provider's standard
  environment variables. Raises `KeyError` naming every variable that is
  unset or empty. An explicit `environ` mapping can be passed for tests.
- **`to_dict()`** — all fields as a plain dict.
- **`redacted()`** — dict safe for logs; every field with "secret" in its
  name is replaced by `"***"`.

```python
from cloud_billing.common import load_credentials
from cloud_billing.alibaba_cloud import AlibabaCloudClient, AlibabaCredentials

# 1. Explicit credential object
creds = AlibabaCredentials(access_key_id="LTAI...", access_key_secret="...")
client = AlibabaCloudClient(credentials=creds, region_id="cn-hangzhou")

# 2. From environment variables
creds = AlibabaCredentials.from_env()
# equivalent dispatch by provider name ("AWS", "Alibaba Cloud", "alibaba" all work)
creds = load_credentials("alibaba")

# 3. Straight to a client
client = AlibabaCloudClient.from_env(region_id="cn-hangzhou")

# Logging without leaking secrets
logger.info("using credentials %s", client.credentials.redacted())
```

`from_env()` never reads from cloud-SDK config files (e.g. `~/.aws`,
`~/.alibaba`); it only reads the environment variables listed above.

## Per-provider reference

### Alibaba Cloud

=== "Positional (existing style)"

    ```python
    client = AlibabaCloudClient(
        access_key_id="LTAI...",
        access_key_secret="...",
        region_id="cn-hangzhou",
    )
    ```

=== "Credential object"

    ```python
    client = AlibabaCloudClient(
        credentials=AlibabaCredentials(access_key_id="LTAI...", access_key_secret="..."),
        region_id="cn-hangzhou",
    )
    ```

=== "Environment"

    ```python
    # export ALIBABA_CLOUD_ACCESS_KEY_ID="LTAI..."
    # export ALIBABA_CLOUD_ACCESS_KEY_SECRET="..."
    client = AlibabaCloudClient.from_env(region_id="cn-hangzhou")
    ```

Access keys are created in the Alibaba Cloud RAM console; the key needs
billing read permissions (e.g. `AliyunBSSReadOnlyAccess`).

### AWS

=== "Positional (existing style)"

    ```python
    client = AWSCloudClient(
        access_key_id="AKIA...",
        secret_access_key="...",
        region_name="us-east-1",
    )
    ```

=== "Credential object"

    ```python
    client = AWSCloudClient(
        credentials=AWSCredentials(access_key_id="AKIA...", secret_access_key="..."),
        region_name="us-east-1",
    )
    ```

=== "Environment"

    ```python
    # export AWS_ACCESS_KEY_ID="AKIA..."
    # export AWS_SECRET_ACCESS_KEY="..."
    client = AWSCloudClient.from_env(region_name="us-east-1")
    ```

The IAM user needs `ce:GetCostAndUsage`, `budgets:*`, and related read
permissions.

`region_name` selects the AWS partition. For global accounts any region
works: Cost Explorer and Budgets are regionless there and resolve to
`us-east-1`. For AWS China accounts (Beijing / Ningxia) pass `cn-north-1` or
`cn-northwest-1`; the clients then use the `aws-cn` partition endpoints
(`ce.cn-northwest-1.amazonaws.com.cn`, `budgets.amazonaws.com.cn`).

### Azure

=== "Positional (existing style)"

    ```python
    client = AzureCloudClient(
        tenant_id="...",
        client_id="...",
        client_secret="...",
    )
    ```

=== "Credential object"

    ```python
    client = AzureCloudClient(
        credentials=AzureCredentials(tenant_id="...", client_id="...", client_secret="..."),
    )
    ```

=== "Environment"

    ```python
    # export AZURE_TENANT_ID="..."
    # export AZURE_CLIENT_ID="..."
    # export AZURE_CLIENT_SECRET="..."
    client = AzureCloudClient.from_env()
    ```

Azure uses a service principal (app registration) with Cost Management read
permissions. Azure is part of the core install; no extra needed.

### Huawei Cloud

=== "Positional (existing style)"

    ```python
    client = HuaweiCloudClient(
        access_key="...",
        secret_key="...",
        domain_id="...",
        region_id="cn-east-3",
    )
    ```

=== "Credential object"

    ```python
    client = HuaweiCloudClient(
        credentials=HuaweiCredentials(access_key="...", secret_key="...", domain_id="..."),
        region_id="cn-east-3",
    )
    ```

=== "Environment"

    ```python
    # export HUAWEI_ACCESS_KEY="..."
    # export HUAWEI_SECRET_KEY="..."
    # export HUAWEI_DOMAIN_ID="..."
    client = HuaweiCloudClient.from_env(region_id="cn-east-3")
    ```

### Tencent Cloud

=== "Positional (existing style)"

    ```python
    client = TencentCloudClient(
        secret_id="...",
        secret_key="...",
        region="ap-guangzhou",
    )
    ```

=== "Credential object"

    ```python
    client = TencentCloudClient(
        credentials=TencentCredentials(secret_id="...", secret_key="..."),
        region="ap-guangzhou",
    )
    ```

=== "Environment"

    ```python
    # export TENCENT_SECRET_ID="..."
    # export TENCENT_SECRET_KEY="..."
    client = TencentCloudClient.from_env(region="ap-guangzhou")
    ```

### Kubecost

`KubecostClient` authenticates with a base URL only (`base_url` argument);
it has no credentials of its own. Put any reverse-proxy authentication in
front of it.

## Read-only policy JSON

Copy-paste minimal policies for a billing-only identity. Prefer the provider's
managed read-only policy when one fits; these snippets are the tightest set for
the SDK's pull methods.

### Alibaba Cloud (RAM)

```json
{
  "Version": "1",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "bss:DescribeInstanceBill",
        "bss:QueryInstanceBill",
        "bss:DescribeInstanceAmortizedCostByAmortizationPeriod"
      ],
      "Resource": "*"
    }
  ]
}
```

### AWS (IAM)

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "ce:GetCostAndUsage",
        "budgets:ViewBudget",
        "cloudwatch:GetMetricStatistics",
        "cloudwatch:GetMetricData",
        "tag:GetResources"
      ],
      "Resource": "*"
    }
  ]
}
```

### Azure (RBAC)

Grant the built-in **Cost Management Reader** role to the service principal at
the billing account scope:

```json
{
  "roleDefinitionName": "Cost Management Reader",
  "roleDefinitionId": "/providers/Microsoft.Authorization/roleDefinitions/72fafb9e-0641-4937-9268-a91bfd8191a3",
  "principalType": "ServicePrincipal",
  "principalId": "<service-principal-object-id>",
  "scope": "/providers/Microsoft.Billing/billingAccounts/<billing-account-id>"
}
```

### Huawei Cloud (IAM)

Attach the `BSS ReadOnlyAccess` system policy, or use this minimal policy:

```json
{
  "Version": "1.1",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "bss:bill:view",
        "bss:billDetail:view",
        "bss:monthlyBill:view",
        "bss:resource:view"
      ],
      "Resource": ["*"]
    }
  ]
}
```

### Tencent Cloud (CAM)

Attach `QcloudBillingReadOnlyAccess`, or use this minimal policy:

```json
{
  "version": "2.0",
  "statement": [
    {
      "effect": "allow",
      "action": [
        "billing:DescribeBillDetail",
        "billing:DescribeBillResourceSummary",
        "billing:DescribeBillSummaryByProduct",
        "billing:DescribeAccountBalance"
      ],
      "resource": ["*"]
    }
  ]
}
```

## Security notes

- Never hardcode credentials in source code; use environment variables or a
  secret manager.
- Prefer `redacted()` over `to_dict()` for any log output.
- Rotate credentials if they were ever committed or exposed.
- Each provider's access key should be scoped to billing read permissions
  only.
