# Trusted Publisher Configuration

This document describes the required Trusted Publisher configuration for PropulsionTwin releases on TestPyPI and PyPI.

## Overview

PropulsionTwin uses [Trusted Publishing](https://docs.pypi.org/trusted-publishers/) via GitHub OIDC token exchange. No API tokens or credentials are stored in GitHub Actions workflows or secrets.

## Required Configurations

### TestPyPI Publisher

| Setting | Value |
|---|---|
| Project | `propulsiontwin` |
| Owner | `RehashVR` |
| Repository | `PropulsionTwin` |
| Workflow | `publish.yml` |
| GitHub environment | `testpypi` |

### Official PyPI Publisher

| Setting | Value |
|---|---|
| Project | `propulsiontwin` |
| Owner | `RehashVR` |
| Repository | `PropulsionTwin` |
| Workflow | `publish.yml` |
| GitHub environment | `pypi` |

### Workflow File Path

The workflow file is physically located at `.github/workflows/publish.yml` in the repository. However, the **Trusted Publisher configuration field expects only the workflow filename** — `publish.yml`, not the full path. GitHub's Trusted Publisher UI resolves the workflow relative to the `.github/workflows/` directory.

## GitHub Environment Requirements

Both `testpypi` and `pypi` GitHub environments must be created under **Settings → Environments** in the GitHub repository. The environments themselves do **not** require any permission configuration.

The `id-token: write` permission must be configured in the publishing job's `permissions` block within `.github/workflows/publish.yml`. Each publishing job (TestPyPI and PyPI) declares:

```yaml
permissions:
  contents: read
  id-token: write
```

This grants the job the OIDC token needed for Trusted Publishing with PyPI.

### Production Environment Recommendation

For the production `pypi` environment, configure **required reviewers** in the GitHub environment settings. This adds a manual approval gate before any production publication can proceed.

## Configuration Steps

1. Navigate to **Settings → Environments** in the GitHub repository
2. Create environment `testpypi`
3. Create environment `pypi`
4. (Recommended) Add required reviewers to the `pypi` environment
5. Navigate to the project page on [TestPyPI](https://test.pypi.org/manage/project/propulsiontwin/) or [PyPI](https://pypi.org/manage/project/propulsiontwin/)
6. Go to the **Trusted publishers** section
7. Click **Connect repository**
8. Select GitHub organization: `RehashVR`
9. Select repository: `PropulsionTwin`
10. Select workflow: `publish.yml`
11. Select environment: `testpypi` (or `pypi` for production)
12. Enable **Allow workflows from this repository to publish**

## Notes

- Trusted Publishing works by GitHub OIDC token exchange with PyPI — no API tokens are needed
- The `id-token: write` permission is declared in the workflow job, not in the environment
- Each environment (`testpypi`, `pypi`) requires separate Trusted Publisher configuration
- Do not create API-token secrets for publishing
- These configurations must be completed by the account owner before the publishing workflow can succeed

## Status

Not yet configured — pending account owner setup.