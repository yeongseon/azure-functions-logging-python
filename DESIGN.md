# DESIGN.md

Design Principles for `azure-functions-logging`

**Positioning:** Invocation-aware, structured, vendor-neutral logging for Azure
Functions Python. Application Insights is an optional destination, not a package
boundary. Stdlib logging creates records; this package enriches/filters/formats
them; the Python Worker executes user code and the Functions Host owns platform
telemetry. Caller/platform OTel SDKs own translation/export, an optional Collector
owns downstream processing/routing, and Azure Monitor/Application Insights or an
external backend owns ingestion and storage. No exporter, Collector or recording
span is supplied here. See [pipeline and lifecycle](docs/architecture.md).

## Purpose

This document defines the architectural boundaries and design principles of the project.

## Design Goals

- Provide developer-friendly logging for Azure Functions Python v2 handlers.
- Inject invocation context (invocation_id, function_name, trace_id) into log records automatically.
- Detect cold starts without user intervention.
- Keep the standard `logging` module as the foundation — no new logging API to learn.
- Stay small enough to pair cleanly with `azure-functions-validation` and `azure-functions-openapi`.

## Non-Goals

This project does not aim to:

- Replace Python's standard logging module
- Create, record, or export distributed traces / spans — this project never produces spans; span creation and export remain the job of OpenTelemetry or the Application Insights SDK
- Manage log aggregation or external logging backends
- Add or replace host handlers, or change host-managed root levels (an explicit
  `functions_formatter` may change non-OTel handler formatters)
- Interfere with the Azure Functions worker's logging pipeline

> **OpenTelemetry, scoped.** The blanket "no OpenTelemetry integration" non-goal from v0.1.0 has been narrowed. The library now ships an **opt-in** OpenTelemetry *log correlation* feature (`setup_logging(activate_trace_context=True)`, requires the `[otel]` extra): it binds the host's W3C trace context so existing OpenTelemetry log records inherit the invocation's `trace_id` / `span_id`. This is **correlation, not tracing** — the library still never creates, records, or exports spans (see the non-goal above).

## Design Principles

- **Principle 1**: In Azure/Core Tools, add no handlers and preserve the root level.
  Default enrichment attaches to existing root handlers and the root logger;
  the latter does not cover propagated child records on future handlers. Repeat
  setup or explicitly choose the record factory where needed. Standalone setup
  configures the target/root level and may create a stream handler.
- **Principle 2**: In Azure environments, behavior is safe by default — no forced colors, no excessive handler additions, no interference with the worker's `AsyncLoggingHandler`.
- **Principle 3**: Context injection failures never cause application failures. Logging helpers are auxiliary — they must never become a source of outages.
- **Principle 4**: The API surface stays as close to standard `logging` as possible. Users should not need to learn a new logging framework.
- **Principle 5**: Common path first, complexity on request. The simplest supported usage is one startup call, ordinary `logging`, and at most one context decorator or scope per handler. Advanced controls (secure redaction, record factory, OpenTelemetry) stay opt-in and are never a prerequisite for adoption or a mandatory dependency. A feature PR shows the simplest supported usage and justifies any added setup keyword, decorator keyword or configuration choice.

## Architecture

### Core Mechanism: `contextvars` + `logging.Filter`

The architecture uses Python's `contextvars` as the primary context propagation mechanism, with a `logging.Filter` that copies context variable values onto every `LogRecord`.

```mermaid
flowchart TD
    subgraph Startup ["Startup / Configuration"]
        SL["setup_logging()"] --> ENV{Environment?}
        ENV -->|Azure / Core Tools| AZ["Install ContextFilter\non root handlers + root logger"]
        ENV -->|Standalone local| LOCAL["Add StreamHandler +\nColorFormatter or JsonFormatter\n(only if no handlers exist)"]
        AZ --> HOST["warn_host_json_level_conflict()"]
    end

    subgraph Invocation ["Per-Invocation / Log Enrichment"]
        CTX["inject_context(context)\nor @with_context decorator"] --> VARS["contextvars\ninvocation_id, function_name,\ntrace_id, cold_start"]
        VARS --> FILT["ContextFilter\ncopies vars → LogRecord"]
        FILT --> FMT["Formatter reads\nrecord attributes"]
    end
```

### Why `contextvars` + Filter (not `extra={}` per call)

1. **`extra` fields are lost over gRPC**: The Azure Functions worker's `AsyncLoggingHandler` sends the formatted message string via gRPC. Structured `extra` fields on the `LogRecord` do not survive the gRPC boundary.
2. **Filter covers all loggers**: A filter installed on a handler covers every logger that uses that handler, including third-party libraries. No need for callers to hold a bound logger reference.
3. **Immutability**: `contextvars` naturally scope to the current execution context. No mutable shared state that can leak between invocations.
4. **`__getattr__` delegation gap**: A wrapper that proxies methods via `__getattr__` misses context injection for delegated calls like `.log()`, `.exception()`. A Filter avoids this entirely.

