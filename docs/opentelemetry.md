# OpenTelemetry trace correlation

<a id="what-this-feature-does-not-do"></a>

**Invocation-aware, structured, vendor-neutral logging for Azure Functions Python.**
This package enriches stdlib log records and can activate an existing host trace
context. It is not an exporter, instrumentation SDK, Collector or ingestion service.
See the shared [architecture diagram](architecture.md#request-flow-and-runtime-relationship)
before choosing how your records leave the worker.

## Choose a delivery path

| Path | Who delivers telemetry? | What this package adds | Verification boundary |
| --- | --- | --- | --- |
| Native Functions logging | Python Worker forwards application logs to the Functions Host | Optional context fields/JSON on existing handlers | No new cloud run in this documentation change |
| Native logging to Application Insights | Host's monitoring integration sends to Azure Monitor | Same enrichment; backend schema mapping remains downstream | Historical portal evidence below, not current-version certification |
| Azure Functions OpenTelemetry | Host OTel configuration plus language-worker configuration | Optional logging enrichment/correlation, not activation of the platform feature | Official configuration reviewed; not deployed here |
| User-configured OTel SDK | Your provider, processors, logging handler and exporter in Python | Fields on records and optional active host context | Existing offline in-memory contract tests, not network delivery |
| Optional OTel Collector | A separate receiver/processor/exporter pipeline after host or SDK | Nothing to install in this package; use your selected OTLP exporter | Conceptual path; collector transport/destinations not verified here |

Native logging alone is sufficient when its fields and correlation meet your needs.
JSON output needs neither OTel nor Application Insights. A JSON line on stderr is
not an OTLP log record, and naming semantic fields does not install an exporter.

### Responsibilities

- **stdlib logging:** creates/routes Python log records.
- **This library:** scoped invocation enrichment, optional filtering/redaction,
  formatting and host-context activation. Defaults do not redact.
- **Python Worker:** runs application code and its logging handlers.
- **Functions Host:** manages triggers and platform telemetry in a separate process.
- **OTel SDK:** translates/processes/exports telemetry when configured by the
  platform or caller. Instrumentation, not this library, produces recording spans.
- **OTel Collector:** optional separately operated receiving, processing and routing.
- **Azure Monitor:** Microsoft's monitoring platform; **Application Insights** is
  its application monitoring experience, not this package's required backend.
- **External backend:** ingestion, indexing, retention and querying. Credentials,
  retry, batching and routing belong to your chosen host/SDK/Collector configuration.

## Platform configuration boundaries

The [Microsoft Functions OTel guide](https://learn.microsoft.com/en-us/azure/azure-functions/opentelemetry-howto?pivots=programming-language-python)
was reviewed on 7 December 2026. Treat it as the authority for your host/worker
versions, hosting plan, signal support and authentication; this page is not a
universal vendor deployment recipe.

### Minimal configuration entry points

Reuse one configuration for the path you selected, rather than combining all
rows in the choice table:

- **Native Functions logging:** use the complete
  [minimal Function App](getting-started.md#minimal-azure-functions-example).
  Its `setup_logging(functions_formatter=JsonFormatter())` enriches existing host
  handlers; no OTel installation or worker SDK setup is needed. Application
  Insights delivery, if wanted, is configured on the host, not by this call.
- **Functions OpenTelemetry:** the minimal host-side change is the `host.json`
  below. It is only the host half of configuration. Select destination settings
  from the table below and follow the official Python guide for worker
  dependencies and initialization. `[otel]` and the Python flags alone do not
  install/configure a worker exporter. This configuration was reviewed, not
  deployed or authenticated here.
- **Caller-owned SDK/exporter:** reuse the existing
  [Azure Monitor app](#runnable-example) for that destination and its offline
  smoke check. For other destinations use the official
  [Python instrumentation guide](https://opentelemetry.io/docs/languages/python/instrumentation/)
  for your installed SDK version; no generic network recipe is certified here.
  The local activation probe below verifies only context attachment and cleanup.

```json
{
  "version": "2.0",
  "telemetryMode": "OpenTelemetry"
}
```

Merge that root setting into your existing `host.json`; do not discard bindings
or other app configuration. Configure authentication **separately for the host
and worker** where required. Endpoint, protocol, headers, signal support and
hosting-plan requirements belong to the selected platform/exporter documentation,
not to a universal configuration supplied by this library. See the
[Functions guide's authentication guidance](https://learn.microsoft.com/en-us/azure/azure-functions/opentelemetry-howto?pivots=programming-language-python#microsoft-entra-authentication).

| Setting or choice | Meaning in the Microsoft Python path |
| --- | --- |
| `host.json` root `telemetryMode: OpenTelemetry` | Enables the **host** OTel pipeline; does not by itself configure your Python SDK |
| `APPLICATIONINSIGHTS_CONNECTION_STRING` | Selects Application Insights output; remove it if that output is not intended |
| `OTEL_EXPORTER_OTLP_ENDPOINT` / `OTEL_EXPORTER_OTLP_HEADERS` | Endpoint/auth configuration for the selected OTLP path; keep header values secret |
| `PYTHON_APPLICATIONINSIGHTS_ENABLE_TELEMETRY=true` | Documented Python direct telemetry path for Application Insights; follow worker dependency/initialization requirements |
| `PYTHON_ENABLE_OPENTELEMETRY=true` | Documented Python direct worker OTel setting; generic OTLP still requires explicit SDK/export configuration |

In OTel mode Microsoft's guide distinguishes host filtering from direct worker
filtering: `host.json` filters host logs; configure Python filtering for direct
worker exports. `logging.applicationInsights` does not apply when the host uses
`telemetryMode: OpenTelemetry`. Do not extrapolate those rules to the classic
worker-through-host path or expect this package to override the host's levels.

### Duplicate-export risk

Choose **one intentional path per signal and destination**. Check for:

- Worker records exported by an SDK **and** forwarded/captured by the host.
- A console exporter/JSON stream captured by the host in addition to SDK export.
- Automatic Python telemetry initialization plus a second manual SDK setup.
- Both connection-string and OTLP destinations set unintentionally: Microsoft's
  host guide says that configuring both sends to both.
- Host request telemetry plus worker instrumentation recording the same request.

The Python telemetry flags are documented to avoid duplicate host-level entries
for their corresponding direct paths; they are not a guarantee against duplicate
handlers or exporters you add yourself. Do not remove host handlers blindly.

## Installation

The base package requires `azure-functions`; the `[otel]` extra adds the OTel
**API only**, not the SDK/exporter. Reproduce the verified local correlation run:

```bash
python -m pip install "azure-functions-logging[otel]"
```

SDK/exporter configuration remains caller/platform owned. Follow the official
[Python instrumentation guide](https://opentelemetry.io/docs/languages/python/instrumentation/)
for the version you deploy. No generic OTLP/Collector transport recipe is claimed
verified here; that evidence is tracked in
[#752](https://github.com/yeongseon/azure-functions-logging-python/issues/752).

## What this feature does

`logging_context(..., activate_trace_context=True)` reads the host's W3C
`traceparent`/`tracestate` and temporarily attaches a valid extracted remote
context. The SDK's native log correlation reads its **active span context**.
No recording span is created. A valid already-active **local** span is preserved;
a nested host activation can temporarily replace an outer remote host context.
Prior OTel context is restored on exit, including exceptions.

### Host fields versus native OTel fields

| Value | Owner and meaning |
| --- | --- |
| `invocation_id` | Host invocation identity copied into package record attributes |
| Package `trace_id` / `span_id` | Parsed host W3C trace ID and parent span ID, shown by `JsonFormatter` even without activation |
| Native OTel log trace/span IDs | SDK reads the active span; may refer to a real local child span instead of the host parent |
| `cold_start` | First instrumented context entry per Python process, not platform allocation/startup latency |
| `host_instance_id` | Best-effort environment/hostname identity, not guaranteed equal to a backend role-instance field |

Missing OTel does not make otherwise valid host-derived JSON IDs disappear.
Missing/invalid host context leaves those JSON fields absent/`null`; activation
degrades to a no-op if OTel cannot be imported. Attribute names alone do not prove
native SDK correlation, span export or backend operation-ID mapping.

For the synthetic context in the probe below, package JSON has
`"trace_id": "11111111111111111111111111111111"` and
`"span_id": "2222222222222222"`. With activation and no existing local child
span, a configured native OTel log handler reads those same active IDs; they are
native log identity fields, not proof of export. A real local child span can
change the native span ID while package JSON still describes the host parent.

## Enabling activation

Published-package offline probe (synthetic IDs only; no exporter or network):

```python
from types import SimpleNamespace

from opentelemetry import trace

from azure_functions_logging import logging_context

context = SimpleNamespace(
    invocation_id="demo-invocation",
    function_name="orders",
    trace_context=SimpleNamespace(
        trace_parent="00-11111111111111111111111111111111-2222222222222222-01",
        trace_state="",
    ),
)
with logging_context(context, activate_trace_context=True):
    span = trace.get_current_span().get_span_context()
    print(format(span.trace_id, "032x"), format(span.span_id, "016x"))
print(trace.get_current_span().get_span_context().is_valid)
```

Actual output on PyPI 0.16.0 (OpenTelemetry API 1.46.1):

```text
11111111111111111111111111111111 2222222222222222
False
```

Per-call activation wins over the default selected by
`setup_logging(activate_trace_context=True)`; activation defaults to off.

### Native handler test results by OpenTelemetry version

`tests/test_otel_native_handler.py` runs the setup + invocation path against
whichever native handler is installed and skips the other. This is a point-in-time
record: run on 2026-12-16 against `main` at commit `b7f5693`, Python 3.11, offline
with an in-memory exporter (not a Functions host or network run). As of that date
1.46.1 / 0.67b1 was the newest release of each package.

| OpenTelemetry API / SDK | `opentelemetry-instrumentation-logging` | Native handler(s) exercised | Result |
| --- | --- | --- | --- |
| 1.24.0 (API floor declared by `[otel]`; the earliest SDK exercised here, a test choice, not a declared SDK floor) | not installed | SDK `LoggingHandler` | 12 passed |
| 1.40.0 | 0.61b0 (first with the handler) | SDK and instrumentation | 22 passed |
| 1.45.0 | 0.66b0 | SDK and instrumentation | 22 passed |
| 1.46.1 | 0.67b1 (current on 2026-12-16) | instrumentation (SDK handler removed) | 12 passed |

The `[otel]` extra declares only `opentelemetry-api>=1.24`; the SDK and
instrumentation floors (`>=1.46`, `>=0.67b0`) exist only in the development
dependencies. The rows other than the newest were run by hand and are not part of
CI. The daily OTel nightly job upgrades to the latest releases but runs only
`test_otel.py`, `test_otel_contract.py`, `test_otel_filters.py` and
`test_host_config_otel.py`; `test_otel_native_handler.py` is not in that suite.
The SDK `opentelemetry.sdk.logs` module used by the in-memory contract and filter
tests is absent in SDK 1.45.0 and present in 1.46.1, so those tests skip on older
SDKs.

## Required call order

1. Select the host/platform path and initialize **one** intended caller-owned
   SDK/exporter if needed. Avoid repeating automatic initialization.
2. Call package setup after the handlers you want enriched exist.
3. Protect **each output handler** with the redaction policy before emitting
   sensitive data. Use allowlisted synthetic data while verifying coverage.
4. Enter the invocation scope, emit, leave the scope, and check cleanup.

**Available in PyPI 0.16.0 (absent in 0.13.4):** the recommendation is
`configure_secure_redaction()` **after exporter setup and package setup**.
It protects handlers already in place. With 0.16.0, use `attach_secure_redaction()`
to protect a new output handler before registering it. Automatic reconciliation
at invocation entry was added in 0.17.0 and does not cover emissions before that
entry. These two APIs are **not in 0.13.4**. That wheel supports
explicit `RedactionFilter` wiring, not the source fail-closed preset.
See [secure configuration](configuration.md#secure-production-configuration).

A record factory captures context at creation, including for late handlers. It
does **not** redact `extra` attached later or install sampling/security filters.
Host formatters are separate from native OTel attributes; leave native OTel
handlers unformatted. Source setup skips recognized `opentelemetry.*` handlers
when applying `functions_formatter`.

## Filters in OpenTelemetry mode

### Handler-local filter isolation

Apply redaction to every outgoing handler, not just a parent logger. Review nested
`extra` compatibility with the actual SDK/exporter/backend; do not assume all
versions retain the same nested types. `AttributeFlattenFilter` is an explicit,
mutating shape transformation, not a transport adapter or redaction substitute.

`IsolatedHandler` copies a record before wrapper filters mutate it,
keeping sibling JSON output independent. Register the wrapper **instead of** the
target or you emit twice. This API is **available in PyPI 0.16.0, absent in 0.13.4**.
No new third-party isolation example is introduced here; the existing
[noise-control page](examples/third_party_noise_control.md) retains its URL.

## Unset context attributes are not exported

`None`-valued context attributes (for example `invocation_id` outside an
invocation) stay `None` on the record for formatters and other handlers, but are
**not exported** by OpenTelemetry handlers: the handler's `emit` receives a
shallow copy of the record without them (the shared record is never mutated).
This avoids a `RecursionError` with `opentelemetry-sdk` older than 1.33. An
OpenTelemetry handler subclass that bypasses `emit()` entirely is not covered.

## Optional semantic JSON profile

**Source-only relative to both checked wheels (0.13.4 and 0.16.0):** `JsonFormatter(profile="otel")`
changes only serialized JSON, not SDK providers/resources or native log attributes.
The default JSON schema is unchanged. Current source maps:

| Default JSON field | Semantic JSON field |
| --- | --- |
| `invocation_id` | `faas.invocation.id` |
| `function_name` | `faas.name` (`<app>/<function>` when app name is known) |
| `cold_start` | `faas.coldstart` |
| `host_instance_id` | `faas.instance` (best-effort identity) |
| `level` | `level` plus mapped `severity_number` |
| `exception` | Sanitized exception string plus exception attribute fields |

The [FaaS registry](https://opentelemetry.io/docs/specs/semconv/registry/attributes/faas/)
marks these FaaS names **development**; `faas.invocation_id` is deprecated in
favor of `faas.invocation.id`. Registry naming does not mean every JSON field is
a native OTel resource attribute. In Azure a function app can contain multiple
functions: invocation/function-specific identity belongs on the invocation, not
an immutable process-wide resource. This package does not configure resources
or add those mappings to native OTel attributes for parity.

## Known limitation: thread boundaries

Awaiting within the current async context preserves correlation. Ordinary thread
pool submission does not copy active OTel context. Package thread propagation
copies its invocation fields, **not arbitrary OTel active-span state**; matching
package trace attributes alone does not prove native thread log correlation.
See the [verified lifecycle](architecture.md#context-propagation-model).

## Behavior change: spans you create become children of the host span

When host activation supplies the active context, spans created by **your SDK**
inside it may become children of that host span. When a valid local span is
already active, this helper preserves it instead. Inspect your existing worker
instrumentation before enabling another correlation mechanism; the package does
not create the child spans itself.

## Runnable example

The existing [Azure Monitor app](https://github.com/yeongseon/azure-functions-logging-python/tree/main/examples/otel_app)
demonstrates one caller-owned exporter choice. Its offline smoke uses an
in-memory replacement for Azure Monitor setup. That verifies local handler
wiring, not Azure transport, authentication, batching, retries or ingestion.
The example calls `configure_secure_redaction()` after `configure_azure_monitor()` and
`setup_logging()`, so it needs PyPI 0.16.0 or later.

## Verified in Azure Application Insights

**Historical evidence, retained from the existing guide.** The app was previously
deployed on Flex Consumption/Python 3.11 with workspace-based Application Insights.
No Azure resource or live telemetry service was used for this documentation
change. These images do not certify PyPI 0.13.4, current `main`, or another vendor.

![Historical Application Insights query showing masked password attributes](assets/otel-verify-redaction.png)

The captured rows show masking for the tested field/configuration, not blanket
PII detection. Retained supporting captures:
[record counts](assets/otel-verify-overview.png),
[request/log join](assets/otel-verify-correlation.png).

## The same correlation in the Application Insights portal

![Historical Application Insights portal showing invocation-correlated log records](assets/otel-e2e-transaction.png)

This is the earlier deployment's correlated view. The
[earlier uncorrelated view](assets/otel-e2e-transaction-before.png),
[application map](assets/otel-application-map.png), and
[trace details](assets/otel-trace-correlation.png) remain accessible without
repeating every large image in the reading path.

## Backend verification status

| Destination/configuration | Status |
| --- | --- |
| Local JSON using PyPI 0.13.4 | Executed for this documentation change |
| Offline native OTel handler contracts | Existing in-memory tests; not transport certification |
| Application Insights | Historical captures above only; not rerun here |
| OTLP through a Collector | Conceptual until the separate transport verification is completed |
| Grafana/Loki, Datadog, New Relic, Elastic or other external destinations | **Not verified by this project here**; standards compatibility is not backend certification |

## Verification and troubleshooting

Check installed package/SDK versions, handler count and initialization order first.
Use a unique **synthetic** event marker, inspect local attributes, then verify the
chosen receiver/destination under your own access controls. Count duplicates and
check which native trace/span IDs survive; do not infer ingestion from stdout.
Missing logs may be filtered in the worker, host, SDK, Collector or backend.
See [troubleshooting](troubleshooting.md) and [security](security.md).

### Official sources

- [Microsoft: Functions OpenTelemetry, Python path](https://learn.microsoft.com/en-us/azure/azure-functions/opentelemetry-howto?pivots=programming-language-python)
- [Microsoft: Python logging and context](https://learn.microsoft.com/en-us/azure/azure-functions/functions-reference-python#logging)
- [OTel: Python instrumentation](https://opentelemetry.io/docs/languages/python/instrumentation/)
- [OTel: Collector responsibilities and security](https://opentelemetry.io/docs/collector/)
- [OTel: FaaS attribute registry](https://opentelemetry.io/docs/specs/semconv/registry/attributes/faas/)
