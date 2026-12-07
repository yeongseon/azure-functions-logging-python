# Installation

Installing `azure-functions-logging` requires Python 3.11-3.14 (`>=3.11,<3.15`). The package
declares one required runtime dependency, `azure-functions` (`>=1.21.0`, capped by Python version; see
[Azure Functions SDK compatibility](sdk-compatibility.md)), and uses the standard library
(`logging`, `json`, `contextvars`, `os`) for everything else.

## Using pip

**Verified 7 December 2026:** [public PyPI metadata](https://pypi.org/pypi/azure-functions-logging/json)
lists **0.16.0**, uploaded 1 November 2026; GitHub's latest release is v0.17.0.
The [Quickstart](getting-started.md) retains a historical pinned **0.13.4** run.
These are different baselines, not interchangeable publication claims.

### Published API availability

Fresh Python 3.11 wheel inspection confirmed:

| API | PyPI 0.13.4 reproduction | PyPI 0.16.0 | Checked-out source |
| --- | --- | --- | --- |
| `setup_logging`, `get_logger`, `logging_context`, `RedactionFilter` | Available | Available | Available |
| `configure_secure_redaction`, `attach_secure_redaction`, `IsolatedHandler` | Absent | Available | Available |
| `bind_context`, `JsonFormatter(profile=...)` | Absent | Absent | Available |

This verifies availability in these two wheels, not the first release of each API.
Source dependency caps in the SDK compatibility guide likewise do not
retroactively change wheel metadata.

The verification environment's simple-index response (including `pip index`
with an explicit public index) exposed only 0.13.4. A fresh Python 3.11 environment
installed the **0.16.0 wheel URL supplied by public PyPI JSON** and confirmed the
table above. If your index disagrees with public metadata, check its mirror/cache
and Python compatibility; do not infer global publication status from one resolver.

Install from PyPI:

```bash
pip install azure-functions-logging
```

To install a specific version, substitute the release you want (see the
[PyPI release history](https://pypi.org/project/azure-functions-logging/#history)):

```bash
pip install azure-functions-logging==X.Y.Z
```

## Adding to Requirements

For Azure Functions projects, add the package to your `requirements.txt` file to ensure it is available in the deployment environment:

```text
# requirements.txt
azure-functions
azure-functions-logging
```

Azure Functions reads `requirements.txt` during deployment and installs the listed packages in the remote environment.

For reproducible deployments, pin an exact release (`azure-functions-logging==X.Y.Z`) and bump it deliberately. The package follows semantic versioning and is pre-1.0, so a minor bump can carry behavior changes.

## Using pyproject.toml

If your project uses `pyproject.toml` for dependency management:

```toml
[project]
dependencies = [
    "azure-functions",
    "azure-functions-logging",
]
```

## Development Installation

To contribute to the project or run tests locally, clone the repository and install in editable mode with development dependencies:

```bash
git clone https://github.com/yeongseon/azure-functions-logging-python.git
cd azure-functions-logging-python
pip install -e ".[dev]"
```

This installs the package in editable mode along with development tools (pytest, mypy, ruff, bandit).

## Prerequisites

- **Python**: >= 3.11 (tested on 3.11, 3.12, 3.13, 3.14)
- **Required dependency**: `azure-functions>=1.21.0`. Everything else the package uses at runtime
  comes from the Python standard library. The OpenTelemetry trace-correlation feature is an
  optional `[otel]` extra (`pip install azure-functions-logging[otel]`), only needed if you pass
  `activate_trace_context=True`.
- **Build System**: [Hatch](https://hatch.pypa.io/) (for development and publishing)

## Verifying the Installation

After installation, verify the package is available:

```python
import azure_functions_logging
print(azure_functions_logging.__version__)
# X.Y.Z -- matches the installed distribution
```

Or from the command line:

```bash
python -c "import azure_functions_logging; print(azure_functions_logging.__version__)"
```

## Upgrading

To upgrade to the latest version:

```bash
pip install --upgrade azure-functions-logging
```

## Compatibility Notes

- This package is designed for the Azure Functions Python v2 programming model
- It works in both local development environments and Azure-hosted environments
- The package automatically detects its runtime environment and adjusts behavior accordingly
- While designed for Azure Functions, the logging helpers work in any Python application -- the Azure-specific features (context injection, host.json detection) simply have no effect outside Azure
