# Architecture

Invocation-aware, structured, vendor-neutral logging for Azure Functions Python.
This page describes the checked-out source, not a guarantee that every API is in
the latest PyPI wheel. The [Quickstart](getting-started.md) uses the published 0.16.0 wheel.

## Design Objectives

The package is intentionally focused:

- Keep logging setup small for application developers.
- Preserve compatibility with Python standard `logging`.
- Add invocation-aware metadata without invasive patterns.
- Avoid duplicate handlers in runtime-managed environments.
- Stay dependency-light and operationally predictable.

## High-Level Components

Core modules and responsibilities:

- `__init__.py`: public exports and `get_logger()` factory.
- `_setup.py`: setup orchestration, environment detection, idempotency.
- `_logger.py`: `FunctionLogger` wrapper and immutable `bind()` behavior.
- `_context.py`: context variables, `inject_context()`, and `ContextFilter`.
- `_formatter.py`: local color formatter.
- `_json_formatter.py`: structured JSON formatter.
- `_host_config.py`: host policy mismatch warning logic.
- `_decorator.py`: `with_context` decorator for automatic context injection and cleanup.
- `_filters.py`: `SamplingFilter` (rate-limiting) and `RedactionFilter` (PII masking).

## Public API Boundary

The public surface is exactly the names in `azure_functions_logging.__all__`. They are
grouped below by role; the table between the markers is the checked inventory:
`tests/test_public_api.py` fails if it differs from `__all__` (missing or extra names
are listed in the failure). Names starting with an underscore, and everything in
private `_*.py` modules, are internal.

Start with the first group. The others are advanced or integration APIs that
remain public and supported.

<!-- public-api:start -->
| Group | Symbols |
| --- | --- |
| Primary invocation entry points | `with_context`, `logging_context` |
| Setup, loggers and formatters | `setup_logging`, `get_logger`, `FunctionLogger`, `JsonFormatter` |
| Context advanced APIs (low-level tokens and threads) | `bind_context`, `inject_context`, `restore_context`, `reset_context`, `ContextTokens`, `get_logging_metadata`, `propagate_context`, `propagating_executor`, `PropagatingExecutor` |
| Redaction and handler integrations | `RedactionFilter`, `SamplingFilter`, `AttributeFlattenFilter`, `IsolatedHandler`, `configure_secure_redaction`, `attach_secure_redaction`, `DEFAULT_REDACTION_PATTERNS` |
| Helpers | `__version__` |
<!-- public-api:end -->

`__version__` is exported for programmatic version checks. See the
[API reference](api.md) for signatures.

## Setup Pipeline

`setup_logging()` is the entrypoint for configuration.

Behavior summary:

1. Validate input (`format` must be `color` or `json`).
2. Enforce idempotency. Local mode: per `logger_name` (a repeat call is a no-op). Azure/Core Tools mode: per `(logger_name, use_record_factory)` at the handler level, so a repeat call picks up handlers the host attached since the previous call without duplicating filters.
3. Build `ContextFilter`.
4. Detect runtime environment.
5. Apply local or runtime-safe setup strategy.
6. Check potential host-level log suppression mismatch.

## Environment Detection Strategy

Detection checks the `FUNCTIONS_WORKER_RUNTIME` environment variable to branch between local and runtime-safe paths:

- Present → Azure Functions / Core Tools runtime (host-managed handlers).
- Absent → local standalone Python (needs handler setup).

## Runtime-Safe Behavior in Azure/Core Tools

In Functions runtime contexts, setup avoids replacing host handler graph.

Instead, it:

- Installs `ContextFilter` onto existing root handlers.
- Installs the filter on the root logger itself, so records emitted directly on the root logger carry context. It does **not** cover records that propagate from named child loggers (only handler-level filters see those) and it does not reach handlers added later; a repeat `setup_logging()` call attaches the filter to those. See [Configuration](configuration.md).
- Optionally sets `functions_formatter` on existing handlers when provided.
- Preserves host-managed output pipeline.

This prevents duplicate output and alignment issues with platform logging.

## Local Standalone Behavior

In non-Functions environments:

- Target logger level is set.
- `StreamHandler` is created only when the target logger has no existing handlers.
- Formatter is selected by `format` parameter when a new handler is created.
- `ContextFilter` is attached for metadata fields.

This gives deterministic local behavior with minimal code.

## Request Flow and Runtime Relationship

`azure-functions-logging` operates at two distinct lifecycle points within the Azure Functions runtime:

