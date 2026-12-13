# Cloud Billing

![PyPI](https://img.shields.io/pypi/v/cloud-billing)
![Python Versions](https://img.shields.io/pypi/pyversions/cloud-billing)
![Tests](https://github.com/Visionary-Future/cloud-billing/actions/workflows/pytest.yml/badge.svg)
![License](https://img.shields.io/github/license/Visionary-Future/cloud-billing)

查询多云账单的 Python SDK，外加一个网页工具，覆盖阿里云、AWS、Azure、华为云、腾讯云、Kubecost。1.0 起公开 API 按 semver 冻结，每家云一套独立的凭证模型。

[English](README.md)

## 支持的云厂商

- **阿里云** — 实例账单、摊销成本
- **AWS** — Cost Explorer 的成本和用量，按日或按月
- **Azure** — Cost Management 报告（生成后轮询，CSV 导出）
- **华为云** — BSS API 月度账单汇总
- **腾讯云** — 账单明细、资源和产品汇总、账户余额
- **Kubecost** — 分摊数据、连通性测试

## 仓库结构

- `cloud_billing/` — Python 包。每家云一个 client，账单条目都是 Pydantic 模型，`ProviderCredentials.from_env()` 支持从环境变量读凭证。
- `api/` — FastAPI 网页版：网页界面加 `/api/*` 接口，带 CSV 导出。无状态设计：凭证随每次请求传，服务端不保存；网页把凭证放在浏览器 localStorage。
- `tests/` — pytest 套件，覆盖 client、凭证处理和 API 入口。

云厂商 SDK 是可选依赖，用到哪家装哪家。Azure 和 Kubecost 走 REST 接口，不需要额外 SDK。

## 快速开始

按需安装（只装你要用的云厂商）：

```bash
pip install "cloud-billing[alibaba]"    # 阿里云
pip install "cloud-billing[aws]"        # AWS
pip install "cloud-billing[huawei]"     # 华为云
pip install "cloud-billing[tencent]"    # 腾讯云
```

只装核心包（不带任何云厂商 SDK）：

```bash
pip install cloud-billing
```

查阿里云账单：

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

查 AWS 成本：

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

查华为云月度账单：

```python
from cloud_billing.huawei_cloud import HuaweiCloudClient

client = HuaweiCloudClient(
    access_key="your_access_key",
    secret_key="your_secret_key",
    domain_id="your_domain_id",
)

bill_items, error = client.query_monthly_bill_summary(bill_cycle="2024-01")
```

## 网页版

网页版从源码跑，不进 PyPI 包：

```bash
git clone https://github.com/Visionary-Future/cloud-billing.git
cd cloud-billing
pip install -e ".[saas,alibaba]"   # 按需加 extras
uvicorn api.index:app --port 8000
```

然后浏览器打开 http://localhost:8000。

## 许可证

Apache License 2.0，见 [LICENSE](https://github.com/Visionary-Future/cloud-billing/blob/main/LICENSE)。
