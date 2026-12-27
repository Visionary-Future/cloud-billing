# Cloud Billing

![PyPI](https://img.shields.io/pypi/v/cloud-billing)
![Python Versions](https://img.shields.io/pypi/pyversions/cloud-billing)
![Tests](https://github.com/Visionary-Future/cloud-billing/actions/workflows/pytest.yml/badge.svg)
![License](https://img.shields.io/github/license/Visionary-Future/cloud-billing)

查询多云账单的 Python SDK，外加一个网页工具，覆盖阿里云、AWS、Azure、华为云、腾讯云、Kubecost。1.0 起公开 API 按 semver 冻结，每家云一套独立的凭证模型。

[English](README.md)

## 快速开始：三步拿到第一张账单

```bash
pip install "cloud-billing[alibaba]"            # 1. 用到哪家装哪家
export ALIBABA_CLOUD_ACCESS_KEY_ID=...
export ALIBABA_CLOUD_ACCESS_KEY_SECRET=...
python - <<'PY'                                 # 2. 拉一个月，已经统一成 BillingItem
from cloud_billing import AlibabaCloudClient

client = AlibabaCloudClient.from_env(region_id="cn-hangzhou")
items = client.fetch_billing_items_by_billing_cycle("2026-11")
print(f"{len(items)} 条, 合计 {sum(i.amount for i in items):.2f}")
PY
```

3. 还没有 AK？建一个只读用户 —— 每家云的最小权限策略写在 [docs/authentication.md](docs/authentication.md)（阿里云 `AliyunBSSReadOnlyAccess`、AWS `ce:GetCostAndUsage`、Azure Cost Management Reader）。

每家云返回的都是同一个 `BillingItem` 模型（`product_name`、`instance_id`、`amount`、`currency`、`region`、`tags` 等），下游代码不需要按云区分：

```python
# AWS
from cloud_billing import AWSCloudClient

items = AWSCloudClient.from_env().get_billing_items(
    time_period={"Start": "2026-11-01", "End": "2026-12-01"},
    group_by=[{"Type": "DIMENSION", "Key": "SERVICE"}],
)

# 华为云
from cloud_billing import HuaweiCloudClient

items, error = HuaweiCloudClient.from_env().query_monthly_bills("2026-11")

# 腾讯云
from cloud_billing import TencentCloudClient

items = TencentCloudClient.from_env().fetch_billing_items_by_billing_cycle("2026-11")
```

**不想装？** 直接用网页版：<https://cloud-billing-web.visionary-future.com> —— 没有云账号也能加载示例账单看界面和 CSV 导出；用自己的凭证时，凭证只存在浏览器里，服务端无状态、不保存任何东西。

## 云厂商支持矩阵

| 云厂商 | 月账单 / 实例账单（`BillingItem`） | 其它数据 | Budgets | Usage | Tags | 安装 |
| --- | --- | --- | --- | --- | --- | --- |
| 阿里云 | `fetch_billing_items_by_billing_cycle` | 摊销成本 | ✓ | ✓ | ✓ | `cloud-billing[alibaba]` |
| AWS | `get_billing_items` | Cost Explorer 原始数据（`get_cost_and_usage`） | ✓ | ✓ | ✓ | `cloud-billing[aws]` |
| 华为云 | `query_monthly_bills` | 月度账单汇总 | ✓ | ✓ | ✓ | `cloud-billing[huawei]` |
| 腾讯云 | `fetch_billing_items_by_billing_cycle` | 资源 / 产品汇总、账户余额 | ✓ | ✓ | ✓ | `cloud-billing[tencent]` |
| Azure（仅中国区） | —（仅 RI 账单报告 CSV） | `get_ri_csv_as_json` | — | — | — | core |
| Kubecost | — | 分摊数据、连通性测试 | — | — | — | core |

阻塞式方法都有带 `_async` 后缀的异步版本（例如 `fetch_billing_items_by_billing_cycle_async`）。

## CLI

CLI 通过 `uvx` 运行，`uvx` 随 [uv](https://docs.astral.sh/uv/) 一起安装。按你的系统装一次 `uv`：

```bash
# macOS / Linux
curl -LsSf https://astral.sh/uv/install.sh | sh
# macOS 也可以用 Homebrew
brew install uv

# Windows (PowerShell)
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
# Windows 也可以用 winget
winget install --id=astral-sh.uv -e
```

`uvx --version` 能输出版本后，不写 Python，直接拉一个月统一格式的 `BillingItem` 并导出 CSV：

```bash
uvx --from "cloud-billing[alibaba]" cloud-billing pull --provider alibaba --month 2026-11 --csv out.csv
uvx --from "cloud-billing[aws]"     cloud-billing pull --provider aws     --month 2026-11 --csv out.csv
uvx --from "cloud-billing[huawei]"  cloud-billing pull --provider huawei  --month 2026-11 --csv out.csv
uvx --from "cloud-billing[tencent]" cloud-billing pull --provider tencent --month 2026-11 --csv out.csv
```

不传 `--csv` 就输出到 stdout；`--region` 覆盖默认 region。必须带
`--from "cloud-billing[<provider>]"`，因为 `uvx cloud-billing` 只装核心包，不带云厂商
SDK。Azure 不在 `pull` 里：它只提供 RI 账单报告，不提供统一的月度 `BillingItem`。

检查某一家的凭证和账单只读权限（覆盖阿里云、AWS、Azure、华为云、腾讯云）：

```bash
uvx --from "cloud-billing[alibaba]" cloud-billing doctor --provider alibaba
uvx --from "cloud-billing[aws]"     cloud-billing doctor --provider aws
uvx cloud-billing doctor --provider azure
```

`doctor` 会列出缺失的环境变量，并把 `AccessDenied` 翻译成需要的策略，例如阿里云缺
`AliyunBSSReadOnlyAccess`。Azure 只验证服务主体 token，不探测 Cost Management 角色。

## 仓库结构

- `cloud_billing/` — Python 包。每家云一个 client，账单条目都是 Pydantic 模型，`ProviderCredentials.from_env()` 支持从环境变量读凭证。
- `api/` — FastAPI 网页版：网页界面加 `/api/*` 接口，带 CSV 导出。无状态设计：凭证随每次请求传，服务端不保存；网页把凭证放在浏览器 localStorage。
- `tests/` — pytest 套件，覆盖 client、凭证处理和 API 入口。

云厂商 SDK 是可选依赖，用到哪家装哪家。Azure 和 Kubecost 走 REST 接口，不需要额外 SDK。

## 安装与各家示例

```bash
pip install "cloud-billing[alibaba]"    # 阿里云
pip install "cloud-billing[aws]"        # AWS
pip install "cloud-billing[huawei]"     # 华为云
pip install "cloud-billing[tencent]"    # 腾讯云
pip install cloud-billing               # 只装核心包
```

查阿里云原始账单：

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
