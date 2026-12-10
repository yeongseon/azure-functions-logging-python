# Troubleshooting

This guide covers the most common production and local issues when integrating `azure-functions-logging`.

## Logs Not Showing in Azure

### Symptoms

- Handler code runs, but expected logs are missing.
- Only warnings/errors appear, while info/debug do not.

### Root Cause

`host.json` log level policy is more restrictive than application intent.

### Checks

Inspect host configuration:

```json
{
  "logging": {
    "logLevel": {
      "default": "Warning"
    }
  }
}
```

If app setup is `INFO`, `Warning` host policy suppresses info events.

### Resolution

Adjust host defaults or function-specific overrides:

```json
{
  "logging": {
    "logLevel": {
      "default": "Information",
      "Function.MyFunction": "Information"
    }
  }
}
```

!!! warning
    In Azure-hosted execution, host policy is authoritative for emitted levels.

## Duplicate Log Lines

### Symptoms

- Every log appears twice or more.

### Root Cause

Multiple handlers are attached along logger hierarchy.

Typical causes:

- Existing logging setup plus package setup both attach handlers.
- Multiple frameworks configure root independently.
- `logging.basicConfig()` used alongside custom setup.

### Resolution

- Pick one owner for handler configuration.
- Call `setup_logging()` once in startup path.
- Remove duplicate root handlers in your app configuration.

## host.json Conflict Warning Appears

### Meaning

The library detected host policy that can suppress lower log levels than your configured level.

### Action

- Review `host.json` log level defaults.
- Review `AzureFunctionsJobHost__logging__logLevel__...` app settings that
  override `host.json` in Azure.