### Module Structure

```
src/azure_functions_logging/
├── __init__.py          # Public API: setup_logging, get_logger, inject_context, JsonFormatter
├── _context.py          # contextvars, ContextFilter, inject_context, cold_start
├── _formatter.py        # ColorFormatter (local dev), context-aware formatting
├── _host_config.py      # host.json log level conflict detection (v0.2.0)
├── _json_formatter.py   # JsonFormatter for structured NDJSON output (v0.2.0)
├── _logger.py           # FunctionLogger wrapper with bind() convenience
└── _setup.py            # setup_logging(), environment detection
```

All internal modules use underscore prefix (`_module.py`) to signal private implementation.

## Public API

Four exports plus a logger class:

| Export | Type | Purpose |
| --- | --- | --- |
| `setup_logging()` | Function | Configure logging for the current environment |
| `get_logger(name)` | Function | Create a `FunctionLogger` instance |
| `inject_context(context)` | Function | Set invocation context from `func.Context` |
| `JsonFormatter` | Class | Structured JSON log formatter (v0.2.0) |
### FunctionLogger Methods

| Method | Purpose |
| --- | --- |
| `bind(**kwargs)` | Return new logger with additional bound context (immutable) |
| `clear_context()` | Clear bound context fields |
| Standard logging methods | `debug`, `info`, `warning`, `error`, `critical`, `exception` |

## Key Design Decisions

### Process-wide context strategy

