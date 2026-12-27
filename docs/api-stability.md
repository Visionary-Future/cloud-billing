# API Stability & Versioning

cloud-billing follows [Semantic Versioning](https://semver.org/spec/v2.0.0.html)
as of 1.0.0.

- **MAJOR** (x.0.0): breaking changes to the public API. Requires a
  `CHANGELOG.md` entry with migration notes.
- **MINOR** (1.x.0): new, backward-compatible additions (new clients, new
  methods, new parameters with defaults).
- **PATCH** (1.0.x): bug fixes with no API change.

## What counts as the public API

The following surface is frozen — changing it is a breaking change:

- Every name exported by the package `__all__` lists:
  `cloud_billing`, `cloud_billing.common`, `cloud_billing.alibaba_cloud`,
  `cloud_billing.aws_cloud`, `cloud_billing.azure_cloud`,
  `cloud_billing.huawei_cloud`, `cloud_billing.tencent_cloud`.
- Every public method (name, parameters, return type) of the five client
  classes: `AlibabaCloudClient`, `AWSCloudClient`, `AzureCloudClient`,
  `HuaweiCloudClient`, `TencentCloudClient`.
- The common data models in `cloud_billing.common.models` (`BillingItem`
  and friends), the retry helpers in `cloud_billing.common.retry`, and the
  credential classes in `cloud_billing.common.credentials`.

`tests/test_public_api.py` pins the export lists and client method names, so
an accidental rename or removal fails CI. Extending the public API is a
minor change: update the pin in the same PR.

Not part of the public API: module-internal helpers, `_`-prefixed members,
and anything not listed above. Relying on them is at your own risk.

## Error-handling contracts

The five clients do not share one error contract. This is part of the frozen
public API and will not be unified within a MAJOR version:

- `AlibabaCloudClient`, `AWSCloudClient`, `TencentCloudClient` raise on
  failure (provider SDK exceptions, wrapped in `RetryExhaustedError` once
  retries are exhausted).
- `AzureCloudClient` and `HuaweiCloudClient` return `(result, error)` tuples;
  `error` is a human-readable string, `None` on success.

New clients added in the future should raise exceptions.

## Deprecation policy

Removing something that is public API requires:

1. At least one MINOR release where it emits a `DeprecationWarning`
   explaining the replacement.
2. A `CHANGELOG.md` entry in the release that deprecates it.
3. Removal only in the next MAJOR release.

## Changelog rules

`CHANGELOG.md` follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).
Every PR must keep it honest:

- Breaking changes **must** be listed under `Unreleased` with migration
  notes. A PR that breaks the public API without a changelog entry will not
  be merged.
- New features and notable bug fixes get `Added` / `Fixed` entries under
  `Unreleased`.
- When releasing, move `Unreleased` content into a new version section and
  bump the version in `pyproject.toml` and `cloud_billing/__init__.py`
  **in the same commit**. CI enforces that all three match
  (`scripts/check_release_consistency.py`).

## What "never break userspace" means here

Upgrading cloud-billing within the same MAJOR version must not require
changing existing code. Concretely:

- Existing constructor signatures keep working: the 1.0 credential
  unification added `credentials=` as a keyword-only argument; all previous
  positional forms are unchanged.
- Deprecated names keep working (with a warning) until the next MAJOR.
- Bare installs must keep importing; vendor SDKs stay in extras.
