---
description: Add invocation-aware fields, scoped context, and structured JSON to standard Python logging in Azure Functions without configuring an exporter.
---

# Azure Functions Logging

**Invocation-aware, structured, vendor-neutral logging for Azure Functions Python.**

Keep stdlib `logging`. Add invocation fields and scoped context, emit structured
JSON, and choose your downstream pipeline. No exporter, ingestion service or
recording spans are supplied by this package.

[Run the Quickstart](getting-started.md){ .md-button .md-button--primary }

## Five-Second Start

Install with Python 3.11–3.14:

```bash
python -m pip install azure-functions-logging
```

Save as `first_log.py` and run `python first_log.py` outside Core Tools
(verified on published PyPI **0.16.0**, Python 3.11):

```python
from types import SimpleNamespace

from azure_functions_logging import get_logger, logging_context, setup_logging

setup_logging(format="json")
logger = get_logger("orders")
context = SimpleNamespace(invocation_id="demo-invocation", function_name="orders")

with logging_context(context):
    logger.info("Order accepted", order_id="demo-order")
```

Captured stderr from the offline run, with `WEBSITE_INSTANCE_ID=demo-worker`
and `FUNCTIONS_WORKER_RUNTIME` unset (one JSON object per line):

```json
{"timestamp": "2026-12-10T14:48:00.207445+00:00", "level": "INFO", "logger": "orders", "message": "Order accepted", "invocation_id": "demo-invocation", "function_name": "orders", "trace_id": null, "span_id": null, "cold_start": true, "host_instance_id": "demo-worker", "exception": null, "extra": {"order_id": "demo-order"}}
```

Timestamp and worker ID vary. This synthetic context proves local formatting,
not Azure delivery. The [Quickstart](getting-started.md) adds the real Function
App handler and explains local versus host setup.

## Core Features

| What you need | Start here |
| --- | --- |
| Your first invocation-aware JSON log | [Quickstart](getting-started.md) |
| Understand enrichment and cleanup | [Architecture](architecture.md) · [Platform correlation](https://yeongseon.dev/azure-functions-python/platform/how-correlation-works/) · [Package usage](how-correlation-works.md) |
| Choose native Functions, SDK or Collector delivery | [OpenTelemetry comparison](opentelemetry.md) |
| Reduce sensitive data and noisy output | [Security](security.md) · [Configuration](configuration.md) |
| Look up a signature or diagnose a failure | [API reference](api.md) · [Troubleshooting](troubleshooting.md) |

## Environment-Aware Behavior

- **Standalone:** configures the target logger; creates a stream handler only if
  none exists. Use `format="json"` for machine-readable local output.
- **Functions/Core Tools:** enriches existing root handlers, preserves root level
  and adds no handlers. JSON on non-OTel handlers requires `functions_formatter`.
- **Native OTel handler:** translates records through the caller/platform SDK;
  JSON formatting is a separate path, not a prerequisite for native OTel attributes.

See the [shared pipeline diagram](architecture.md#request-flow-and-runtime-relationship)
and [integration boundaries](opentelemetry.md). Application Insights is optional;
backend parsing, delivery, authentication and retention are outside this library.

## Recommended Defaults

Start with `setup_logging`, `get_logger` and `logging_context`. Defer record
factories, manual tokens and custom handler transformations until you need them.
Never log raw request data or credentials; redaction is opt-in and not blanket PII detection.

The source can be ahead of PyPI. Check the
[availability table](installation.md#published-api-availability) before copying
advanced APIs; `bind_context` and the semantic JSON profile are absent from 0.16.0.

## Documentation Map

Getting Started is for installation and a first run. Guides explain configuration,
architecture and integrations. Examples are grouped by purpose without changing
their URLs. Reference & Help holds APIs and incident guidance. Contributor and
maintainer policies are separate from onboarding.

<!-- Stable old landing anchors; detail lives in the linked guides. -->
<a id="why-teams-use-it"></a><a id="what-gets-logged"></a>
<a id="azure-handler-example"></a><a id="design-goals"></a><a id="next-actions"></a>

Earlier landing sections now live in [Quickstart](getting-started.md),
[architecture](architecture.md), and [usage](usage.md).
