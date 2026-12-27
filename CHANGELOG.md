# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html)
since 1.0.0 (see docs/api-stability.md).

**Rules (enforced in review):**

- Every breaking change MUST be listed under the current `Unreleased` section
  together with migration notes. A PR that breaks the public API without a
  changelog entry is not merged.
- The `pyproject.toml` version, `cloud_billing.__version__`, and the newest
  version header in this file must always match. CI checks this on every push
  (`scripts/check_release_consistency.py`).

## [Unreleased]

### Changed

- Web playground: typed credentials now persist in `sessionStorage` (cleared
  when the tab closes) instead of `localStorage`, limiting the blast radius
  of a compromised script. The header note reflects this.
- Tooling: `.pre-commit-config.yaml` hooks bumped to pre-commit-hooks v5.0.0,
  black 25.1.0 and isort 6.0.1, matching the formatters in `pyproject.toml`;
  stale `migrations` exclusions removed.
- Docs: the provider matrix in both READMEs and the `AzureCloudClient`
  docstring now state that the Azure client targets Azure China endpoints
  only; `docs/api-stability.md` documents the two error-handling contracts;
  `docs/contributing.md` adds playground deployment notes (rate limiting,
  Tencent SDK split packages).
- Dependencies: `pyproject.toml` + `poetry.lock` are now the single source
  of dependency truth. Removed the flat `requirements.txt` /
  `requirements-core.txt` — nothing installs them anymore (Vercel uses
  `uv pip install -e '.[saas,…]'`, CI installs from `pyproject.toml`) — and
  removed the stale `docs/scripts_export_csv.md`, which documented a script
  deleted in 3c0a7ad and was the last consumer of `requirements.txt`.

### Fixed

- CSV exports (playground API downloads and `cloud-billing pull`) neutralize
  string cells starting with `=`, `+`, `@`, tab or CR to prevent spreadsheet
  formula injection; numeric-looking values such as `-123.45` are untouched
  (`cloud_billing.common.utils.sanitize_csv_value`).

### Removed

- `AzurePollResponse.records` — the playground poll endpoint never populates
  it. The playground API is not covered by the package's semver freeze.

## [1.1.0] - 2026-12-26

### Added

- `cloud-billing` CLI (`cloud_billing.cli`): `pull` fetches one month of
  normalized `BillingItem` rows as CSV for Alibaba Cloud, AWS, Huawei Cloud,
  and Tencent Cloud; `doctor` checks credentials and billing read permissions
  for Alibaba Cloud, AWS, Huawei Cloud, and Tencent Cloud, and verifies the
  Azure service-principal token (the Cost Management role is not probed).
  Permission failures are turned into provider policy hints. Vendor SDKs stay
  optional via `cloud-billing[<provider>]`; missing SDKs print the matching
  `uvx --from` command.
- Web playground demo mode: a "load sample bill" button renders sample data and
  exports CSV entirely in the browser with no credentials or backend request.
  Each cloud panel includes a one-minute read-only access guide with copyable
  policy JSON; `docs/authentication.md` adds matching IAM/RAM/RBAC policy
  snippets for all supported providers. API copy now calls the hosted service
  a playground/demo rather than SaaS.

### Fixed

- `AWSCloudClient`: the Cost Explorer and Budgets clients now take their
  region from `region_name` instead of a hard-coded `us-east-1`. In the
  `aws` partition both services are regionless and still resolve to
  `us-east-1`, so global accounts are unaffected. In the `aws-cn` partition
  they resolve to `ce.cn-northwest-1.amazonaws.com.cn` and
  `budgets.amazonaws.com.cn`; previously China-partition credentials were
  sent to the global endpoint and failed authentication. Pass a China region
  (`cn-north-1` or `cn-northwest-1`) as `region_name` for AWS China accounts.

## [1.0.0] - 2026-12-09

### Added

- Unified credential handling: `cloud_billing.common.credentials` provides
  immutable per-provider credential objects (`AlibabaCredentials`,
  `AWSCredentials`, `AzureCredentials`, `HuaweiCredentials`,
  `TencentCredentials`), each with `from_env()` loading from the provider's
  standard environment variables, `to_dict()`, and `redacted()` for
  log-safe output. `load_credentials(provider)` dispatches by provider name.
- Every provider client now accepts a keyword-only `credentials=` argument in
  addition to its positional credential arguments, and gains a `from_env()`
  classmethod. Existing positional construction is unchanged.
- API freeze: the public surface (package exports and client methods) is
  pinned by `tests/test_public_api.py`; semver is now promised
  (docs/api-stability.md).
- Changelog process: this file, plus a CI job verifying version consistency
  across `pyproject.toml`, `cloud_billing/__init__.py`, and `CHANGELOG.md`.
- Authentication reference covering all providers in one place
  (docs/authentication.md).

### Changed

- Version 1.0.0; classifier moved to Production/Stable. Public API frozen
  under semver: breaking changes now require a MAJOR bump, deprecations a
  `DeprecationWarning` for at least one minor release before removal.

## [0.4.0] - 2026-12-09

### Added

- Budget, resource usage, and tag pull APIs for Alibaba, AWS, Huawei, and
  Tencent (budget execution, usage metrics, resource tags).

## [0.3.0] - 2026-12-09

### Added

- Unified `BillingItem` model in `cloud_billing.common.models` with
  normalization adapters for all four providers. Provider-specific response
  types remain available; normalized `fetch_*_billing_items` methods return
  the common model.

## [0.2.0] - 2026-12-07

### Changed

- **Breaking:** cloud provider SDKs moved to extras. A bare
  `pip install cloud-billing` no longer installs vendor SDKs; install them
  per provider, e.g. `pip install 'cloud-billing[alibaba]'`. Importing a
  provider client without its SDK raises an `ImportError` naming the extra.
- Python 3.13 and 3.14 added to the CI matrix and classifiers.
- Alibaba Cloud request timeout changed from 3000 to 30 (seconds); HTTP
  endpoints switched to https; transient failures retried with exponential
  backoff.

### Added

- Exposed `timeout`, `max_retries`, and `retry_backoff_seconds` on
  `AlibabaCloudClient`.
- CI: `bare-install` smoke test and sdist/wheel `build` jobs.

## [0.1.25] - 2026-07-08

### Added

- Tencent Cloud billing client.
- PyPI publish workflow and build tooling.
- Apache 2.0 license headers across the codebase.

### Changed

- AWS and Huawei Cloud provider docs rewritten.
