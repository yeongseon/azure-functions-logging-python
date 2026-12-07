# Azure Functions Logging

**Invocation-aware, structured, vendor-neutral logging for Azure Functions Python.**

[![PyPI](https://img.shields.io/pypi/v/azure-functions-logging.svg)](https://pypi.org/project/azure-functions-logging/)
[![CI](https://github.com/yeongseon/azure-functions-logging-python/actions/workflows/ci-test.yml/badge.svg)](https://github.com/yeongseon/azure-functions-logging-python/actions/workflows/ci-test.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

[Quickstart](https://yeongseon.dev/azure-functions-python/logging/getting-started/) ·
[Documentation](https://yeongseon.dev/azure-functions-python/logging/) ·
[API reference](https://yeongseon.dev/azure-functions-python/logging/api/)

Read this in: [한국어](README.ko.md) | [日本語](README.ja.md) | [简体中文](README.zh-CN.md)

Keep Python's standard `logging`. Add invocation metadata, scoped context and JSON
formatting; choose your own downstream pipeline. Application Insights is one
possible destination, **not a dependency or the definition of this library**.
The package supplies no exporter, ingestion service, Collector, or span recording.

<a id="project-status"></a>
**Status: active, pre-1.0.** Python 3.11–3.14; Azure Functions Python **v2 programming
model**. Minor versions may contain documented breaking changes. On 7 December
2026, public PyPI metadata listed **0.16.0** (uploaded 1 November), while GitHub
listed v0.17.0. The output below is a historical, pinned PyPI **0.13.4**
reproduction on Python 3.11, not a claim that 0.13.4 is the latest release.
Do not treat a GitHub tag or source API reference as proof of PyPI availability.
See [compatibility](https://yeongseon.dev/azure-functions-python/logging/sdk-compatibility/).

## Installation

```bash
python -m pip install azure-functions-logging
```

For a reproducible run of the example: `python -m pip install azure-functions-logging==0.13.4`.
`azure-functions>=1.21.0` is a required dependency. The optional `[otel]` extra
adds the OTel API for correlation, **not an SDK or exporter**.

## Quick Start

Save as `first_log.py` and run `python first_log.py` in a fresh local environment
(outside Core Tools). No Azure subscription or service call is needed:

```python
from types import SimpleNamespace

from azure_functions_logging import get_logger, logging_context, setup_logging

setup_logging(format="json")
logger = get_logger("orders")
context = SimpleNamespace(invocation_id="demo-invocation", function_name="orders")

with logging_context(context):
    logger.info("Order accepted", order_id="demo-order")
```

Actual stderr captured from the published package, with
`WEBSITE_INSTANCE_ID=demo-worker` and `FUNCTIONS_WORKER_RUNTIME` unset:

```json
{"timestamp": "2026-12-07T09:40:40.273683+00:00", "level": "INFO", "logger": "orders", "message": "Order accepted", "invocation_id": "demo-invocation", "function_name": "orders", "trace_id": null, "span_id": null, "cold_start": true, "host_instance_id": "demo-worker", "exception": null, "extra": {"order_id": "demo-order"}}
```

Your timestamp and worker identifier will differ. This is an offline synthetic
context, **not evidence of Azure ingestion**. JSON is one object per line; it is
not automatically OTLP. Trace IDs are absent because no trace header was supplied.

### In a Function App

Use the real `context: func.Context` supplied to your handler in place of the
synthetic object. The [Quickstart](https://yeongseon.dev/azure-functions-python/logging/getting-started/#minimal-azure-functions-example)
shows the complete handler and an offline invocation check.

Under Azure/Core Tools, use `functions_formatter=JsonFormatter()` to format
existing non-OTel host handlers. `format="json"` alone is for standalone setup;
it does not configure host handlers. Setup adds no handlers and leaves the root
level unchanged in Functions mode. Host/worker configuration still governs delivery.

## What it does

| Need | Package role | Read next |
| --- | --- | --- |
| Identify one invocation | Bind `invocation_id` and function metadata for a scope | [Correlation](https://yeongseon.dev/azure-functions-python/logging/how-correlation-works/) |
| Structured event fields | JSON formatting; keyword fields under `extra` | [JSON output](https://yeongseon.dev/azure-functions-python/logging/examples/json_output/) |
| Correlate with a trace | Optional host W3C context activation for existing OTel handlers | [Choose a telemetry path](https://yeongseon.dev/azure-functions-python/logging/opentelemetry/) |
| Limit exposure and noise | Opt-in redaction and rate limiting on the relevant handlers | [Security](https://yeongseon.dev/azure-functions-python/logging/security/) |
| Diagnose missing logs | Warn about relevant `host.json` level conflicts | [Troubleshooting](https://yeongseon.dev/azure-functions-python/logging/troubleshooting/) |

## Invocation context

`logging_context(context)` restores the prior invocation context on exit, including
exceptions and nested scopes. `@with_context` is the handler decorator alternative.
Use one entry pattern; leave manual token injection to advanced integrations
that pair it with restoration.
Context covers records routed through configured enrichment; it is not guaranteed
on arbitrary late-added handlers or background work.

`cold_start` means the first instrumented context entry in this Python process,
not platform startup latency. Invocation IDs and W3C trace IDs have different
owners; neither promises equality with a backend's ingestion identifiers.
Async/thread and factory details belong in the
[architecture guide](https://yeongseon.dev/azure-functions-python/logging/architecture/).

## OpenTelemetry trace correlation

Stdlib logging creates records; the Python Worker executes your code; the
Functions Host manages triggers and platform telemetry. An OTel SDK translates
and exports telemetry if configured by you or the platform. An optional OTel
Collector receives/processes/routes it. Azure Monitor is Microsoft's monitoring
platform; Application Insights is its application monitoring experience. External
backends are alternative destinations, not bundled integrations.

This package enriches application records **before those pipelines**. It creates
no recording spans and exports nothing. Configure one intentional delivery path
per signal/destination to avoid duplicate host, console and SDK exports. See the
[comparison and verification boundaries](https://yeongseon.dev/azure-functions-python/logging/opentelemetry/).

## Noise control & PII redaction

Redaction is **off by default**. Do not log request bodies, authorization headers,
tokens, personal information or sensitive bound context. `RedactionFilter` is
available in 0.13.4; keys/patterns must match the data and filters must cover each
output handler. Sampling drops records; it is not a privacy control or trace sampling.

**Published API boundary:** the 0.16.0 wheel exports
`configure_secure_redaction()`, `attach_secure_redaction()` and `IsolatedHandler`;
the pinned 0.13.4 wheel does not. `bind_context()` and the semantic JSON `profile`
option are **source-only relative to both checked wheels**. Check your installed
version before copying advanced examples. The
[secure configuration guide](https://yeongseon.dev/azure-functions-python/logging/configuration/#secure-production-configuration)
describes the preset and its limits; it is not blanket PII detection. See the
[installation availability table](https://yeongseon.dev/azure-functions-python/logging/installation/#published-api-availability)
for the public metadata and local index discrepancy.

## When to use

- You need invocation-aware fields and structured application logs while keeping stdlib logging.
- You need scoped metadata or optional correlation with an existing telemetry pipeline.
- You want local JSON without installing an exporter or choosing a vendor.

## What this package does not do

Use native Functions logging alone if it already supplies the fields and
correlation you need. Use a configured SDK/platform exporter for transport,
authentication, retry and ingestion; use instrumentation for traces/metrics.
This library does not replace any of those or certify arbitrary third-party backends.

## Documentation

- [Quickstart](https://yeongseon.dev/azure-functions-python/logging/getting-started/)
- [Architecture and context lifecycle](https://yeongseon.dev/azure-functions-python/logging/architecture/)
- [Configuration](https://yeongseon.dev/azure-functions-python/logging/configuration/)
- [API reference](https://yeongseon.dev/azure-functions-python/logging/api/)
- [Troubleshooting](https://yeongseon.dev/azure-functions-python/logging/troubleshooting/)

## Ecosystem

Part of the Azure Functions Python DX Toolkit. Related independent packages:
[OpenAPI](https://github.com/yeongseon/azure-functions-openapi-python),
[validation](https://github.com/yeongseon/azure-functions-validation-python),
[doctor](https://github.com/yeongseon/azure-functions-doctor-python), and the
[cookbook](https://github.com/yeongseon/azure-functions-cookbook-python).

## For AI Coding Assistants

Use public imports and check the installed version, not just `main`.
[llms.txt](llms.txt) and [llms-full.txt](llms-full.txt) describe the source API.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for setup, issue coordination and reserved
outside-contributor work. Translated READMEs are best-effort; English is canonical.

## Disclaimer

Independent community project; not affiliated with, endorsed by, or maintained
by Microsoft. Azure and Azure Functions are Microsoft trademarks.

## License

[MIT](LICENSE)

<!-- Compatibility anchors for sections now maintained in the documentation site. -->
<a id="why-this-exists"></a><a id="pipeline-at-a-glance"></a><a id="before--after"></a>
<a id="application-insights--before--after"></a><a id="query-in-application-insights"></a>
<a id="when-json-remains-in-the-message-column"></a><a id="when-json-fields-are-parsed-into-customdimensions"></a>
<a id="choosing-this-library-or-azure-monitor-opentelemetry"></a><a id="when-invocation-trace-activation-is-needed"></a>
<a id="verify-locally-and-on-azure"></a><a id="local"></a><a id="azure"></a>
<a id="core-capabilities"></a><a id="background-thread-context-propagation"></a>
<a id="structured-json-output"></a><a id="hostjson-conflict-detection"></a>
<a id="handler-local-transformations"></a><a id="context-binding"></a>
<a id="global-logrecordfactory-opt-in"></a><a id="local-vs-cloud"></a><a id="common-symptoms--fixes"></a>

Older deep links: [pipeline](https://yeongseon.dev/azure-functions-python/logging/architecture/),
[Azure query evidence](https://yeongseon.dev/azure-functions-python/logging/opentelemetry/#verified-in-azure-application-insights),
[advanced usage](https://yeongseon.dev/azure-functions-python/logging/usage/),
[symptom → fix](https://yeongseon.dev/azure-functions-python/logging/troubleshooting/).
