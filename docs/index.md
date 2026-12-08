# Azure Functions Logging

**Invocation-aware, structured, vendor-neutral logging for Azure Functions Python.**

Keep stdlib `logging`. Add invocation fields and scoped context, emit structured
JSON, and choose your downstream pipeline. No exporter, ingestion service or
recording spans are supplied by this package.

[Run the Quickstart](getting-started.md){ .md-button .md-button--primary }

## Five-Second Start

The smallest standalone setup (run against PyPI **0.13.4**):

```python
from azure_functions_logging import get_logger, setup_logging

setup_logging(format="json")
logger = get_logger("demo")
logger.info("logging initialized")
```

For a real captured JSON line and a synthetic invocation you can run without
Azure, follow the [Quickstart](getting-started.md#expected-local-output).

## Core Features

| What you need | Start here |
| --- | --- |
| Your first invocation-aware JSON log | [Quickstart](getting-started.md) |
| Understand enrichment and cleanup | [Architecture](architecture.md) · [Correlation](how-correlation-works.md) |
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

**Publication boundary (7 December 2026):** public PyPI metadata lists 0.16.0;
GitHub lists v0.17.0. The first-run reproduction is pinned to historical 0.13.4.
Secure-redaction presets and `IsolatedHandler` are available in the 0.16.0 wheel,
not 0.13.4. `bind_context` and the semantic JSON profile remain source-only relative
to both checked wheels. See the [availability table](installation.md#published-api-availability).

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