- Align defaults with operational visibility needs.
- Keep stricter per-category levels only where justified.
- In `telemetryMode: OpenTelemetry`, host filters govern host-process logs only; Python worker
  logs streamed directly (`PYTHON_ENABLE_OPENTELEMETRY` or
  `PYTHON_APPLICATIONINSIGHTS_ENABLE_TELEMETRY` enabled) are filtered by OpenTelemetry
  settings. See [behavior by telemetry mode](configuration.md#behavior-by-telemetry-mode).

This warning is informational but usually points to real missing telemetry.

### Worked example (offline)

The setup below runs in Azure/Core Tools mode (`FUNCTIONS_WORKER_RUNTIME` set) with this
`host.json`:

<!-- host-json-fixture: conflicting.json -->
```json
{
  "version": "2.0",
  "logging": {
    "logLevel": {
      "default": "Warning"
    }
  }
}
```

`setup_logging(level=logging.INFO)` then emits this `UserWarning` once at startup:

```text
host configuration logLevel for default is set to 'Warning' which is more restrictive than the configured level 'INFO'. Logs below 'Warning' will be suppressed by the Azure Functions host.
```

Safe minimal fix: raise the host default to the level you need, or override it with an
app setting (`AzureFunctionsJobHost__logging__logLevel__default=Information`) without
touching the file. The corrected `host.json` is silent:

<!-- host-json-fixture: corrected.json -->
```json
{
  "version": "2.0",
  "logging": {
    "logLevel": {
      "default": "Information"
    }
  }
}
```

Opening only one function (`"Function.OrdersHttp": "Information"` beside
`"default": "Warning"`) does not silence this warning: the strict default is still
more restrictive than your configured level, which is what the warning reports.

The library only detects and warns. It does not edit `host.json`, does not override
host-level filters and does not correct anything automatically; the Azure Functions
host remains authoritative for what is emitted in Azure. The scenarios above are
reproduced by `tests/test_host_json_remediation.py` using the synthetic fixtures in
`tests/data/host_json/`, with no Azure resources or credentials.

## Cold Start Not Detected

### Symptoms

- `cold_start` always `False`.
- `cold_start` always `None`.

### Root Causes

- Neither `with logging_context(context):` nor `@with_context` is applied to the handler.
- Context injection occurs after first log event.
- Warm worker process already handled previous invocation.

### Resolution

Scope every handler with `logging_context(context)`:

```python
def main(req, context):
    with logging_context(context):
        logger.info("invocation started")
```

To observe cold start locally:

1. Restart local host.
2. Send first request.
3. Check first event for `cold_start=true`.

## JSON Format Issues

### Symptoms

- Downstream parser fails to parse events.
- Missing custom fields in JSON output.

### Root Causes

- Log sink expects multiline JSON instead of NDJSON.
- Custom fields passed incorrectly.
- Non-JSON preprocessing modifies log lines.

### Resolution

- Ensure one JSON object per line is accepted.
- Pass extra fields via keyword args in logger calls.
- Avoid shell transformations that corrupt line boundaries.

Correct pattern:

```python
logger.info("order accepted", order_id="o-123", tenant_id="t-1")
```

## Color Output Looks Wrong

### Symptoms

- ANSI escape sequences appear literally.
- Colors not rendered in terminal.

### Root Cause

Terminal or sink does not render ANSI color codes.

### Resolution

Use JSON mode in non-interactive or pipeline environments:

```python
setup_logging(format="json")
```

Keep color mode for local interactive terminal sessions.

## setup_logging Has No Effect

### Symptoms

- Later `setup_logging(...)` calls do not change behavior.

### Root Cause

Idempotency: first setup call wins.

### Resolution

- Ensure desired setup call executes first.
- Consolidate startup configuration in one module.
- See [Repeated Setup Without Duplicates](examples/repeated_setup.md) for a runnable demonstration of what a repeat call does and does not change.

## Invocation Fields Are Missing

### Symptoms

- `invocation_id`, `function_name`, or `trace_id` is `None`.

### Root Causes

- `logging_context(context)` / `@with_context` omitted.
- Context object lacks expected attributes.
- Logging occurs before context injection.

### Resolution

- Inject context at entrypoint before any logs.
- Verify function signature includes `context`.

## Third-Party Logs Too Noisy

### Symptoms

- Dependency logs dominate output and hide app events.

### Resolution

Reduce dependency logger levels:

```python
import logging

logging.getLogger("urllib3").setLevel(logging.WARNING)
logging.getLogger("azure").setLevel(logging.WARNING)
```

Use `INFO` for application events and `WARNING` for noisy dependencies.

## Bound Context Leaks Across Requests

### Symptoms

- Request identifiers from one invocation appear in another.

### Root Cause

A bound logger with request keys was reused globally.

### Resolution

- Create bound loggers per invocation.
- Do not cache request-scoped bound loggers at module level.

Safe pattern:

```python
request_logger = logger.bind(request_id=current_request_id)
request_logger.info("request started")
```

## Azure vs Local Behavior Confusion

### Clarification

Local standalone setup may add handlers and formatter directly.
Azure/Core Tools setup installs filter-only behavior to avoid duplicate host output.

This difference is intentional and expected.

## PII Appears in Application Insights Attributes (OpenTelemetry mode)

### Symptoms

You attached `RedactionFilter` (or `SamplingFilter`), yet sensitive values still
appear as log **attributes** in Application Insights when using
`azure-monitor-opentelemetry` / `configure_azure_monitor()`.

### Root Cause

In OpenTelemetry mode the OTel `LoggingHandler` is added to the root logger by
`configure_azure_monitor()`. `setup_logging()` only decorates handlers that
already exist when it runs, so if you call `setup_logging()` **before**
`configure_azure_monitor()`, the OTel handler never receives your filters and
the entire `extra` mapping is exported unfiltered.

### Resolution

1. Call `configure_azure_monitor()` **before** `setup_logging()` so the OTel
   handler is present when filters are attached.
2. Attach `RedactionFilter` to the OTel handler explicitly:

   ```python
   import logging

   from azure.monitor.opentelemetry import configure_azure_monitor
   from azure_functions_logging import RedactionFilter, setup_logging

   configure_azure_monitor()          # attaches the OTel LoggingHandler to root
   setup_logging()                    # decorates the now-present handler

   redaction = RedactionFilter()
   for handler in logging.getLogger().handlers:
       handler.addFilter(redaction)   # ensure PII masking on the OTel handler
   ```

3. For handlers attached *after* `setup_logging()`, pass
   `use_record_factory=True` so context is injected at record-creation time,
   and re-attach filters to the late handler.

See [OpenTelemetry correlation](opentelemetry.md) for the full ordering guide.

## OpenTelemetry Appears "Not Installed" After a Broken Upgrade

### Symptoms

Trace-context activation silently no-ops (`trace_id` / `span_id` stay `null`) even
though you installed the `[otel]` extra.

### Root Cause

`azure_functions_logging` gates OTel behavior on an internal `is_available()`
probe that imports `opentelemetry.context` / `opentelemetry.propagate`. That probe
catches **any** import exception and caches the result as "unavailable" for the
rest of the process lifetime. A *partial or broken* OpenTelemetry install (e.g. a
half-finished upgrade, or a version mismatch between `opentelemetry-api` and
`opentelemetry-sdk`) therefore looks identical to "OTel is not installed" — the
activation path is skipped and nothing is raised, by design (context injection
must never crash your app).

### Resolution

1. Verify the import works in isolation:

   ```bash
   python -c "import opentelemetry.context, opentelemetry.propagate; print('ok')"
   ```

   If this raises anything other than `ModuleNotFoundError`, your OTel install is
   broken — reinstall a consistent set of `opentelemetry-*` packages.
2. Restart the worker process after fixing the install: the `is_available()`
   result is cached per process and will not re-probe until restart.

### Note on the OTel test path

The `[otel]` extra pins only `opentelemetry-api>=1.24` (no upper bound). Runtime
code imports **only** the stable public `opentelemetry.context` /
`opentelemetry.propagate` APIs. The test suite (`tests/test_otel_contract.py`)
additionally imports the **private** `opentelemetry.sdk._logs` path, which remains
underscore-private upstream and can break on OTel upgrades. This affects tests
only — it is never imported by shipped runtime code.

## Background-Thread Logs Lose `invocation_id`

### Symptoms

- Records emitted from a `threading.Thread` or `ThreadPoolExecutor` worker have no `invocation_id`, while records on the handler thread do.

### Root Cause

Invocation context is stored in `contextvars`, which do not automatically propagate to threads you spawn inside the handler.

### Resolution

Wrap the callable with `propagate_context()` immediately before submitting the work:

```python
from concurrent.futures import ThreadPoolExecutor
from azure_functions_logging import logging_context, propagate_context

with logging_context(context):
    with ThreadPoolExecutor() as pool:
        pool.submit(propagate_context(do_work, context=context), payload)
```

See [How correlation works: background threads](how-correlation-works.md#4-why-background-threads-lose-the-id).

## `invocation_id` Does Not Match Application Insights `operation_Id`

### Clarification

`invocation_id` is this library's field — present on every record emitted within a bound invocation context (`logging_context()` / `inject_context()`), one per invocation, read from the host's gRPC contract. It can be absent outside that context — for example on records from background threads that did not call `propagate_context()`. `operation_Id` is owned by the host/ingestion pipeline and the W3C trace context. A record can carry an `invocation_id` while `operation_Id` is absent or different; the two identifiers have different owners and are not guaranteed equal.

See [How correlation works: vs Application Insights](https://yeongseon.dev/azure-functions-python/platform/how-correlation-works/#5-relationship-to-application-insights-operation_id).

## A Secret Still Appears in a Log (opt-in secure redaction)

Secure redaction is **opt-in** and **bounded**. This section is a local diagnosis
for "I called `configure_secure_redaction()` and a value is still visible". It does
not reimplement the preset; the contract lives in
[Configuration: secure production configuration](configuration.md#secure-production-configuration),
the OpenTelemetry boundary in [OpenTelemetry correlation](opentelemetry.md), and the
project policy in [SECURITY.md](https://github.com/yeongseon/azure-functions-logging-python/blob/main/SECURITY.md).

### Check in this order

1. **Call order.** `setup_logging()` (and your exporter setup) first, then
   `configure_secure_redaction()`. The preset protects handlers that exist when it runs
   and, at each `logging_context(...)` / `@with_context` entry, handlers registered
   since the previous entry.
2. **Handler ownership.** A handler you or a framework add *after* the preset ran, or
   *during* an invocation, is not protected until the next invocation entry. Protect
   it explicitly with `attach_secure_redaction(handler)` before
   `logger.addHandler(handler)`. The preset never takes ownership of handlers,
   formatters or levels.
3. **Already-emitted records.** Redaction happens as a record is handled. Lines that
   were already written (to stdout, a file or an exporter) before the preset was
   active are not rewritten.
4. **Sink and exporter paths.** Only records that flow through a protected Python
   handler are masked. Output written with `print()`, by the Functions host, by
   another process or by an exporter that bypasses `logging` is outside this library.
   In OpenTelemetry mode the entire `extra` mapping becomes log attributes; see
   [PII appears in Application Insights attributes](#pii-appears-in-application-insights-attributes-opentelemetry-mode)
   and keep that handler protected as well.
5. **Value shape.** Masking is key- and pattern-based (for example a `token` field or
   `password=...` text). A secret placed in free text with no recognizable key or shape
   is **not** detected.

### Local reproduction (dummy values only)

The script below is offline and needs neither Azure nor OpenTelemetry. The two
`canary-*` strings are synthetic markers, not credentials. It is executed by
`tests/test_troubleshooting_secure_recipe.py`, so the documented output stays true.

<!-- secure-troubleshooting-repro:start -->
```python
import io
import logging

from azure_functions_logging import (
    JsonFormatter,
    attach_secure_redaction,
    configure_secure_redaction,
)

CANARY_TOKEN = "canary-token-0000"  # synthetic: never use a real secret
CANARY_FREE_TEXT = "canary-free-text-0000"  # synthetic


def make_logger(name):
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(JsonFormatter())
    logger = logging.getLogger(name)
    logger.handlers.clear()
    logger.propagate = False  # isolate from the root logger
    logger.setLevel(logging.INFO)
    return logger, handler, stream


before, before_handler, before_out = make_logger("troubleshooting.before")
before.addHandler(before_handler)  # exists when the preset runs

configure_secure_redaction()

after, after_handler, after_out = make_logger("troubleshooting.after")
after.addHandler(after_handler)  # registered after the preset ran

fixed, fixed_handler, fixed_out = make_logger("troubleshooting.fixed")
attach_secure_redaction(fixed_handler)  # explicit protection first
fixed.addHandler(fixed_handler)

for logger in (before, after, fixed):
    logger.info("login", extra={"token": CANARY_TOKEN})
before.info("note: %s", CANARY_FREE_TEXT)

print("handler present at preset time :", CANARY_TOKEN not in before_out.getvalue())
print("handler added after the preset :", CANARY_TOKEN not in after_out.getvalue())
print("attach_secure_redaction(handler):", CANARY_TOKEN not in fixed_out.getvalue())
print("free text without a key/pattern :", CANARY_FREE_TEXT not in before_out.getvalue())
```
<!-- secure-troubleshooting-repro:end -->

Expected output (`True` means the canary was **not** found in that handler's output):

```text
handler present at preset time : True
handler added after the preset : False
attach_secure_redaction(handler): True
free text without a key/pattern : False
```

Run it from a checkout with `pip install -e .`, or reproduce the documented result with
`python -m pytest tests/test_troubleshooting_secure_recipe.py`.

### What this shows, and what it does not

- **Masked:** structured fields whose key is sensitive (`token` above) and
  recognizable secret shapes in messages, on handlers the preset covers.
- **Not masked:** the handler added after the preset (row 2) until you call
  `attach_secure_redaction(handler)` or the next invocation entry reconciles it; and
  free text that has no sensitive key or known pattern (row 4).
- **Not guaranteed:** removal of values from records already emitted, output that
  bypasses Python `logging`, host-level or exporter-side telemetry, and arbitrary
  secrets of unknown shape. This recipe is not a blanket no-PII guarantee; avoid
  logging secrets in the first place.

## Fast Diagnostic Checklist

Run through this list during incidents:

1. Confirm `setup_logging()` called exactly once.
2. Confirm the handler body runs inside `with logging_context(context):` (or is decorated with `@with_context`).
3. Confirm output format matches sink expectations.
4. Confirm `host.json` level policy allows required severity.
5. Confirm no duplicate root handlers.
6. Confirm bound loggers are request-scoped.
7. If a secret is still visible with secure redaction enabled, follow [the secure redaction checks](#a-secret-still-appears-in-a-log-opt-in-secure-redaction).

## Need More Help

Use these references for deeper checks:

- [Usage Guide](usage.md)
- [Configuration](configuration.md)
- [FAQ](faq.md)
- [API Reference](api.md)

If behavior still looks wrong, create a minimal reproducible snippet showing setup code, one handler, and one observed log line.
