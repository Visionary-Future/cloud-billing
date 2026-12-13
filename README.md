# Cloud Billing

![PyPI](https://img.shields.io/pypi/v/cloud-billing)
![Python Versions](https://img.shields.io/pypi/pyversions/cloud-billing)
![Tests](https://github.com/Visionary-Future/cloud-billing/actions/workflows/pytest.yml/badge.svg)
![License](https://img.shields.io/github/license/Visionary-Future/cloud-billing)

Python SDK and a stateless web app for pulling billing data from Alibaba Cloud, AWS, Azure, Huawei Cloud, Tencent Cloud, and Kubecost. Version 1.0: public API frozen under semver, one credential model per provider.

[简体中文](README.zh.md)

## Supported Cloud Providers

- **Alibaba Cloud** — instance bills and amortized cost
- **AWS** — cost and usage from AWS Cost Explorer, daily or monthly granularity
- **Azure** — Cost Management reports (generate, then poll, with CSV export)
- **Huawei Cloud** — monthly bill summary from the BSS API
- **Tencent Cloud** — bill details, resource and product summaries, account balance
- **Kubecost** — allocation data and connection testing

## Repo Layout

- `cloud_billing/` — the Python package. One client per provider, Pydantic models for bill items, and `ProviderCredentials.from_env()` to load credentials from environment variables.
- `api/` — FastAPI app serving the web UI and the `/api/*` endpoints, with CSV export. Stateless: credentials are sent in each request body and never stored server-side; the UI keeps them in browser localStorage.
- `tests/` — pytest suite covering clients, credential handling, and the API entry point.

Provider SDKs are optional extras, so you only install what you use. Azure and Kubecost talk REST APIs and need no extra SDK.

## Quick Start

Install the package with only the cloud provider SDKs you need:

```bash
pip install "cloud-billing[alibaba]"    # Alibaba Cloud
pip install "cloud-billing[aws]"        # AWS
pip install "cloud-billing[huawei]"     # Huawei Cloud
pip install "cloud-billing[tencent]"    # Tencent Cloud
```

Install only the core package (no cloud vendor dependencies):

```bash
pip install cloud-billing
```

Get billing data from Alibaba Cloud:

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