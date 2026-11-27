---
id: H-2026-11-27-fix-dependency-alerts
title: The locked Python packages have no known vulnerability
status: closed
adrs: []
skills: [r-develop, r-review, r-release, r-python, emailtodisk-develop, r-security, r-privacy, r-ux-ui-design, r-api-design, r-observability, r-performance]
roadmap: [W-22]
proposals: []
---

# The locked Python packages have no known vulnerability

## Plan

`r-plan` was not invoked: W-22 is a defect with a known expected behaviour. The session could not read the Dependabot alerts (HTTP 403), so `pip-audit` over the export of `uv.lock` and `npm audit` over `ui/package-lock.json` stood in for them.

## Develop

`pip-audit` found 46 known vulnerabilities: 42 in Pillow 12.3.0 and 4 in soupsieve 2.9.2. `npm audit` found none. `pyproject.toml` asks for `pillow>=13.0.0` and `requires-python >=3.12`, because the fixed Pillow and soupsieve need Python 3.11.5 or later. `uv lock` moved Pillow to 13.0.0 and soupsieve to 4.1.3, and dropped the packages that only Python 3.10 and 3.11 needed. README names Python 3.12.

## Review

Six gates passed. `pip-audit` after the change: no known vulnerabilities. Check skills: security, the fixed versions remove 46 findings. Not run: host targets, and a comparison with the alert list on GitHub.

## Release

Ships with the merge of the pull request by the owner.
