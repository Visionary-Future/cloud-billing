# Installation

## Requirements

- Python 3.10 or higher
- pip or poetry for package management

## Install from PyPI

Install the core SDK plus only the cloud provider SDKs you need:

```bash
pip install "cloud-billing[alibaba]"    # Alibaba Cloud
pip install "cloud-billing[aws]"        # AWS
pip install "cloud-billing[huawei]"     # Huawei Cloud
pip install "cloud-billing[tencent]"    # Tencent Cloud
```

The base package (`pip install cloud-billing`) ships no vendor SDKs and
imports fine on its own; accessing a vendor client without its extra
raises an `ImportError` telling you which extra to install.

> **Breaking change (0.2.0):** vendor SDKs moved out of the base
> dependencies. Existing installs must add the matching extra.

## CLI Without Installing the Package (uvx)

The `cloud-billing` CLI can run ephemerally through `uvx`, which comes with
[uv](https://docs.astral.sh/uv/). Install `uv` once:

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

Then run the CLI with the provider extra you need:

```bash
uvx --from "cloud-billing[aws]" cloud-billing pull --provider aws --month 2026-11 --csv out.csv
uvx --from "cloud-billing[alibaba]" cloud-billing doctor --provider alibaba
```

## Install with Poetry

If you're using Poetry in your project:

```bash
poetry add "cloud-billing[alibaba]"
```

## Development Installation

For development or contributing to the project:

1. Clone the repository:
```bash
git clone https://github.com/visionary-future/cloud-billing.git
cd cloud-billing
```

2. Install with Poetry:
```bash
poetry install
```

3. Activate the virtual environment:
```bash
poetry shell
```

## Verify Installation

Test your installation by importing the package:

```python
import cloud_billing
print(cloud_billing.__version__)
```

## Dependencies

The package automatically installs the following dependencies:

- `aliyun-python-sdk-core` - For Alibaba Cloud API integration
- `boto3` - For AWS Cost Explorer API integration
- `huaweicloudsdkbss` / `huaweicloudsdkcore` - For Huawei Cloud BSS API integration
- `pydantic` - For data validation and type safety
- `requests` - For HTTP requests
- `requests-toolbelt` - Additional utilities for requests
- `python-dateutil` - For date parsing and manipulation

## Next Steps

Once installed, proceed to the [Quick Start](quickstart.md) guide to begin using the package.
