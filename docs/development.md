# Development

This guide explains how to set up a development environment for `azure-functions-logging`.

## Documentation publication status

Checked 7 December 2026 for
[#734](https://github.com/yeongseon/azure-functions-logging-python/issues/734):

- The advertised canonical URL
  <https://yeongseon.dev/azure-functions-python/logging/> returned HTTP **200**
  via `curl -IL`; the response was served by GitHub Pages with
  `Last-Modified: Wed, 14 Oct 2026 01:11:52 GMT`.
- The returned HTML identifies MkDocs 1.6.1 / Material 9.7.7 and the canonical
  URL above. Its navigation lacks the current SDK compatibility entry, confirming
  that reachability is not proof of current `main` publication.
- This repository's Pages API reports a **legacy `gh-pages` branch, `/` source**,
  with a different repository-site URL (`/azure-functions-logging-python/`).
  That setting alone does not explain the canonical toolkit `/logging/` path.
- Checked-in workflows include a strict documentation build in `ci-test.yml`,
  but no documentation publication job. `publish.yml` publishes the package,
  not this documentation site. Do not add a competing publisher without first
  identifying the existing canonical-site owner.

**Still unverified:** the publisher/owner, source revision and trigger that copy
merged docs to the canonical toolkit path. No ordinary merged change was observed
reaching it during this work; the documentation PR is deliberately not merged.
The maintainer must identify that path and verify a merged marker before #734
can close. No publishing workflow, permissions or other repository was changed.

## Prerequisites

- Python 3.11-3.14 (`>=3.11,<3.15`)
- Git
- [uv](https://docs.astral.sh/uv/getting-started/installation/) on your `PATH`: `make install`
  (through `make bootstrap`) uses it to create `.venv` and install Hatch
- Make (a POSIX `make` and shell: Linux, macOS or WSL 2)

## Getting Started

1. Clone the repository:

   ```bash
   git clone https://github.com/yeongseon/azure-functions-logging-python.git
   cd azure-functions-logging-python
   ```

2. Install the package in editable mode with development dependencies:

   ```bash
   pip install -e ".[dev]"
   ```

3. Install pre-commit hooks:

   ```bash
   pre-commit install
   ```

4. Verify everything works:

   ```bash
   make check-all
   ```

## Project Structure

```
azure-functions-logging/
+-- src/azure_functions_logging/   # Library source code
|   +-- __init__.py                # Public API (setup_logging, get_logger, inject_context)
|   +-- _setup.py                  # Logging system configuration
|   +-- _logger.py                 # FunctionLogger implementation
|   +-- _context.py                # contextvars and ContextFilter
|   +-- _json_formatter.py         # JsonFormatter (NDJSON output)
|   +-- _formatter.py              # ColorFormatter (terminal output)
|   +-- _host_config.py            # host.json conflict detection
|   +-- py.typed                   # PEP 561 type checking marker
+-- tests/                         # Test suite (pytest)
|   +-- test_context.py          # Context injection tests
|   +-- test_formatter.py        # ColorFormatter tests
|   +-- test_host_config.py      # host.json conflict detection tests
|   +-- test_integration.py      # End-to-end integration tests
|   +-- test_json_formatter.py   # JsonFormatter tests
|   +-- test_logger.py           # FunctionLogger wrapper tests
|   +-- test_setup.py            # Logging setup tests
+-- docs/                          # Documentation (MkDocs)
+-- pyproject.toml                 # Build configuration (hatch)
+-- Makefile                       # Development task automation
+-- mkdocs.yml                     # Documentation site config
```

## Development Commands

All development tasks are automated via `Makefile` targets:

| Command | Description | Tools Used |
| ------- | ----------- | ---------- |
| `make format` | Auto-format code | ruff |
| `make style` | Lint for code quality issues | ruff |
| `make typecheck` | Static type checking | mypy (strict) |
| `make lint` | Run both `style` and `typecheck` | ruff, mypy |
| `make test` | Run test suite | pytest |
| `make cov` | Run tests with coverage report | pytest-cov |
| `make security` | Security vulnerability scan | bandit |
| `make check-all` | Run all checks (full local gate) | All of the above |
| `make doctor` | Check that Hatch, `python3` and `git` are present (exits non-zero if one is missing); `func` and `azurite` are reported as optional | shell |

### Running Individual Commands

```bash
make format      # Fix formatting issues
make style       # Check for lint violations
make typecheck   # Check types
make test        # Run all tests
make cov         # Run tests with coverage
make security    # Run security scan
make check-all   # Run everything
```

## Environment Management

### Using pip (simple)

```bash
pip install -e ".[dev]"
```

### Using Hatch (recommended)

The project uses [Hatch](https://hatch.pypa.io/) as its build system and environment manager. Hatch handles virtual environments and dependency isolation automatically:

```bash
hatch run test           # Run tests in managed environment
hatch run lint:all       # Run all linting checks
hatch run cov            # Run tests with coverage
```

Hatch creates isolated environments for each task, ensuring clean dependency resolution.

`make install` creates `.venv` with `uv venv` only while it is missing and installs Hatch with
`uv pip` only while `.venv/bin/hatch` is missing or not an executable file, so a checkout that is
already bootstrapped needs no uv; it fails with a message when uv is needed but absent. uv does not
add pip to `.venv`, does not download an interpreter and is never upgraded by a target. `PYTHON`
selects the interpreter that creates `.venv` (default `python3`, for example
`make install PYTHON=python3.12`); it must already be installed. Hatch's own development
environment stays on Python 3.11, separate from `.venv`, and Hatch installs its dependencies with uv
(`installer = "uv"` on the default environment; Hatch, Hatchling and the Make commands are
unchanged). The uv-created Hatch environment contains no pip, so use `uv pip install --python ...`
rather than `hatch run pip` inside it.

The Makefile needs a POSIX `make` and shell: use Linux, macOS or WSL 2. On native Windows
PowerShell, create `.venv` with uv and run the Hatch scripts directly (see
[CONTRIBUTING](https://github.com/yeongseon/azure-functions-logging-python/blob/main/CONTRIBUTING.md#local-development-quickstart));
that route has not been run end to end, and make-only targets such as `make security` need WSL 2.

## Making Changes

### Workflow

1. Create a feature branch:

   ```bash
   git checkout -b feat/my-feature
   ```

2. Make changes in `src/azure_functions_logging/`

3. Add or update tests in `tests/`

4. Run checks:

   ```bash
   make check-all
   ```

5. Commit using conventional commit format:

   ```bash
   git commit -m "feat: add new feature"
   ```

### Module Conventions

- Private modules use underscore prefix: `_setup.py`, `_logger.py`, `_context.py`
- Public API is exported from `__init__.py`
- Each module has a single responsibility
- All public functions have complete type annotations

### Adding a New Feature

1. Implement the feature in the appropriate module (or create a new private module)
2. Export any public API from `__init__.py` and add to `__all__`
3. Write tests covering the new functionality
4. Update the API reference in `docs/api.md`
5. Update the usage guide in `docs/usage.md` if the feature is user-facing

### Fixing a Bug

1. Write a failing test that reproduces the bug
2. Fix the bug in the source code
3. Verify the test passes
4. Update documentation if the fix changes behavior

## Testing

See the [Testing](testing.md) guide for detailed information on the test suite.

Quick reference:

```bash
make test          # Run all tests
make cov           # Run with coverage report
pytest tests/test_formatter.py   # Run specific test file
pytest -k "test_json"            # Run tests matching pattern
```

## Type Checking

The project uses mypy in strict mode. All code must pass type checking:

```bash
make typecheck
```

Key rules:

- All function parameters and return types must be annotated
- No `Any` types except where required for compatibility
- No `# type: ignore` without a comment explaining why
- `py.typed` marker is included for PEP 561 compliance

## Code Formatting

Code is auto-formatted with ruff:

```bash
make format
```

This is non-destructive -- run it frequently during development. The pre-commit hook runs formatting automatically before each commit.

## Security Scanning

The project uses bandit for security analysis:

```bash
make security
```

Bandit checks for common security issues in Python code (hardcoded passwords, SQL injection, unsafe deserialization, etc.).

`make security` scans `src`, `examples`, `scripts`, `tools` and `benchmarks` and writes Bandit's JSON report to `test-results/bandit.json`. Bandit exits 0 for an empty or missing path and for a file it cannot parse, so `tools/check_bandit_report.py` then fails the target when no code was analysed, a file was skipped, a Python file in scope was left unscanned, or any finding remains. Suppress a reviewed false positive inline with `# nosec Bxxx - <reason>`, naming the test ID and the reason.

## Pre-commit Hooks

Pre-commit hooks run automatically before each commit:

```bash
pre-commit install    # Install hooks (one-time setup)
pre-commit run --all  # Run hooks on all files manually
```

The hooks check formatting, linting, and type safety. If a hook fails, the commit is rejected until the issue is fixed.

## CI Pipeline

CI runs on every push and pull request via GitHub Actions. The pipeline:

1. Runs `make check-all` (format, lint, typecheck, security, tests)
2. Tests across the Python version matrix: 3.11, 3.12, 3.13, 3.14
3. Generates coverage report
4. Uploads coverage to Codecov

Pull requests must pass all CI checks before merging.

## Building and Publishing

Build the package:

```bash
hatch build
```

The output goes to `dist/`. Publishing to PyPI is handled by the release workflow (triggered by version tags).
