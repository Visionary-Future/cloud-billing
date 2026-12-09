#!/usr/bin/env python3
# Copyright 2025 Visionary Future
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Verify release consistency: pyproject.toml, package __version__, CHANGELOG.md.

The three version strings must match. Run from CI on every push; exit code 1
with a diff-style report on mismatch.
"""

import pathlib
import re
import sys
import tomllib

ROOT = pathlib.Path(__file__).resolve().parents[1]


def pyproject_version() -> str:
    data = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    return data["project"]["version"]


def package_version() -> str:
    text = (ROOT / "cloud_billing" / "__init__.py").read_text(encoding="utf-8")
    match = re.search(r'__version__\s*=\s*"([^"]+)"', text)
    if match is None:
        raise SystemExit("cloud_billing/__init__.py: __version__ not found")
    return match.group(1)


def changelog_version() -> str:
    text = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    match = re.search(r"^## \[([0-9]+\.[0-9]+\.[0-9]+)\]", text, re.MULTILINE)
    if match is None:
        raise SystemExit(
            "CHANGELOG.md: no version header found (expected e.g. '## [1.0.0]')"
        )
    return match.group(1)


def main() -> int:
    versions = {
        "pyproject.toml": pyproject_version(),
        "cloud_billing/__init__.py": package_version(),
        "CHANGELOG.md": changelog_version(),
    }
    expected = versions["pyproject.toml"]
    mismatches = {
        source: value for source, value in versions.items() if value != expected
    }
    if mismatches:
        print(
            f"Version mismatch: pyproject.toml declares {expected!r}", file=sys.stderr
        )
        for source, value in mismatches.items():
            print(f"  {source}: {value!r}", file=sys.stderr)
        print("Bump all three together and add a CHANGELOG entry.", file=sys.stderr)
        return 1
    print(f"Release consistency OK: {expected}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
