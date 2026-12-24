---
description: Explore the source API for Azure Functions Logging setup, loggers, context propagation, formatting, redaction, and correlation.
---

# API Reference

**Source reference, not a PyPI availability guarantee.** On 7 December 2026 public
PyPI metadata lists 0.16.0. That wheel includes `configure_secure_redaction`,
`attach_secure_redaction` and `IsolatedHandler`; older wheels such as 0.13.4
do not. `bind_context` and `JsonFormatter(profile=...)` are absent from
0.16.0. See the [availability table](installation.md#published-api-availability)
and the published-package [Quickstart](getting-started.md).

This API enriches standard logging; it does not configure Azure Monitor
instrumentation or exporters. See the [OpenTelemetry integration guide](opentelemetry.md)
for exporter-first ordering and optional invocation trace-context activation.

This reference documents the public API exported by `azure_functions_logging`.

Use this page together with:

- [Configuration](configuration.md) for setup behavior by environment.
- [Choose an API by lifetime](architecture.md#choose-an-api-by-lifetime) before selecting advanced context helpers.
- [Usage Guide](usage.md) for complete implementation patterns.
- [Examples](examples/basic_setup.md) for runnable snippets.

## setup_logging

::: azure_functions_logging.setup_logging

### Usage Notes

- Call once during startup.
- Default format is `"color"`.
- In Azure/Core Tools runtime, filter-only behavior avoids duplicate handlers.

### Example

```python
import logging
from azure_functions_logging import setup_logging

setup_logging(level=logging.INFO, format="json")
```

### Example: Named Target Logger

```python
from azure_functions_logging import setup_logging

setup_logging(logger_name="my_service")
```

### Example: Invalid Format Handling

```python
from azure_functions_logging import setup_logging

try:
    setup_logging(format="pretty")
except ValueError:
    pass
```

## get_logger

::: azure_functions_logging.get_logger

### Usage Notes

- Returns a `FunctionLogger` wrapper over a standard logger.
- Pass `__name__` for module-level identity.
- Use the wrapper methods like standard logging methods.

### Example

```python
from azure_functions_logging import get_logger, setup_logging

setup_logging()
logger = get_logger(__name__)
logger.info("module logger ready")
```

### Example: Root Logger Wrapper

```python
from azure_functions_logging import get_logger, setup_logging

setup_logging()
root_logger = get_logger()
root_logger.warning("root logger event")
```

## FunctionLogger

::: azure_functions_logging.FunctionLogger

### Usage Notes

- `bind()` returns a new immutable logger wrapper with merged context.
- `clear_context()` clears bound context on that wrapper instance.
- Logging methods mirror standard logger API.

### Example: Binding Context

```python
from azure_functions_logging import get_logger, setup_logging

setup_logging(format="json")
logger = get_logger("checkout")

request_logger = logger.bind(request_id="r-100", user_id="u-55")
request_logger.info("checkout started")
```

### Example: Chained Binding

```python
base = get_logger("service")
l1 = base.bind(tenant_id="tenant-a")
l2 = l1.bind(operation="import")
l2.info("import queued")
```

### Example: Clearing Bound Context

```python
log = get_logger("demo").bind(session="s-1")
log.info("before clear")
log.clear_context()
log.info("after clear")
```

### Example: Exception Logging

```python
log = get_logger("errors")

try:
    raise RuntimeError("boom")
except RuntimeError:
    log.exception("operation failed", phase="load")
```

## JsonFormatter

::: azure_functions_logging.JsonFormatter

### Usage Notes

- Use indirectly via `setup_logging(format="json")` for most cases.
- Produces one JSON object per line (NDJSON style).
- Includes context fields when available on log records.
- Pass `truncate_native_strings=True` to clip string values in `extra` at `max_string_length` characters (default 2048); truncated values are suffixed with `…`. Only strings in `extra` are affected (recursively through dicts/lists) — `message`, ints, floats, and booleans are left intact.

- Pass `profile="otel"` for the opt-in OpenTelemetry-aligned schema (see [OpenTelemetry: semantic JSON profile](opentelemetry.md#optional-semantic-json-profile)). The default schema never changes.

### Example: Automatic Selection

```python
from azure_functions_logging import get_logger, setup_logging

setup_logging(format="json")
logger = get_logger("api")
logger.info("json formatter active", version="v1")
```

### Example: Manual Formatter Wiring

```python
import logging
from azure_functions_logging import JsonFormatter, get_logger

handler = logging.StreamHandler()
handler.setFormatter(JsonFormatter())

target = logging.getLogger("manual")
target.handlers = [handler]
target.setLevel(logging.INFO)

logger = get_logger("manual")
logger.info("manual formatter configured")
```

## SamplingFilter

::: azure_functions_logging.SamplingFilter

### Usage Notes

- `WARNING` and above always pass.
- `name=` scopes sampling to matching logger names; non-matching records bypass sampling.
- `per_logger=False` shares one bucket across all matching records on the filter instance.
- `per_logger=True` gives each `record.name` an independent bucket/window.

### Example: Per-Logger Buckets for Azure SDK Logs

```python
import logging
from azure_functions_logging import SamplingFilter

for handler in logging.getLogger().handlers:
    handler.addFilter(SamplingFilter(rate=10, window=1.0, name="azure", per_logger=True))
```

## RedactionFilter

::: azure_functions_logging.RedactionFilter

### Value / pattern-based redaction

By default `RedactionFilter` is **key-based**: it masks values whose *key* is
sensitive, but not secrets embedded in a free-text message or string `extra`
(e.g. `logger.info("connecting with token=ghp_...")`). Pass `patterns=` to
enable **opt-in** value-based redaction of the rendered message and string
extras:

```python
from azure_functions_logging import DEFAULT_REDACTION_PATTERNS, RedactionFilter

flt = RedactionFilter(patterns=DEFAULT_REDACTION_PATTERNS)
```

It is off by default because pattern scanning has a hot-path cost and can
produce false positives. `DEFAULT_REDACTION_PATTERNS` is a curated set of
high-confidence secrets (bearer tokens, `key=value` secrets, Azure
connection-string keys / SAS `sig=`, passwords in `scheme://user:password@host`
URLs, AWS access-key IDs, GitHub tokens, JWTs);
patterns with a `keep` named group preserve a readable prefix (e.g. `token=`)
while masking only the value. You may also pass your own regex strings or
compiled patterns. Substitution failures never raise (see the design
principle that redaction failures are silent).

## DEFAULT_REDACTION_PATTERNS

::: azure_functions_logging.DEFAULT_REDACTION_PATTERNS

## configure_secure_redaction

::: azure_functions_logging.configure_secure_redaction

Apply after `setup_logging()` and exporter configuration. Pass `enabled=False`
to remove only package-owned secure filters from current handlers.

## attach_secure_redaction

::: azure_functions_logging.attach_secure_redaction

Use `configure_secure_redaction()` after startup setup, or this helper
for a handler created later. See [Secure production configuration](configuration.md#secure-production-configuration)
for fail-closed semantics, ordering, limits, and migration guidance.

## AttributeFlattenFilter

::: azure_functions_logging.AttributeFlattenFilter

### Usage Notes

- Opt-in only. Attach it to a handler/logger to flatten nested `dict` extras
  into dotted scalar keys (e.g. `order={"id": 1}` becomes `order.id=1`).
- Intended for OpenTelemetry pipelines, where nested `dict` attributes are
  silently dropped by the OTel SDK.
- Lists / heterogeneous arrays are left unchanged (emitted as-is under their
  dotted key). Flattening does **not** recurse into lists, so a
  list-of-dicts such as `items=[{"id": 1}]` is passed through verbatim rather
  than expanded into `items.0.id`.
- Non-string dict keys are skipped (they cannot form a queryable dotted path).
- On key collision — e.g. a nested `{"a": {"b": 1}}` and a literal
  `{"a.b": 2}` both mapping to `a.b` — the first value in iteration order wins
  and later collisions are dropped silently.

!!! warning "Attach to specific handlers, not the root logger blindly"
    This filter mutates the `LogRecord` in place, rewriting nested-`dict`
    attributes into new dotted-key attributes. Attach it only to the handlers
    that need flattened output (e.g. your OpenTelemetry handler). Installing it
    on the root logger changes the record schema for **every** downstream
    handler, which can surprise formatters that expect the original nested
    attribute.

```python
from azure_functions_logging import AttributeFlattenFilter

handler.addFilter(AttributeFlattenFilter())
```

## inject_context

::: azure_functions_logging.inject_context

### Usage Notes

- **Low-level API.** Prefer [`logging_context`](#logging_context) or [`with_context`](#with_context); use this only where a `with` block is impossible (middleware, framework hooks).
- Sets invocation metadata in context variables and returns `ContextTokens`.
- You **must** pass the tokens to [`restore_context`](#restore_context) in a `finally`; a bare call can leak context into the next invocation on a reused worker.
- Enables automatic cold start field in output.

### Example: Azure Function Entrypoint

```python
import azure.functions as func
from azure_functions_logging import get_logger, logging_context, setup_logging

setup_logging(format="json")
logger = get_logger(__name__)

app = func.FunctionApp()


@app.route(route="status")
def status(req: func.HttpRequest, context: func.Context) -> func.HttpResponse:
    with logging_context(context):
        logger.info("status request")
        return func.HttpResponse("ok")
```

### Example: Safe with Partial Context Object

```python
from azure_functions_logging import get_logger, logging_context, setup_logging

class PartialContext:
    invocation_id = "local-123"


setup_logging(format="json")
logger = get_logger("partial")

with logging_context(PartialContext()):
    logger.info("partial context accepted")
```

## with_context

::: azure_functions_logging.with_context

### Decorator Order and Shared Metadata

Apply `@with_context` directly below the trigger/route decorator and above any other
handler decorator that has its own signature requirements:

```python
@app.route(route="orders")
@with_context
def orders(req: func.HttpRequest, context: func.Context) -> func.HttpResponse: ...
```

- `@with_context` stores its payload under the `"logging"` key of the shared
  `_azure_functions_metadata` carrier and keeps every other namespace (for example an
  endpoint payload from a neighboring decorator) unchanged. The carrier is a new dict per
  wrapped handler, so handlers stay independent; the original function is not modified.
- The wrapper mirrors the handler signature, so a decorator applied outside it still binds
  the same parameters. If another decorator requires a specific signature or rewrites it,
  that decorator's requirement takes precedence: keep its documented position and make sure
  the wrapped handler still declares the `context` parameter.
- The `"logging"` key is also what lets sibling packages detect decorator order without
  importing this package. A sibling that expects `@with_context` to wrap it, such as
  `@validate_http`, may warn when it is applied above `@with_context`.
- Sync and async handlers behave the same way. Both are pinned by
  `tests/test_toolkit_metadata.py`.

## get_logging_metadata

::: azure_functions_logging.get_logging_metadata

### Usage Notes

- Returns the logging metadata dict attached by the `with_context` decorator, or `None` when the function was not decorated.
- Signature: `get_logging_metadata(func: Any) -> dict[str, Any] | None`.

### Example

```python
from azure_functions_logging import get_logging_metadata, with_context


@with_context
def handler(req, context=None):
    ...


metadata = get_logging_metadata(handler)
# -> {"version": 1, "context_param": "context"} or None if not decorated
```

## bind_context

::: azure_functions_logging.bind_context

### Usage Notes

- Works with plain `logging.getLogger(__name__)` loggers; `FunctionLogger` is an optional wrapper.
- Scoped, nestable, restored on exit (even on exceptions); isolated per asyncio task and per concurrent invocation.
- Threads do not inherit bindings; wrap callables with [`propagate_context`](#propagate_context) (opt-in).
- Precedence: explicit `extra=` and `FunctionLogger.bind()` > `setup_logging(extra_context_vars=...)` > `bind_context`. Reserved keys (`name`, `message`, built-in invocation fields, ...) are renamed `extra_<key>`, not dropped.
- Injection happens through the package `ContextFilter` (default) or the global record factory. A raw handler that has neither (for example one attached later without `setup_logging()`/secure reconciliation) is not guaranteed to receive the fields.

```python
import logging
from azure_functions_logging import bind_context, setup_logging

setup_logging()
logger = logging.getLogger(__name__)

with bind_context(order_id="A-42", tenant="demo"):
    logger.info("started")  # record carries order_id and tenant
```

## logging_context

::: azure_functions_logging.logging_context

## propagate_context

::: azure_functions_logging.propagate_context

### Usage Notes

- Binds the current invocation context to a callable so it can run on a
  `ThreadPoolExecutor` worker or a manually created `threading.Thread`, which
  `contextvars` do not reach on their own.
- Wrap **inside** the invocation, immediately before submitting the work; the
  context is snapshotted at wrap time.
- Pass `context=context` to also propagate the Azure worker's
  `thread_local_storage.invocation_id`; propagation failures are silent and never
  crash the caller.

### Example: ThreadPoolExecutor

```python
from concurrent.futures import ThreadPoolExecutor

import azure.functions as func
from azure_functions_logging import logging_context, propagate_context


def handler(req: func.HttpRequest, context: func.Context) -> func.HttpResponse:
    with logging_context(context):
        with ThreadPoolExecutor() as pool:
            future = pool.submit(propagate_context(do_work, context=context), payload)
            future.result()  # log records from do_work carry the invocation context
    return func.HttpResponse("ok")
```

## propagating_executor

::: azure_functions_logging.propagating_executor

## PropagatingExecutor

::: azure_functions_logging.PropagatingExecutor

### Usage Notes

- Ergonomic alternative to wrapping every callable with `propagate_context`:
  the executor auto-wraps each callable passed to `submit` / `map` at
  submission time, snapshotting the invocation context bound on the submitting
  thread.
- Propagation stays **explicit and opt-in at the executor boundary** — the
  library never monkeypatches `threading` / `concurrent.futures`. Work submitted
  to a plain executor is unaffected.
- `propagating_executor(pool)` wraps an existing executor; with no `pool` it
  creates and owns a new `ThreadPoolExecutor` from the forwarded keyword
  arguments (e.g. `max_workers=`).
- Pass `context=context` to also propagate the Azure worker's
  `thread_local_storage.invocation_id`; propagation failures never crash the
  caller.

### Example: propagating executor

```python
import azure.functions as func
from azure_functions_logging import logging_context, propagating_executor


def handler(req: func.HttpRequest, context: func.Context) -> func.HttpResponse:
    with logging_context(context):
        with propagating_executor(max_workers=4, context=context) as pool:
            # No per-submit propagate_context() needed — records from do_work
            # carry the invocation context.
            futures = [pool.submit(do_work, item) for item in payload]
            for future in futures:
                future.result()
    return func.HttpResponse("ok")
```

## reset_context

::: azure_functions_logging.reset_context

## restore_context

::: azure_functions_logging.restore_context

## ContextTokens

::: azure_functions_logging.ContextTokens

## End-to-End API Example

```python
import logging
import azure.functions as func
from azure_functions_logging import get_logger, logging_context, setup_logging

setup_logging(level=logging.INFO, format="json")
logger = get_logger(__name__)

app = func.FunctionApp()


@app.route(route="orders")
def orders(req: func.HttpRequest, context: func.Context) -> func.HttpResponse:
    with logging_context(context):
        req_logger = logger.bind(route="/orders", method=req.method)
        req_logger.info("orders request started")
        req_logger.info("orders request completed")
        return func.HttpResponse("ok")
```

## Cross-Reference

- [Getting Started](getting-started.md)
- [Configuration](configuration.md)
- [Usage Guide](usage.md)
- [Troubleshooting](troubleshooting.md)
## IsolatedHandler

::: azure_functions_logging.IsolatedHandler
    options:
      show_root_heading: true
      show_source: false
