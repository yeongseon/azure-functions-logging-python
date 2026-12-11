---
description: Configure invocation context, structured JSON, redaction, sampling, correlation, and handler behavior for local and Azure Functions logging.
---

# Usage Guide

This guide covers practical, production-oriented usage of `azure-functions-logging` across local development and Azure Functions runtime deployment.

## Quick Baseline

Start every project with this structure:

```python
from azure_functions_logging import get_logger, setup_logging

setup_logging()
logger = get_logger(__name__)
```

From here, add JSON output, context injection, and binding based on your environment and observability needs.

Choose context helpers using the [API lifetime table](architecture.md#choose-an-api-by-lifetime).
The [Quickstart](getting-started.md) is the minimal published-package path;
this guide adds application configuration, not an exporter.

## 1) Basic Setup

### Local Development Defaults

```python
from azure_functions_logging import get_logger, setup_logging

setup_logging()
logger = get_logger(__name__)

logger.info("application started")
```

Default behavior:

- Level is `INFO`.
- Format is `color`.
- Setup is idempotent.

### Explicit Level Configuration

```python
import logging
from azure_functions_logging import get_logger, setup_logging

setup_logging(level=logging.DEBUG)
logger = get_logger("demo")

logger.debug("debug event")
logger.info("info event")
```

### Explicit Logger Targeting

```python
from azure_functions_logging import get_logger, setup_logging

setup_logging(logger_name="payments")
logger = get_logger("payments.http")
logger.info("named logger configured")
```

!!! tip
    If your application is small to medium-sized, root logger setup with `logger_name=None` is the simplest and safest default.

## 2) JSON Output for Production

Use JSON when logs are consumed by systems, not just humans.

```python
import logging
from azure_functions_logging import get_logger, setup_logging

setup_logging(level=logging.INFO, format="json")
logger = get_logger("orders")

logger.info("service started", service="orders", region="eastus")
```

Typical JSON event shape:

```json
{"timestamp":"...","level":"INFO","logger":"orders","message":"service started","invocation_id":null,"function_name":null,"trace_id":null,"span_id":null,"cold_start":null,"host_instance_id":"0d1f2a3b4c5d","exception":null,"extra":{"service":"orders","region":"eastus"}}
```

JSON best practices:

- Keep `message` short and stable.
- Put event dimensions in structured keys.
- Use stable key naming conventions (`tenant_id`, `request_id`, `operation`).

## 3) Attaching Invocation Context in Azure Functions

Wrap each handler body in `with logging_context(context):`.

```python
import azure.functions as func
from azure_functions_logging import JsonFormatter, get_logger, logging_context, setup_logging

setup_logging(functions_formatter=JsonFormatter())
logger = get_logger(__name__)

app = func.FunctionApp()


@app.route(route="hello")
def hello(req: func.HttpRequest, context: func.Context) -> func.HttpResponse:
    with logging_context(context):
        logger.info("request started")
        return func.HttpResponse("ok")
```

!!! note
    On Azure host-managed handlers, `setup_logging(format="json")` is ignored — you must pass `functions_formatter=JsonFormatter()`. `format="json"` applies only to local/standalone scripts.

Fields populated from context:

- `invocation_id`
- `function_name`
- `trace_id`
- `span_id`
- `cold_start`
- `host_instance_id`

Why it matters:

- Correlates all logs for one invocation.
- Improves debugging and incident triage.
- Requires no manual propagation across call chains.

## 4) Context Binding with `FunctionLogger.bind()`

Use `bind()` for request-scoped keys that should appear on many events.

```python
from azure_functions_logging import get_logger

logger = get_logger("checkout")
request_logger = logger.bind(request_id="r-1", user_id="u-1")

request_logger.info("validate cart")
request_logger.info("authorize payment")
request_logger.info("create order")
```

Binding behavior:

- Immutable: original logger unchanged.
- Merge-friendly: chaining adds keys.
- Predictable: no hidden global mutable context.

For request-scoped fields that should end with a `with` block instead of travelling with a logger object, see [Nested Context Binding](examples/nested_context_binding.md#loggerbind-versus-scoped-context).

### Chaining Example

```python
base = get_logger("api")
l1 = base.bind(tenant_id="tenant-a")
l2 = l1.bind(operation="import")
l2.info("import started")
```

### Clearing Bound Context

```python
bound = get_logger("demo").bind(session_id="s-123")
bound.info("before clear")
bound.clear_context()
bound.info("after clear")
```

!!! warning
    Do not store request-scoped bound loggers as module-level singletons. Create them per invocation.

## 5) Cold Start Detection

Cold start is automatic and exposed in logs through `cold_start`.

Behavior:

- First invocation after process startup: `cold_start=True`
- Subsequent invocations in same process: `cold_start=False`

No manual state tracking needed.

!!! note "What `cold_start` actually measures"
    `cold_start=True` means *the first invocation observed by this Python worker process after module load*. It is **not** a platform-level cold start metric and does not correspond to App Service plan / instance allocation cold starts reported by Azure Functions metrics. The flag is process-global and flips back to `False` after the first `inject_context()` call on the worker.

### Worker instance identification

In scale-out, Azure Functions spreads invocations across multiple worker instances. Every log record carries `host_instance_id` so you can attribute logs to the specific worker that produced them.

The value is resolved once per worker process (cached, and recomputed per PID so forked workers get their own identity) from the first non-empty source in this order:

1. `WEBSITE_INSTANCE_ID`
2. `WEBSITE_POD_NAME`
3. `CONTAINER_NAME`
4. `socket.gethostname()`

This mirrors the Azure Functions host's own instance-id logic (`EnvironmentExtensions.GetInstanceId`) and the OpenTelemetry Azure resource detector's `faas.instance` precedence. `WEBSITE_INSTANCE_ID` is present on App Service / Dedicated / Elastic Premium / Windows Consumption, but is typically absent on Linux/Flex Consumption and container-based hosting (Container Apps), where `WEBSITE_POD_NAME` / `CONTAINER_NAME` are used instead. `socket.gethostname()` is a last-resort fallback so local and non-Azure runs still get a value; if every source fails, the field is `null`.

!!! note "Relationship to Application Insights `cloud_RoleInstance`"
    `host_instance_id` is a best-effort worker-instance identifier. It is **complementary to, but not guaranteed equal to,** Application Insights' `cloud_RoleInstance`. Because the hostname fallback can surface a container/machine name, operators should be aware the field may contain infrastructure hostnames.

!!! warning "`host_instance_id` is a reserved key"
    When `setup_logging(use_record_factory=True)` is active, `host_instance_id` is a reserved LogRecord attribute (like the other context fields). Passing it via `extra=` to a stdlib logger raises `KeyError` — choose a different key name.

### Example with Duration

```python
import time
from azure_functions_logging import get_logger

logger = get_logger("perf")

start = time.perf_counter()
# handler logic
duration_ms = int((time.perf_counter() - start) * 1000)
logger.info("request completed", duration_ms=duration_ms)
```

In JSON mode, this allows easy latency split by cold vs warm path.

## 6) host.json Conflict Awareness

In Azure/Core Tools contexts, host-level log policy can suppress app logs.

If host defaults are stricter than your configured level, the package emits a warning to surface this mismatch.

Potential conflict example:

```json
{
  "logging": {
    "logLevel": {
      "default": "Warning"
    }
  }
}
```

If app setup is `INFO`, lower-severity events can be hidden by host policy.

Recommended baseline:

```json
{
  "logging": {
    "logLevel": {
      "default": "Information"
    }
  }
}
```

## 7) Environment Behavior

`setup_logging()` chooses behavior by runtime detection.

### Local standalone execution

- Sets logger level.
- Adds stream handler if missing.
- Installs context filter (skipped when `use_record_factory=True`; the global LogRecordFactory injects context instead).
- Applies selected formatter.

### Azure Functions / Core Tools

- Does not add handlers.
- Installs context filter for metadata enrichment (skipped when `use_record_factory=True`; the global LogRecordFactory injects context instead).
- Leaves host handler pipeline intact.

This design prevents duplicate logs in runtime-managed environments.

## 8) Complete End-to-End Pattern

### Safe trigger metadata

Select fields explicitly inside your invocation. These handler-body fragments use
the public [HTTP request](https://learn.microsoft.com/en-us/python/api/azure-functions/azure.functions.httprequest?view=azure-python),
[Storage Queue message](https://learn.microsoft.com/en-us/python/api/azure-functions/azure.functions.queuemessage?view=azure-python)
and [timer request](https://learn.microsoft.com/en-us/python/api/azure-functions/azure.functions.timerrequest?view=azure-python)
SDK types. Keep your existing trigger decorators and binding configuration;
these are not three new example apps.

| Trigger | Explicit fields | Missing values and exclusions |
| --- | --- | --- |
| HTTP | Allowlisted `req.method`, fixed route label | Map unknown methods to `OTHER`; never capture URL/query, headers, body or route parameters. |
| Storage Queue | `msg.id` when policy permits | Omit a missing/empty ID; never log `get_body()`, `get_json()` or `pop_receipt`. IDs may still be sensitive or high-cardinality. |
| Timer | Boolean `timer.past_due`, fixed job label | SDK exposes `past_due`, not a guaranteed schedule/status dictionary. Do not introspect arbitrary attributes. |

#### Published 0.16.0: bind a per-invocation logger

Keep the same explicit field selection for each trigger and create a bound logger
inside the invocation. These handler-body fragments run on the published wheel;
use the startup setup above and your existing trigger bindings:

```python
import azure.functions as func

from azure_functions_logging import get_logger, logging_context

logger = get_logger(__name__)


def http_metadata(req: func.HttpRequest, context: func.Context) -> None:
    allowed = {"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"}
    method = req.method if req.method in allowed else "OTHER"
    with logging_context(context):
        invocation_logger = logger.bind(trigger="http", method=method, route="orders")
        invocation_logger.info("request accepted")


def queue_metadata(msg: func.QueueMessage, context: func.Context) -> None:
    fields = {"message_id": msg.id} if msg.id else {}
    with logging_context(context):
        invocation_logger = logger.bind(trigger="queue", **fields)
        invocation_logger.info("message accepted")


def timer_metadata(timer: func.TimerRequest, context: func.Context) -> None:
    with logging_context(context):
        invocation_logger = logger.bind(
            trigger="timer", job="daily-summary", past_due=timer.past_due
        )
        invocation_logger.info("timer fired")
```

#### Source-only alternative: scoped binding

!!! warning "Not runnable on published 0.16.0"
    `bind_context` exists in source but **not** in the published 0.16.0 wheel.
    The scoped version below requires a release that exports it. On 0.16.0,
    use the `logger.bind()` alternative; it enriches that logger only, not
    third-party records. Do not catch a missing import and silently change semantics.

```python
import azure.functions as func

from azure_functions_logging import bind_context, get_logger, logging_context

logger = get_logger(__name__)  # Use the startup setup shown above.


def http_metadata(req: func.HttpRequest, context: func.Context) -> None:
    allowed = {"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"}
    method = req.method if req.method in allowed else "OTHER"
    with logging_context(context), bind_context(trigger="http", method=method, route="orders"):
        logger.info("request accepted")


def queue_metadata(msg: func.QueueMessage, context: func.Context) -> None:
    fields = {"message_id": msg.id} if msg.id else {}
    with logging_context(context), bind_context(trigger="queue", **fields):
        logger.info("message accepted")


def timer_metadata(timer: func.TimerRequest, context: func.Context) -> None:
    with logging_context(context):
        with bind_context(trigger="timer", job="daily-summary", past_due=timer.past_due):
            logger.info("timer fired")
```

With standalone JSON setup and a synthetic `msg.id="demo-message"`, the event's
`extra` contains `{"trigger": "queue", "message_id": "demo-message"}`. An absent
ID leaves only `{"trigger": "queue"}`. HTTP emits, for example,
`{"trigger": "http", "method": "GET", "route": "orders"}`; timer emits
`{"trigger": "timer", "job": "daily-summary", "past_due": false}`.
These are application fields, **not**
native OTel `faas.*` or messaging semantic attributes; no resource/span mapping
or trigger introspection is installed. `bind_context` restores outer values
even after an exception; a bound logger must be discarded after the invocation.

Verification is offline only: synthetic HTTP requests, public `QueueMessage`
objects (with and without an ID), and a `TimerRequest` implementation with
`past_due=True/False`. This does not certify live trigger delivery. Service Bus,
Event Hubs, Blob, Cosmos DB and other trigger-specific metadata are not covered.
Redaction remains opt-in: review your allowed fields and configure every output
handler using the [security guidance](security.md).

### HTTP response without payload capture

```python
import json
import logging
import azure.functions as func
from azure_functions_logging import JsonFormatter, get_logger, logging_context, setup_logging

setup_logging(level=logging.INFO, functions_formatter=JsonFormatter())
logger = get_logger(__name__)

app = func.FunctionApp()


@app.route(route="process")
def process(req: func.HttpRequest, context: func.Context) -> func.HttpResponse:
    with logging_context(context):
        request_logger = logger.bind(method=req.method, route="/process")
        request_logger.info("request received")

        try:
            result = {"status": "ok"}
            request_logger.info("request completed", status="success")
            return func.HttpResponse(json.dumps(result), mimetype="application/json")
        except Exception:
            request_logger.exception("request failed")
            return func.HttpResponse("internal error", status_code=500)
```

## 9) Advanced Patterns

### A) Suppress Noisy Dependency Logs

```python
import logging
from azure_functions_logging import setup_logging

setup_logging(level=logging.INFO, format="json")

logging.getLogger("urllib3").setLevel(logging.WARNING)
logging.getLogger("azure.core.pipeline.policies.http_logging_policy").setLevel(logging.WARNING)
```

### B) Feature Flags in Logs

```python
feature_logger = get_logger("features").bind(feature="recommendations", version="v2")
feature_logger.info("feature evaluated", outcome="enabled")
```

### C) Operation Timing

```python
import time

op_logger = get_logger("timing").bind(operation="sync")
start = time.perf_counter()
# ... work ...
elapsed_ms = int((time.perf_counter() - start) * 1000)
op_logger.info("operation finished", elapsed_ms=elapsed_ms)
```

## 10) Operational Checklist

Before production rollout:

- `setup_logging()` called once in startup path.
- `format="json"` enabled where logs are machine-consumed.
- Handler body wrapped in `with logging_context(context):`.
- Request-level metadata attached through `bind()`.
- `host.json` defaults reviewed against required visibility.
- Dependency logger noise controlled with explicit levels.

## 11) Common Pitfalls

- Multiple setup owners in the same process.
- Missing `with logging_context(context):` wrapper before the first log event.
- Expecting app-level level to override restrictive host policy.
- Reusing one bound logger across unrelated invocations.
- Emitting unstructured free-text fields that are hard to query.

## 12) Where to Go Next

- [Getting Started](getting-started.md)
- [Configuration](configuration.md)
- [Basic Setup Example](examples/basic_setup.md)
- [JSON Output Example](examples/json_output.md)
- [Context Injection Example](examples/context_injection.md)
- [Context Binding Example](examples/context_binding.md)
- [Cold Start Detection Example](examples/cold_start_detection.md)
- [API Reference](api.md)
- [Troubleshooting](troubleshooting.md)
