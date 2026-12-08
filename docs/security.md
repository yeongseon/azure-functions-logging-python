# Security

This document covers the security policy, threat model, and vulnerability reporting process for `azure-functions-logging`.

## Reporting Vulnerabilities

If you discover a security vulnerability, please report it responsibly.

### Preferred Method

Use GitHub's private vulnerability reporting feature:

[Report a vulnerability](https://github.com/yeongseon/azure-functions-logging-python/security/advisories/new)

### Alternative Method

Email the maintainer: `yeongseon.choe@gmail.com`

### What to Include

- A clear description of the vulnerability
- Steps to reproduce the issue
- Assessment of potential impact
- Suggested fix or mitigation, if available

### Do Not

- Open a public GitHub issue with vulnerability details
- Share vulnerability details publicly before a fix is released
- Exploit the vulnerability against production systems

## Response Timeline

- **Initial response**: Within 48 hours of receiving your report
- **Status update**: Within 7 days
- **Ongoing updates**: Until a fix or resolution is implemented

## Supported Versions

| Version | Supported |
| ------- | --------- |
| Latest published release | Yes |
| Older releases | No |

Security fixes are applied to the latest release only. Users should upgrade to the latest version.

## Threat Model

`azure-functions-logging` runs in the **Python Worker/application process**, not
the separate Functions Host. Downstream handlers, SDKs, host pipelines and
Collectors have their own security boundaries.

### File System Access

**What the library reads**:

- `host.json` -- to detect log level conflicts (read-only, catches all I/O errors)
- No other files are read at runtime

**What the library writes**:

- Log output to `stdout`/`stderr` via Python's standard logging handlers
- No files are written

### Network Access

The library makes **no network calls**. All functionality is local to the process.

### Data Handling

The library processes log messages that may contain sensitive data (request parameters, user IDs, etc.). It does not:

- Store log messages beyond the standard logging handler output
- Send log data to external services
- Cache or persist any data
- Redact anything by default (opt-in redaction filters can modify records)

Log output goes to the standard Python logging handlers, which in Azure Functions are captured by the Functions host. Data handling beyond that point is the responsibility of the Azure Functions runtime and any configured log sinks.

### Context Fields

`inject_context()` extracts the following fields from the Azure Functions context object:

- `invocation_id` -- Azure-generated UUID for the invocation
- `function_name` -- name of the Azure Function
- `trace_id` -- distributed tracing identifier (from the W3C `traceparent` header)
- `span_id` -- parent span identifier (from the W3C `traceparent` header)

Additionally, `host_instance_id` is resolved separately by the formatter/filter (not from the context object) and attached to log records.

These fields are included in output and can reveal execution topology or link
activity. Treat identifiers and user-added context according to your access,
retention and privacy policies; do not assume correlation IDs are non-sensitive.

### Data minimization and output coverage

- Allowlist business fields. Never bind raw requests, credentials, personal data or
  authorization headers to invocation context or long-lived bound loggers.
- Redaction is **off by default**. Key matching cannot detect arbitrary secrets in
  messages; patterns have false positives/negatives. Validate every outgoing path.
- `extra` serialization is not sanitization: supported objects can expose values
  through their representation. Prefer small JSON-native scalars; do not pass
  request/client objects and rely on fallback serialization to protect them.
- Sampling deliberately drops events. It is neither redaction nor a guarantee
  that sensitive events will be dropped; avoid sampling mandatory audit streams.
- Third-party loggers may emit sensitive HTTP data or use independent handlers.
  Configure their levels and inspect each output; a root-logger filter alone does
  not sanitize propagated child records. Do not enable HTTP debug logging casually.
- A Collector-side sanitizer cannot undo a secret already emitted from the worker.
  Redact before export and apply downstream access/retention controls as well.

The `configure_secure_redaction()` / `attach_secure_redaction()` preset APIs are
available in PyPI **0.16.0**, but not the historical **0.13.4** reproduction
baseline (checked 7 December 2026). The older wheel has `RedactionFilter` instead. Follow the
[configuration publication warning](configuration.md#secure-production-configuration)
and verify the installed version before using source examples. This page does
not add a combined sampling/redaction recipe or change contributor-reserved examples.

### Dependencies

This package declares one required runtime dependency, `azure-functions>=1.21.0` (added
deliberately in #528 to align the toolkit floor), and otherwise uses only the Python standard
library (`logging`, `json`, `contextvars`, `os`). OpenTelemetry trace correlation is an optional
`[otel]` extra, imported only when `activate_trace_context=True` is used.

Development dependencies (not installed at runtime):

| Package | Purpose |
| ------- | ------- |
| pytest | Test runner |
| mypy | Type checking |
| ruff | Code formatting + linting |
| bandit | Security scanning |

### Supply Chain

- The package is published to PyPI with version pinning
- CI runs `bandit` security scanning on every pull request
- Type checking via `mypy` in strict mode helps prevent type-related vulnerabilities
- Pre-commit hooks enforce code quality checks before every commit

## Best Practices

### For users of this library

- **Log sanitization**: Do not log sensitive data (passwords, API keys, tokens) directly. Redaction filters are opt-in; by default nothing is masked.
- **host.json**: Configure `host.json` log levels appropriately for your environment. The library warns about conflicts but cannot override Azure's host-level configuration.
- **Version pinning**: Pin the package version in your `requirements.txt` or `pyproject.toml` to avoid unexpected behavior from new releases.
- **Context data**: Be aware that `inject_context()` fields (invocation_id, function_name, trace_id, span_id) plus the separately-resolved host_instance_id are included in log output. Configure log sinks and retention policies accordingly.

### Try opt-in secure logging locally

**Source-only example relative to PyPI 0.13.4.** This uses the newer preset;
the published-package [Quickstart](getting-started.md) does not depend on it.

[`examples/secure_logging.py`](https://github.com/yeongseon/azure-functions-logging-python/blob/main/examples/secure_logging.py)
is a standalone, offline script that enables `configure_secure_redaction()` after
`setup_logging()` and logs obviously fake values (`canary-*`). It shows that values of
sensitive keys (`token`, `password`, `api_key`) and an `api_key=...` pattern inside a
message are masked, while deliberately non-sensitive fields (`order_id`, `tenant_id`,
`status`) stay visible. It does not claim blanket detection: a secret in free text with
no recognizable key or shape is not masked, and ordinary `setup_logging()` without the
opt-in leaves values unchanged. Run it and its tests with:

```bash
pip install -e .
python examples/secure_logging.py
python -m pytest tests/test_examples.py -k TestSecureLogging --no-cov
```

See [secure production configuration](configuration.md#secure-production-configuration)
for ordering and limits.

### For contributors

- Do not add new runtime dependencies beyond the established `azure-functions` floor without a
  deliberate, documented decision
- Do not add network calls to the library
- Do not store or cache log data
- Run `make security` (bandit) before submitting pull requests
- Follow the principle of least privilege in all file and resource access
- Validate and sanitize any input from external sources (host.json content)

## Python Version Policy

`azure-functions-logging` requires Python >= 3.11. This ensures:

- Active CPython support with security patches
- `contextvars` support for async-safe context propagation
- Type annotation features (`str | None` union syntax)
- Modern standard-library and typing support (Python 3.11+)

Older Python versions are not supported and may contain known vulnerabilities.

## License

MIT License. See the [LICENSE](https://github.com/yeongseon/azure-functions-logging-python/blob/main/LICENSE) file for details.
