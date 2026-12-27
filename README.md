# Cloud Billing

![PyPI](https://img.shields.io/pypi/v/cloud-billing)
![Python Versions](https://img.shields.io/pypi/pyversions/cloud-billing)
![Tests](https://github.com/Visionary-Future/cloud-billing/actions/workflows/pytest.yml/badge.svg)
![License](https://img.shields.io/github/license/Visionary-Future/cloud-billing)

Python SDK and a stateless web app for pulling billing data from Alibaba Cloud, AWS, Azure, Huawei Cloud, Tencent Cloud, and Kubecost. Version 1.0: public API frozen under semver, one credential model per provider.

[简体中文](README.zh.md)

## Quick Start: first bill in three steps

```bash
pip install "cloud-billing[alibaba]"            # 1. install only the providers you use
export ALIBABA_CLOUD_ACCESS_KEY_ID=...
export ALIBABA_CLOUD_ACCESS_KEY_SECRET=...
python - <<'PY'                                 # 2. pull one month, already normalized
from cloud_billing import AlibabaCloudClient

client = AlibabaCloudClient.from_env(region_id="cn-hangzhou")
items = client.fetch_billing_items_by_billing_cycle("2026-11")
print(f"{len(items)} items, total {sum(i.amount for i in items):.2f}")
PY
```

3. Need a key? Create a read-only user — [docs/authentication.md](docs/authentication.md) lists the exact policy per provider (`AliyunBSSReadOnlyAccess`, `ce:GetCostAndUsage`, Cost Management Reader).

Every provider returns the same `BillingItem` model (`product_name`, `instance_id`, `amount`, `currency`, `region`, `tags`, ...), so the downstream code is identical across clouds:

```python
# AWS
from cloud_billing import AWSCloudClient

items = AWSCloudClient.from_env().get_billing_items(
    time_period={"Start": "2026-11-01", "End": "2026-12-01"},
    group_by=[{"Type": "DIMENSION", "Key": "SERVICE"}],
)

# Huawei Cloud
from cloud_billing import HuaweiCloudClient

items, error = HuaweiCloudClient.from_env().query_monthly_bills("2026-11")

# Tencent Cloud
from cloud_billing import TencentCloudClient

items = TencentCloudClient.from_env().fetch_billing_items_by_billing_cycle("2026-11")
```

**No install?** Try the hosted playground: <https://cloud-billing-web.visionary-future.com> — load a sample bill without credentials, or enter your own (credentials stay in your browser; the server is stateless and stores nothing).

## Provider support matrix

| Provider | Monthly / instance bill (`BillingItem`) | Other data | Budgets | Usage | Tags | Install |
| --- | --- | --- | --- | --- | --- | --- |
| Alibaba Cloud | `fetch_billing_items_by_billing_cycle` | amortized cost | ✓ | ✓ | ✓ | `cloud-billing[alibaba]` |
| AWS | `get_billing_items` | raw Cost Explorer (`get_cost_and_usage`) | ✓ | ✓ | ✓ | `cloud-billing[aws]` |
| Huawei Cloud | `query_monthly_bills` | monthly bill summary | ✓ | ✓ | ✓ | `cloud-billing[huawei]` |
| Tencent Cloud | `fetch_billing_items_by_billing_cycle` | resource / product summary, account balance | ✓ | ✓ | ✓ | `cloud-billing[tencent]` |
| Azure (China only) | — (RI billing report CSV) | `get_ri_csv_as_json` | — | — | — | core |
| Kubecost | — | allocation data, connection test | — | — | — | core |

Async variants of the blocking methods carry an `_async` suffix (e.g. `fetch_billing_items_by_billing_cycle_async`).

## CLI

The CLI runs through `uvx`, which comes with [uv](https://docs.astral.sh/uv/).
Install `uv` once on your platform:

```bash
# macOS / Linux
curl -LsSf https://astral.sh/uv/install.sh | sh
# macOS also
brew install uv

# Windows (PowerShell)
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
# Windows also
winget install --id=astral-sh.uv -e
```

Verify with `uvx --version`, then pull one month of normalized `BillingItem`
rows as CSV without writing Python:

```bash
uvx --from "cloud-billing[alibaba]" cloud-billing pull --provider alibaba --month 2026-11 --csv out.csv
uvx --from "cloud-billing[aws]"     cloud-billing pull --provider aws     --month 2026-11 --csv out.csv
uvx --from "cloud-billing[huawei]"  cloud-billing pull --provider huawei  --month 2026-11 --csv out.csv
uvx --from "cloud-billing[tencent]" cloud-billing pull --provider tencent --month 2026-11 --csv out.csv
```

Omit `--csv` to write CSV to stdout; `--region` overrides the provider default.
`--from "cloud-billing[<provider>]"` is required because `uvx cloud-billing`
installs only the core package without vendor SDKs. Azure is not available in
`pull`: it exposes the RI billing report rather than the unified monthly
`BillingItem`.

Check credentials and billing read permission for one provider (Alibaba, AWS,
Azure, Huawei, Tencent):

```bash
uvx --from "cloud-billing[alibaba]" cloud-billing doctor --provider alibaba
uvx --from "cloud-billing[aws]"     cloud-billing doctor --provider aws
uvx cloud-billing doctor --provider azure
```

`doctor` prints missing environment variables and translates `AccessDenied`
into the required policy, e.g. `AliyunBSSReadOnlyAccess` for Alibaba Cloud.
For Azure it verifies the service-principal token only; the Cost Management
role is not probed.

## Repo Layout

- `cloud_billing/` — the Python package. One client per provider, Pydantic models for bill items, and `ProviderCredentials.from_env()` to load credentials from environment variables.
- `api/` — FastAPI app serving the web UI and the `/api/*` endpoints, with CSV export. Stateless: credentials are sent in each request body and never stored server-side; the UI keeps them in browser localStorage.
- `tests/` — pytest suite covering clients, credential handling, and the API entry point.

Provider SDKs are optional extras, so you only install what you use. Azure and Kubecost talk REST APIs and need no extra SDK.

## Install and per-provider examples

```bash
pip install "cloud-billing[alibaba]"    # Alibaba Cloud
pip install "cloud-billing[aws]"        # AWS
pip install "cloud-billing[huawei]"     # Huawei Cloud
pip install "cloud-billing[tencent]"    # Tencent Cloud
pip install cloud-billing               # core only (no cloud vendor SDKs)
```

Get raw billing data from Alibaba Cloud:

```python
from cloud_billing.alibaba_cloud import AlibabaCloudClient

client = AlibabaCloudClient(
    access_key_id="your_access_key",
    access_key_secret="your_secret_key",
    region_id="cn-hangzhou"
)

billing_data = client.fetch_instance_bill_by_billing_cycle(
    billing_cycle="2024-01"
)
```

Get cost data from AWS:

```python
from cloud_billing.aws_cloud import AWSCloudClient

client = AWSCloudClient(
    access_key_id="your_access_key",
    secret_access_key="your_secret_key",
)

cost_data = client.get_cost_and_usage(
    time_period={"Start": "2024-01-01", "End": "2024-02-01"},
    granularity="MONTHLY",
    group_by=[{"Type": "DIMENSION", "Key": "SERVICE"}],
)
```

Get the monthly bill from Huawei Cloud:

```python
from cloud_billing.huawei_cloud import HuaweiCloudClient

client = HuaweiCloudClient(
    access_key="your_access_key",
    secret_key="your_secret_key",
    domain_id="your_domain_id",
)

bill_items, error = client.query_monthly_bill_summary(bill_cycle="2024-01")
```

## Web App

The web app runs from a checkout; it is not part of the PyPI package:

```bash
git clone https://github.com/Visionary-Future/cloud-billing.git
cd cloud-billing
pip install -e ".[saas,alibaba]"   # add the extras you need
uvicorn api.index:app --port 8000
```

Then open http://localhost:8000.

## License

This project is licensed under the Apache License 2.0 - see the [LICENSE](https://github.com/Visionary-Future/cloud-billing/blob/main/LICENSE) file for details.