1. **Startup** — `setup_logging()` configures handlers, formatters, and filters once during module initialization.
2. **Per-request** — `inject_context()` (or `@with_context`) captures invocation metadata into `contextvars` at the start of each function invocation.

```mermaid
flowchart TD
    A[Application in Python Worker] --> L[stdlib logging record]
    C[Scoped invocation context] -.-> E[Context enrichment]
    L --> E
    E --> F[Handler filters and optional redaction]
    F --> H[Worker host handler]
    F --> S[User-configured OTel handler]
    F --> J[Standalone stream handler]
    H --> HF[Optional JSON formatter]
    HF --> HOST[Functions Host pipeline]
    S --> SDK[OTel SDK and exporter]
    J --> JSON[JSON or color formatter]
    JSON --> OUT[stderr or stdout]
    HOST --> D[Configured destination]
    HOST -. optional OTLP .-> COL[Optional OTel Collector]
    SDK --> D
    SDK -. optional OTLP .-> COL
    COL --> D
```

These are **alternative/configurable paths**, not three handlers installed by this
package. For a record factory, enrichment occurs at record creation; default
`ContextFilter` enrichment runs at dispatch. Filters run before formatter/handler
translation. Native OTel handlers translate record attributes through the SDK;
they do not require a JSON formatter. In source, `_setup.py` explicitly skips
`functions_formatter` for recognized OTel handlers.

The Python Worker executes the application; the separate Functions Host owns
triggers and platform telemetry. Native Functions logging may forward worker
messages through the host. A caller-owned SDK may export directly instead.
The Collector is optional and separately operated. Neither it nor a destination
is implemented by this library. See the [integration choice table](opentelemetry.md).

## Context Propagation Model

Invocation metadata is carried through `contextvars`:

- `invocation_id_var`
- `function_name_var`
- `trace_id_var`
- `span_id_var`
- `cold_start_var`

```mermaid
flowchart TD
    START[Worker imports application] --> INIT[Initialize logging once]
    INIT --> ENTER[Invocation starts and enters scope]
    ENTER --> SAVE[Save prior values and enrich context]
    SAVE --> BODY[Handler logs through configured pipeline]
    BODY --> ASYNC[Await retains current task context]
    ASYNC --> NEST[Nested scope temporarily replaces values]
    NEST --> RESTORE[Inner exit restores outer values]
    RESTORE --> CLEAN[Return or exception restores prior context]
    BODY -. explicit package snapshot .-> THREAD[Thread work]
    THREAD --> TCLEAN[Thread wrapper restores its prior values]
    TCLEAN --> CLEAN
    CLEAN --> REUSE[Worker can accept another invocation]
```

Verification basis: `_context.py` (`inject_context`, `logging_context`,
`restore_context`, `propagate_context`), `_decorator.py`, and existing tests
`test_context.py` / `test_otel_contract.py`. In particular, tests cover restoration
after errors, nested restoration, async isolation, thread cleanup and OTel detach.

- **Async:** context survives `await`; concurrently scoped tasks retain independent
  values. A task inherits context when created, so do not leave invocation work
  running after its intended lifetime.
- **Thread:** ordinary thread-pool submission does not inherit these bindings.
  Explicit package propagation snapshots package invocation fields and (in source)
  bound fields, optionally setting worker `thread_local_storage.invocation_id`.
  It does **not** copy arbitrary OTel active-span context. Package `trace_id`
  attributes and an SDK log's native span IDs can therefore differ.
- **Nested:** inner exit restores the outer scope, not necessarily empty values.
  The process-wide first-entry flag is not reset when a scope exits.
- **Cleanup:** tokens must be restored in the context that created them. The scoped
  helpers perform restoration in `finally`; this is not a promise to clear detached
  tasks, cached bound loggers or arbitrary application state.

### Choose an API by lifetime

