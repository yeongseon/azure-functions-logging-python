# Quickstart

Emit a structured invocation log locally, then use the same context pattern in a
Function App. No subscription, Collector or exporter is required for the local run.

## Prerequisites

Python **3.11–3.14** and a fresh virtual environment. The example was run on Python
3.11 with the **published PyPI 0.13.4** wheel on 7 December 2026, outside the checkout.
This is a historical reproduction baseline: public PyPI metadata lists 0.16.0,
not 0.13.4, as latest on that date; GitHub lists v0.17.0. See the
[availability table](installation.md#published-api-availability) before copying
advanced APIs or diagnosing an index that still returns 0.13.4.

## Install the Package

```bash
python -m venv .venv
. .venv/bin/activate
python -m pip install azure-functions-logging==0.13.4
```

On Windows, activate with `.venv\Scripts\Activate.ps1` in PowerShell instead.
The pinned command reproduces this run; review the PyPI release history before upgrading.

## Test Locally in a Script

Save as `first_log.py`:

```python
from types import SimpleNamespace

from azure_functions_logging import get_logger, logging_context, setup_logging

setup_logging(format="json")
logger = get_logger("orders")
context = SimpleNamespace(invocation_id="demo-invocation", function_name="orders")

with logging_context(context):
    logger.info("Order accepted", order_id="demo-order")
```

Run outside Azure Functions Core Tools:

```bash
python first_log.py
```

## Expected Local Output

Actual stderr from the run, with `WEBSITE_INSTANCE_ID=demo-worker` and
`FUNCTIONS_WORKER_RUNTIME` unset (the JSON is one line):

```json
{"timestamp": "2026-12-07T09:40:40.273683+00:00", "level": "INFO", "logger": "orders", "message": "Order accepted", "invocation_id": "demo-invocation", "function_name": "orders", "trace_id": null, "span_id": null, "cold_start": true, "host_instance_id": "demo-worker", "exception": null, "extra": {"order_id": "demo-order"}}
```

Timestamp and worker ID vary. The synthetic context proves local enrichment and
formatting, not host delivery or backend ingestion. No trace header was supplied,
so `trace_id` and `span_id` are `null`. Your business fields are under `extra`.

## Minimal Azure Functions Example

In `function_app.py`, accept the real context from the Python Worker:

```python
import azure.functions as func

from azure_functions_logging import JsonFormatter, get_logger, logging_context, setup_logging

setup_logging(functions_formatter=JsonFormatter())
logger = get_logger(__name__)
app = func.FunctionApp()


@app.route(route="hello")
def hello(req: func.HttpRequest, context: func.Context) -> func.HttpResponse:
    with logging_context(context):
        logger.info("Request received", route="hello")
        return func.HttpResponse("OK")
```

This handler was invoked offline against the published package with a synthetic
`HttpRequest` and context; the response body was `OK`. That check did **not** boot
a Functions host, deploy to Azure or verify telemetry ingestion.

`logging_context` restores prior invocation fields even if the body raises.
`@with_context` is an alternative when you want to wrap the whole handler.
Keep advanced token, nested, async and thread details in the
[context lifecycle](architecture.md#context-propagation-model), not startup code.

## Test Locally in Azure Functions Core Tools

Core Tools and Azure set `FUNCTIONS_WORKER_RUNTIME`. In that mode setup adds no
handlers and does not change the root level. `functions_formatter=JsonFormatter()`
formats existing non-OTel handlers; `format="json"` alone does not. Your
`host.json`, worker and selected export path still control what reaches a backend.
See [deployment](deployment.md) before running a host; no live host is claimed above.

## Common First Mistakes

- Expecting a JSON formatter to install an OTLP exporter or change backend schemas.
- Expecting invocation fields outside the scope or on unconfigured handlers.
- Logging raw request bodies/headers or secrets in messages, context or `extra`.
- Installing a second SDK/exporter without checking the host's existing path.
- Assuming all source APIs are in every wheel: the 0.16.0 wheel includes
  `configure_secure_redaction`, `attach_secure_redaction` and `IsolatedHandler`,
  but the pinned 0.13.4 wheel does not. `bind_context` and
  `JsonFormatter(profile=...)` are absent in both checked wheels.

## Next Steps

- [OpenTelemetry comparison](opentelemetry.md): choose native host, SDK or Collector paths.
- [Security](security.md): opt-in redaction, data minimization and handler coverage.
- [Configuration](configuration.md): formatter, level and late-handler behavior.
- [API Reference](api.md): source signatures, with publication caveats.
- [Troubleshooting](troubleshooting.md): missing, duplicate or uncorrelated records.

<!-- Preserve previous Quickstart heading anchors. -->
<a id="what-you-will-build"></a><a id="five-second-setup"></a>
<a id="which-context-api-do-i-use"></a><a id="quick-checklist"></a>

For those earlier sections, start with the local script above and the linked
configuration/context guides; no low-level token setup is needed for a first log.
