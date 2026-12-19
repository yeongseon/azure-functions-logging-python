---
description: Configure invocation correlation in azure-functions-logging, choose an injection mode and preserve context across thread submissions. Platform mechanics now live in the neutral toolkit hub.
---

<a id="how-correlation-works"></a>

# Correlation usage and thread boundaries

The platform explanation has moved to
[How correlation works](https://yeongseon.dev/azure-functions-python/platform/how-correlation-works/).
This page keeps `azure-functions-logging` usage and the existing deep links;
it is not a second copy of the platform explanation.

Choosing between a decorator, scope, token or executor? Start with the
[API lifetime table](architecture.md#choose-an-api-by-lifetime).

## 1. Where `invocation_id` comes from

Read the neutral [invocation ID origin](https://yeongseon.dev/azure-functions-python/platform/how-correlation-works/#1-where-invocation_id-comes-from).

## 2. How it reaches your handler

For the SDK contract, see [how the ID reaches a handler](https://yeongseon.dev/azure-functions-python/platform/how-correlation-works/#2-how-it-reaches-your-handler).
After [setup](getting-started.md), bind the handler's context for the logging scope:

```python
with logging_context(context):
    logger.info("processing")  # record now carries context.invocation_id
```

## 3. Two ways the id lands on a record

Once the id is bound (via `logging_context`, `inject_context`, or `@with_context`), it is stored in a `contextvars.ContextVar` and copied onto each `LogRecord` by one of two mutually exclusive mechanisms:

| Mode | Mechanism | When to use |
| --- | --- | --- |
| Default | `ContextFilter` attached to existing handlers | Standard setup; handlers known at `setup_logging()` time |
| `use_record_factory=True` | Global `LogRecordFactory` injects at record creation | Handlers added *after* setup, or loggers that bypass the filter chain |

Both read the same bound context and produce the same `invocation_id` on the record — they differ only in *where* in the logging pipeline the injection happens. They are never combined (see [Architecture](architecture.md)).

## 4. Why background threads lose the id

For the Python context boundary and version/build differences, see
[why background threads lose the ID](https://yeongseon.dev/azure-functions-python/platform/how-correlation-works/#4-why-background-threads-lose-the-id).
Use the library helper explicitly when submitting invocation-scoped thread work:

```python
from concurrent.futures import ThreadPoolExecutor
from azure_functions_logging import logging_context, propagate_context

with logging_context(context):
    with ThreadPoolExecutor() as pool:
        pool.submit(propagate_context(do_work, context=context), payload)
```

`propagate_context()` binds the current invocation context to the callable so it stays correlated on the worker thread. This is opt-in and correlation-only; the library never monkeypatches `threading` / `concurrent.futures`. See [Troubleshooting: background-thread logs lose `invocation_id`](troubleshooting.md#background-thread-logs-lose-invocation_id).

### Anti-patterns

`propagate_context()` snapshots the invocation context **at the moment you call it**, so *when* and *where* you wrap matters:

1. **Do not build a wrapper once and reuse it across invocations.** The wrapper snapshots the invocation context at wrap time and re-applies that *same* snapshot on every call. Wrap once and reuse, and every later invocation's worker-thread records inherit the *first* invocation's `invocation_id`.

    ```python
    # WRONG: wrapped once, reused — freezes the first invocation's snapshot
    _worker = None

    def handler(req, context):
        global _worker
        with logging_context(context):
            if _worker is None:
                _worker = propagate_context(do_work, context=context)
            pool.submit(_worker, payload)  # carries the FIRST invocation's id forever
    ```

    Re-wrap **inside** each invocation, immediately before submitting the work, so every submission captures that invocation's live context.

2. **Do not wrap outside an active invocation context.** The wrapper snapshots the `contextvars` fields *as they are when you call `propagate_context()`*. Call it before `logging_context()` binds them (or after it has exited) and the snapshot is empty — the worker thread's records carry a blank `invocation_id` instead of inheriting the invocation's.

    ```python
    # WRONG: wrapped before the context is bound — captures an empty snapshot
    wrapped = propagate_context(do_work)
    with logging_context(context):
        pool.submit(wrapped, payload)  # records emit an empty invocation_id
    ```

!!! note "asyncio needs no helper"
    `propagate_context()` is for OS-thread work, not coroutines or tasks.
    See the [platform's task-context distinction](https://yeongseon.dev/azure-functions-python/platform/how-correlation-works/#4-why-background-threads-lose-the-id).

### Generators

With `@with_context`, a generator's context is applied on each resume and the caller's is restored at every `yield`; see [Context Around Sync and Async Generators](examples/generator_context.md) for a runnable, offline demonstration and its limits.

## 5. Relationship to Application Insights `operation_Id`

Read the neutral [invocation ID versus distributed-trace ID explanation](https://yeongseon.dev/azure-functions-python/platform/how-correlation-works/#5-relationship-to-application-insights-operation_id).
For this library's `activate_trace_context=True` option, required extra and
existing-handler/export boundaries, use the [OpenTelemetry guide](opentelemetry.md).
This library does not set or guarantee Application Insights `operation_Id`.