Start with **`setup_logging`, `get_logger`, `logging_context` and `with_context`**;
choose either the context manager or decorator for each invocation, not both.
In source, all advanced helpers retain their public root imports; this does not
make source-only helpers available in older wheels. No namespace migration is
required. Check [wheel availability](installation.md#published-api-availability)
before using source-only APIs.

| Lifetime | API | Exit and reuse rule |
| --- | --- | --- |
| Process startup | `setup_logging`, `get_logger` | Configure once; keep the unbound logger at module scope. |
| One invocation | `logging_context(context)` or `@with_context` | Restores prior invocation fields on return or exception. |
| Logger object | `logger.bind(...)` | Returns a new logger; fields live as long as that object. Never cache an invocation-bound logger globally. |
| Nested business operation | `bind_context(...)` (**source-only versus 0.16.0**) | Inner keys override outer keys; exit restores the outer scope, including on exceptions. See the [existing runnable example](examples/nested_context_binding.md). |
| Manual integration boundary | `inject_context` + `restore_context` | Restore the returned tokens exactly once in `finally`, in the execution context that created them. `reset_context` clears rather than restores; it is not a nested-scope replacement. |
| One thread submission | `propagate_context` | Captures at wrapping time. Re-wrap inside each invocation; wait for work to finish before leaving its scope. |
| Reused thread pool | `propagating_executor` | Captures at each submission. The wrapper shuts down only a pool it created; the caller owns an existing pool. |

For native worker log forwarding, the thread helpers accept `context=context` to
set and restore the worker's thread-local invocation ID. That is separate from
package record enrichment and does not propagate arbitrary active OTel spans.
The [thread-boundary guidance](how-correlation-works.md#4-why-background-threads-lose-the-id)
explains snapshot timing and reuse pitfalls.

### Manual cleanup and worker reuse

This offline check uses APIs available in PyPI 0.16.0. Run after installing the
package; no Azure host is involved:

```python
from types import SimpleNamespace

from azure_functions_logging import get_logger, inject_context, restore_context, setup_logging

setup_logging(format="json")
logger = get_logger("cleanup-check")
for invocation in ("demo-first", "demo-next"):
    context = SimpleNamespace(invocation_id=invocation, function_name="orders")
    tokens = inject_context(context)
    try:
        logger.info("inside invocation")
        raise RuntimeError("synthetic failure")
    except RuntimeError:
        pass  # The check intentionally exercises the exception path.
    finally:
        restore_context(tokens)
    logger.info("after restoration")
print("prior invocation context restored twice")
```

Each `inside invocation` event carries the current synthetic ID; each
`after restoration` event has `invocation_id=null` in this standalone process.
Prefer the scoped entry points in application code. For a runnable nested-scope
and async-isolation check, use the existing [nested context example](examples/nested_context_binding.md);
for thread submission, use the [correlation guide](how-correlation-works.md#4-why-background-threads-lose-the-id).

## Context Enrichment Flow

Request-level flow:

1. Handler calls `inject_context(context)` (or uses the `@with_context` decorator).
2. Context values are extracted and stored in context variables.
3. `ContextFilter` copies context variable values onto each `LogRecord`.
4. Formatter reads enriched `LogRecord` attributes and outputs the message.

See the pipeline above for ordering. `FunctionLogger` is a convenience wrapper
around the stdlib logger **before** dispatch, not a component downstream of filters.
Plain stdlib loggers also receive context when routed through configured enrichment.

## Cold Start Detection Design

Cold start is process-scoped and simple by design:

- Internal flag starts `True`.
- First `inject_context()` sets `cold_start=True`, then flips flag.
- Future calls in same process return `False`.

This model maps well to Azure Functions worker reuse semantics.

## FunctionLogger Wrapper Pattern

`FunctionLogger` wraps standard loggers rather than replacing logging internals.

Key properties:

- Full standard method familiarity (`info`, `warning`, `exception`, etc.).
- Immutable binding (`bind()` returns a new wrapper).
- Bound keys merged into per-record extra context.

Why wrapper over subclassing global logger:

- Less risky integration with existing libraries.
- Easier incremental adoption.
- Lower chance of side effects in framework code.

## Formatter Responsibilities

### Color Formatter

- Optimized for local human readability.
- Shows timestamp, level, logger, message.
- Includes context metadata when present.
- Appends traceback text for exceptions.

### JSON Formatter

- Outputs one JSON object per line.
- Captures core fields and context metadata.
- Preserves custom record fields under `extra`.
- Supports downstream indexing and analytics workflows.

## host.json Conflict Detection

Host-level settings can suppress app-level log events.

The warning helper:

- Reads `host.json` when present.
- Resolves host default level into logging equivalent.
- Warns if host policy is stricter than configured level.

This closes a common observability blind spot during setup.

## Error Handling Philosophy

The library prioritizes application continuity:

- Context extraction failures are silent and non-fatal.
- Missing context fields degrade to `None`.
- Setup validates format strictly and fails fast for invalid options.
- Host config parsing failures fail safe without crashing the app.

## Operational Implications

For production teams, this architecture means:

- You can adopt gradually without replacing logging foundations.
- Context correlation is easy with a single injection call.
- Local and runtime behavior differ intentionally to match platform constraints.
- Cold start analysis becomes available without custom plumbing.

## Key Design Decisions

### 1. Environment-driven setup strategy

`FUNCTIONS_WORKER_RUNTIME` is the branch variable that determines whether setup runs the Azure/Core Tools path or the local standalone path. `WEBSITE_INSTANCE_ID` is available as a helper signal but is not used in the primary branching logic.

### 2. Idempotent configuration per logger name

Standalone setup tracks configured logger names; repeat calls are no-ops.
Functions setup tracks handlers per strategy and picks up new root handlers on a
repeat call. A root-logger filter alone does not cover propagated child records
on a late-added handler. See [configuration](configuration.md) before choosing a factory.

### 3. contextvars for invocation metadata

Invocation-scoped metadata (`invocation_id`, `function_name`, `trace_id`, `span_id`, `cold_start`) is stored in `contextvars` rather than thread-locals or logger attributes. This provides automatic async-task isolation and avoids polluting the global logger namespace.

### 4. Wrapper over logger subclass

`FunctionLogger` wraps a standard `logging.Logger` instance rather than subclassing `logging.Logger` or replacing the logger class globally. This avoids side effects in third-party libraries and allows incremental adoption.

### 5. Process-scoped cold start flag

Cold start detection uses a module-level boolean that starts `True` and flips to `False` after the first `inject_context()` call. This maps directly to the Azure Functions worker process lifecycle without requiring external state.

### 6. Context enrichment: filter or factory

Two complementary mechanisms inject context variable values onto each `LogRecord`:

- **`ContextFilter` (default)** runs during the filter phase, before the formatter, and reads context variables at handler-dispatch time. It works with both `ColorFormatter` and `JsonFormatter` but reflects the *current* contextvar state when the handler runs — not when the record was created.
- **`setup_logging(use_record_factory=True)`** swaps the global `logging.LogRecordFactory` so context fields are captured at record-creation time. This snapshot survives thread hops, queued/delayed handlers, and contextvar resets between record creation and handler dispatch.

When `use_record_factory=True`, `ContextFilter` is intentionally **not** attached to handlers, so the factory snapshot is the single source of truth and cannot be overwritten downstream.

## Module Boundaries

```mermaid
flowchart TD
    INIT["__init__.py\nPublic API exports"]
    SETUP["_setup.py\nsetup_logging()"]
    CTX["_context.py\ninject_context() + ContextFilter"]
    LOG["_logger.py\nFunctionLogger + bind()"]
    DEC["_decorator.py\n@with_context"]
    FILT["_filters.py\nSamplingFilter + RedactionFilter"]
    FMT["_formatter.py\nColorFormatter"]
    JSON["_json_formatter.py\nJsonFormatter"]
    HOST["_host_config.py\nhost.json conflict detection"]

    INIT --> SETUP
    INIT --> CTX
    INIT --> LOG
    INIT --> JSON
    INIT --> DEC
    INIT --> FILT
    SETUP --> CTX
    SETUP --> FMT
    SETUP --> JSON
    SETUP --> HOST
    DEC --> CTX
```

## Related Documents

- [Usage Guide](usage.md)
- [Configuration](configuration.md)
- [API Reference](api.md)
- [Troubleshooting](troubleshooting.md)

## Sources

- [Azure Functions Python developer reference](https://learn.microsoft.com/en-us/azure/azure-functions/functions-reference-python)
- [Monitor Azure Functions](https://learn.microsoft.com/en-us/azure/azure-functions/functions-monitoring)
- [host.json logging configuration](https://learn.microsoft.com/en-us/azure/azure-functions/functions-host-json#logging)
- [Supported languages in Azure Functions](https://learn.microsoft.com/en-us/azure/azure-functions/supported-languages)

## See Also

- [azure-functions-validation — Architecture](https://github.com/yeongseon/azure-functions-validation-python) — Request/response validation and serialization
- [azure-functions-openapi — Architecture](https://github.com/yeongseon/azure-functions-openapi-python) — API documentation and spec generation
- [azure-functions-doctor — Architecture](https://github.com/yeongseon/azure-functions-doctor-python) — Pre-deploy diagnostic CLI
- [azure-functions-scaffold — Architecture](https://github.com/yeongseon/azure-functions-scaffold-python) — Project scaffolding CLI
- [azure-functions-langgraph — Architecture](https://github.com/yeongseon/azure-functions-langgraph-python) — LangGraph runtime exposure for Azure Functions