Filter mode remains the default. The opt-in record factory is reversible during
quiescent setup: enabling removes package context filters across registered
loggers; disabling restores its predecessor only while the exact owned factory
is active. A third-party replacement/wrapper causes a clear error, never an
automatic uninstall. Reconfiguration invalidates setup caches, not host handlers
or formatters. Invocation context remains in contextvars, not setup registries.
See [strategy lifetime and migration](docs/configuration.md#strategy-lifetime-and-migration)
for the changed True-to-False contract and queue-draining requirements.

### Opt-in secure redaction

`configure_secure_redaction()` installs handler-level fail-closed redaction
after enrichment on current root/named handlers; `attach_secure_redaction(handler)`
protects later handlers explicitly. No default filters, sensitive-key defaults,
or legacy failure behavior change. The principle that **redaction failures are
silent** retains its default fail-open semantics and now has an opt-in fail-closed
counterpart: failed conversions mask the affected value without raising or
dropping ordinary records. Secure-only traversal/text budgets bound work.
See [secure production configuration](docs/configuration.md#secure-production-configuration).

### Environment Detection

`FUNCTIONS_WORKER_RUNTIME` is present both in Azure and under local Core Tools. Detection uses:

- `FUNCTIONS_WORKER_RUNTIME` → "Functions environment" (Azure or local Core Tools)
- `WEBSITE_INSTANCE_ID` does not affect detection; it only feeds `host_instance_id`
- Absence of `FUNCTIONS_WORKER_RUNTIME` → "standalone local development"

`setup_logging()` adds a `StreamHandler` with `ColorFormatter` only in standalone local development when the target logger has no existing handlers. In Functions environments, it installs only the `ContextFilter` on existing root handlers and the root logger itself; when `functions_formatter` is passed, it also sets that formatter on each existing handler.

### Cold Start Detection

A module-level global flag, flipped once on first invocation:

```python
_cold_start = True

def _check_cold_start() -> bool:
    global _cold_start
    if _cold_start:
        _cold_start = False
        return True
    return False
```

This is set as a contextvar by `inject_context()` so formatters can include it.

### trace_id Extraction

Parsed from `context.trace_context.trace_parent` (W3C Trace Context format):

```
00-<trace_id>-<parent_id>-<flags>
```

Extraction is wrapped in try/except — failures are silently ignored per Principle 3.

### bind() Convenience Layer

`FunctionLogger.bind()` returns a new wrapper with merged context. The bound context is injected via `extra={}` on each log call and is additional to (not replacing) the contextvars-based context from the Filter.

```python
logger = get_logger(__name__)
bound = logger.bind(user_id="abc", operation="checkout")
bound.info("Processing")  # includes user_id + operation + invocation_id (from filter)
```

### Handler Safety in Azure

- `setup_logging()` does NOT add handlers in Azure / Core Tools environments
- `setup_logging()` does NOT modify root logger level (respects `host.json` intent)
- `setup_logging()` only installs `ContextFilter` on the root logger (safe — filters don't affect message routing)
- In standalone local dev, adds one `StreamHandler` with `ColorFormatter` to the package logger

### Handler-local record isolation

`IsolatedHandler` is an explicit wrapper for outputs that need mutating filters
without changing the shared `LogRecord` seen by sibling handlers. It copies the
record and mutable extra values, runs filters attached to the wrapper, and then
forwards once through the caller-owned target handler. A `ContextVar` recursion
guard keeps forwarding state local to each thread and async context. The wrapper
forwards `flush()` but does not close the target, so handler ownership does not
change.

This path is opt-in. Existing filters retain their in-place behavior, and
`setup_logging()` does not add, remove, or replace handlers to enable isolation.

## Integration Boundaries

- Invocation context belongs to `azure-functions-logging`
- Request/response validation belongs to `azure-functions-validation`
- OpenAPI generation belongs to `azure-functions-openapi`
- Project diagnostics belong to `azure-functions-doctor`

## Compatibility Policy

- Supported Python versions: 3.11-3.14 (`requires-python = ">=3.11,<3.15"`)
- Supported runtime target: Azure Functions Python v2 programming model
- Public APIs follow semantic versioning expectations
- No runtime dependency beyond the required `azure-functions` floor (OpenTelemetry is an optional `[otel]` extra, imported only when `activate_trace_context=True` is used)

## Change Discipline

- Context injection semantics must be covered by regression tests
- Formatter output changes are user-facing behavior changes
- Experimental APIs must be clearly labeled in code and docs


## Documentation presentation contract

The site uses the existing Material for MkDocs primitives, not a custom design
system. Keep its default/slate palettes, typography, spacing, navigation, tables,
code-copy controls and focus behavior; no new frontend dependency or stylesheet.
The existing Mermaid initializer selects Mermaid's built-in `default`/`dark`
theme for the Material palette and re-renders preserved source on palette changes.
Do not hard-code light node fills that override these shared theme roles.

- **Reader/action:** a first-time Function author should find **Run the Quickstart**
  first, then understand pipeline ownership, then find API/help. The primary
  action is the Quickstart link. Maintainers enter through Contributing.
- **Required content:** published-package install, executable first log and actual
  output, invocation context, accurate pipeline/lifecycle diagrams, OTel choices,
  security boundaries, compatibility, API and troubleshooting links.
- **Left out:** repeated feature inventories, repeated portal image galleries,
  vendor certification claims and maintainer policy in onboarding.
- **Layout:** documentation shell — retain readable article plus navigation/TOC
  asides using Material's existing sticky-aside behavior
  ([spatial reference](https://github.com/changeroa/StyleGallery));
  scroll owner: `document.scrollingElement` for articles, Material sidebar scroll
  wrappers for long navigation; code/table overflow stays within its own block.
  Avoid fixed-width article content, page-level horizontal overflow and custom
  scroll shells. Narrow screens use Material's existing drawer.

| Gap | Planned correction | Evidence to retain |
| --- | --- | --- |
| Long landing inventory hides first successful action | Short landing, one primary Quickstart link | Desktop/mobile before/after |
| Flat example list and contributor policy in user guide | Purpose groups, unchanged page URLs | Rendered nav and strict build |
| Host-only diagram obscures direct SDK path/cleanup | Separate pipeline branches and lifecycle diagram | Source/tests and rendered Mermaid |
| No reader-facing dark-mode choice | Existing Material palette toggle | Light/dark captures |

Capture artifacts live outside the repository under
`/tmp/opencode/azure-functions-logging-python-shots/`; the PR records actual checks
and any remaining accessibility limitations, not a blanket WCAG certification.

## Sources

- [Azure Functions Python developer reference](https://learn.microsoft.com/en-us/azure/azure-functions/functions-reference-python)
- [Monitor Azure Functions](https://learn.microsoft.com/en-us/azure/azure-functions/functions-monitoring)
- [host.json logging configuration](https://learn.microsoft.com/en-us/azure/azure-functions/functions-host-json#logging)
- [Supported languages in Azure Functions](https://learn.microsoft.com/en-us/azure/azure-functions/supported-languages)

## See Also

- [azure-functions-validation — Architecture](https://github.com/yeongseon/azure-functions-validation-python) — Request/response validation pipeline
- [azure-functions-openapi — Architecture](https://github.com/yeongseon/azure-functions-openapi-python) — OpenAPI spec generation
- [azure-functions-doctor — Architecture](https://github.com/yeongseon/azure-functions-doctor-python) — Pre-deploy diagnostic CLI
- [azure-functions-scaffold — Architecture](https://github.com/yeongseon/azure-functions-scaffold-python) — Project scaffolding CLI
- [azure-functions-langgraph — Architecture](https://github.com/yeongseon/azure-functions-langgraph-python) — LangGraph agent deployment
