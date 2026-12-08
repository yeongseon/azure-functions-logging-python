"""Native OpenTelemetry handler compatibility through the real setup + invocation path.

Runs against whichever *native* log handlers the installed OpenTelemetry provides:
the official ``opentelemetry-instrumentation-logging`` handler (0.61b0+) and the
SDK's ``opentelemetry.sdk._logs.LoggingHandler`` (present until SDK 1.46, which
removed it). A handler kind that is not installed is skipped, never required, so
the declared ``opentelemetry-api>=1.24`` floor stays a supported combination.

Exported attribute meaning pinned here:

* ``trace_id`` / ``span_id`` *attributes* are the Azure Functions host invocation
  context (hex strings written by ``ContextFilter``);
* the record's native ``trace_id`` / ``span_id`` belong to the *currently active*
  OpenTelemetry span, which is the host span unless a valid local span is active.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
import contextlib
import importlib
import io
import logging
from types import SimpleNamespace
from typing import Any

import pytest
from test_secure_setup import CANARY, clean_setup

pytest.importorskip("opentelemetry.sdk")

from opentelemetry import trace  # noqa: E402
from opentelemetry.sdk.trace import TracerProvider  # noqa: E402

from azure_functions_logging import (  # noqa: E402
    JsonFormatter,
    attach_secure_redaction,
    configure_secure_redaction,
    logging_context,
    setup_logging,
)
import azure_functions_logging._context as context_mod  # noqa: E402

__all__ = ["clean_setup"]

_HOST_TRACE = "a" * 32
_HOST_SPAN = "b" * 16
_TRACEPARENT = f"00-{_HOST_TRACE}-{_HOST_SPAN}-01"
_OTHER_TRACE = "c" * 32


def _attr(module: str, *names: str) -> Any:
    with contextlib.suppress(ImportError):
        mod = importlib.import_module(module)
        for name in names:
            if hasattr(mod, name):
                return getattr(mod, name)
    return None


def _instrumentation_handler() -> Any:
    return _attr("opentelemetry.instrumentation.logging.handler", "LoggingHandler")


def _sdk_handler() -> Any:
    with contextlib.suppress(Exception):
        import warnings

        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            return _attr("opentelemetry.sdk._logs", "LoggingHandler")
    return None


_HANDLERS: dict[str, Callable[[], Any]] = {
    "instrumentation": _instrumentation_handler,
    "sdk": _sdk_handler,
}


class _Pipeline:
    def __init__(self, handler_cls: Any) -> None:
        sdk_logs = _attr("opentelemetry.sdk.logs", "LoggerProvider") and "opentelemetry.sdk.logs"
        sdk_logs = sdk_logs or "opentelemetry.sdk._logs"
        export = importlib.import_module(f"{sdk_logs}.export")
        self.provider = importlib.import_module(sdk_logs).LoggerProvider()
        exporter_cls = _attr(
            f"{sdk_logs}.export", "InMemoryLogRecordExporter", "InMemoryLogExporter"
        )
        self.exporter = exporter_cls()
        self.provider.add_log_record_processor(export.SimpleLogRecordProcessor(self.exporter))
        self.handler = handler_cls(level=logging.NOTSET, logger_provider=self.provider)

    def records(self) -> list[Any]:
        return [item.log_record for item in self.exporter.get_finished_logs()]

    def last(self) -> Any:
        return self.records()[-1]


_AVAILABLE = sorted(kind for kind, find in _HANDLERS.items() if find() is not None)


@pytest.fixture(params=_AVAILABLE)
def pipeline(request: pytest.FixtureRequest) -> Iterator[_Pipeline]:
    built = _Pipeline(_HANDLERS[request.param]())
    yield built
    built.provider.shutdown()


def _ctx(invocation_id: str = "inv-1", trace_parent: str | None = _TRACEPARENT) -> Any:
    return SimpleNamespace(
        invocation_id=invocation_id,
        function_name="native_fn",
        trace_context=SimpleNamespace(trace_parent=trace_parent, trace_state=None),
    )


def _hex(value: int, width: int) -> str:
    return format(value, f"0{width}x")


@pytest.fixture
def root_with_native(pipeline: _Pipeline, monkeypatch: pytest.MonkeyPatch) -> _Pipeline:
    monkeypatch.setenv("PYTHON_ENABLE_OPENTELEMETRY", "true")
    monkeypatch.setattr(context_mod, "_cold_start", True)
    monkeypatch.setattr(context_mod, "get_host_instance_id", lambda: "host-7")
    logging.getLogger().addHandler(pipeline.handler)
    setup_logging()
    return pipeline


def test_native_record_exports_context_attributes_and_cold_start(
    root_with_native: _Pipeline,
) -> None:
    # Given a native handler on the root logger configured through setup_logging()
    log = logging.getLogger("native.attrs")
    # When two invocations and one record outside any invocation are logged
    with logging_context(_ctx("inv-1")):
        log.info("first %s", "call", extra={"order_id": "o-1"})
    with logging_context(_ctx("inv-2")):
        log.info("second")
    first, second = root_with_native.records()
    # Then native records carry body, context, cold_start (True then False) and caller extras
    assert first.body == "first call"
    a1 = dict(first.attributes)
    assert (a1["invocation_id"], a1["function_name"], a1["order_id"]) == (
        "inv-1",
        "native_fn",
        "o-1",
    )
    assert a1["cold_start"] is True
    assert a1["host_instance_id"] == "host-7"
    a2 = dict(second.attributes)
    assert (a2["invocation_id"], a2["cold_start"]) == ("inv-2", False)


def test_record_outside_invocation_has_no_stale_context(root_with_native: _Pipeline) -> None:
    # Given a finished invocation
    with logging_context(_ctx(), activate_trace_context=True):
        logging.getLogger("native.stale").info("inside")
    # When a record is logged afterwards
    logging.getLogger("native.stale").info("outside")
    outside = root_with_native.last()
    # Then no invocation values or native trace ids leak into it
    attrs = dict(outside.attributes)
    assert attrs.get("invocation_id") is None
    assert attrs.get("trace_id") is None
    assert attrs.get("cold_start") is None
    assert outside.trace_id in (0, None)


def test_unset_context_never_recurses_and_stays_none_for_other_handlers(
    root_with_native: _Pipeline,
) -> None:
    # Given a native handler plus a caller handler that formats the record
    seen: list[Any] = []

    class _Capture(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            seen.append(record)

    capture = _Capture()
    root = logging.getLogger()
    root.addHandler(capture)
    setup_logging()
    # When a record is logged outside any invocation (SDK < 1.33 used to RecursionError, #762)
    logging.getLogger("native.unset").info("outside")
    # Then the native export omits the None placeholders ...
    attrs = dict(root_with_native.last().attributes)
    assert "invocation_id" not in attrs and "trace_id" not in attrs
    # ... while the public record contract (None, not missing) holds for other handlers
    (record,) = seen
    assert record.invocation_id is None
    assert record.trace_id is None


def _fake_otel_handler_cls(received: list[Any], overrides_handle: bool) -> type[logging.Handler]:
    class _Fake(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            received.append(record)

    if overrides_handle:

        def handle(self: logging.Handler, record: logging.LogRecord) -> bool:
            return logging.Handler.handle(self, record)

        _Fake.handle = handle  # type: ignore[method-assign]
    _Fake.__module__ = "opentelemetry.fake"
    return _Fake


@pytest.mark.parametrize("overrides_handle", [False, True])
def test_guard_emits_copy_and_leaves_shared_record_untouched(
    clean_setup: Any, overrides_handle: bool
) -> None:
    # Given an OTel-module handler whose emit observes the shared record's state
    received: list[Any] = []
    handler = _fake_otel_handler_cls(received, overrides_handle)()
    shared: list[Any] = []
    during_emit: list[Any] = []

    class _Probe(logging.Filter):
        def filter(self, record: logging.LogRecord) -> bool:
            shared.append(record)
            return True

    handler.addFilter(_Probe())
    inner = handler.emit

    def emit(record: logging.LogRecord) -> None:
        # another thread holding the original would see this
        during_emit.append("invocation_id" in shared[0].__dict__)
        inner(record)

    handler.emit = emit  # type: ignore[method-assign]
    logging.getLogger().addHandler(handler)
    setup_logging()
    # When a record with unset context is logged
    logging.getLogger("guard.copy").info("x")
    # Then the handler got a copy without None attrs, the original kept them throughout
    (seen,) = received
    assert "invocation_id" not in seen.__dict__
    assert seen is not shared[0]
    assert during_emit == [True]
    assert shared[0].invocation_id is None


def test_host_context_alone_is_native_and_attribute_correlation(
    root_with_native: _Pipeline,
) -> None:
    # Given/When a host traceparent and no local span
    with logging_context(_ctx(), activate_trace_context=True):
        logging.getLogger("native.host").info("hello")
    rec = root_with_native.last()
    # Then native ids and host attributes agree on the host span
    assert (_hex(rec.trace_id, 32), _hex(rec.span_id, 16)) == (_HOST_TRACE, _HOST_SPAN)
    attrs = dict(rec.attributes)
    assert (attrs["trace_id"], attrs["span_id"]) == (_HOST_TRACE, _HOST_SPAN)


@pytest.mark.parametrize("same_trace", [True, False])
def test_valid_local_span_keeps_native_ids_while_attributes_stay_host(
    root_with_native: _Pipeline, same_trace: bool
) -> None:
    # Given a real local span that is active before the invocation context is entered
    tracer = TracerProvider().get_tracer("native-test")
    remote = trace.NonRecordingSpan(
        trace.SpanContext(
            int(_HOST_TRACE if same_trace else _OTHER_TRACE, 16),
            int("d" * 16, 16),
            is_remote=True,
            trace_flags=trace.TraceFlags(1),
        )
    )
    parent = trace.set_span_in_context(remote)
    with tracer.start_as_current_span("local", context=parent) as span:
        local = span.get_span_context()
        with logging_context(_ctx(), activate_trace_context=True):
            logging.getLogger("native.local").info("in span")
            assert trace.get_current_span().get_span_context().span_id == local.span_id
    rec = root_with_native.last()
    # Then the valid active local span is not overwritten (native ids stay local)
    assert (rec.trace_id, rec.span_id) == (local.trace_id, local.span_id)
    # And the host invocation context remains available as attributes
    attrs = dict(rec.attributes)
    assert (attrs["trace_id"], attrs["span_id"]) == (_HOST_TRACE, _HOST_SPAN)
    assert (_hex(local.trace_id, 32) == _HOST_TRACE) is same_trace
    assert local.span_id != int(_HOST_SPAN, 16)


def test_next_invocation_without_trace_context_gets_no_previous_ids(
    root_with_native: _Pipeline,
) -> None:
    log = logging.getLogger("native.leak")
    with logging_context(_ctx("inv-1"), activate_trace_context=True):
        log.info("with trace")
    with logging_context(_ctx("inv-2", trace_parent=None), activate_trace_context=True):
        log.info("without trace")
    rec = root_with_native.last()
    attrs = dict(rec.attributes)
    assert attrs["invocation_id"] == "inv-2"
    assert attrs.get("trace_id") is None
    assert attrs.get("span_id") is None
    assert rec.trace_id in (0, None)


def test_setup_is_idempotent_and_exports_each_record_once(
    root_with_native: _Pipeline,
) -> None:
    # Given a caller stdout handler next to the native one, set up repeatedly
    stream = io.StringIO()
    stdout = logging.StreamHandler(stream)
    stdout.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.addHandler(stdout)
    otel_logs = importlib.import_module(
        "opentelemetry.logs"
        if _attr("opentelemetry.logs", "get_logger_provider")
        else "opentelemetry._logs"
    )
    provider_before = otel_logs.get_logger_provider()
    tracer_before = trace.get_tracer_provider()
    for _ in range(3):
        setup_logging()
    handlers = root.handlers[:]
    # When one record is emitted
    with logging_context(_ctx()):
        logging.getLogger("native.dedupe").info("exactly-one-marker")
    # Then caller/host handlers are kept, filters are not duplicated, and each sink sees it once
    assert handlers == root.handlers
    assert root_with_native.handler in handlers and stdout in handlers
    for handler in (root_with_native.handler, stdout):
        assert len([f for f in handler.filters if type(f).__name__ == "ContextFilter"]) == 1
    assert len(root_with_native.records()) == 1
    assert stream.getvalue().count("exactly-one-marker") == 1
    assert "inv-1" in stream.getvalue()
    # And setup never installed an OTel provider as a side effect
    assert otel_logs.get_logger_provider() is provider_before
    assert trace.get_tracer_provider() is tracer_before


@pytest.mark.parametrize("late", [False, True])
def test_secure_redaction_reaches_no_native_export(
    pipeline: _Pipeline, late: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PYTHON_ENABLE_OPENTELEMETRY", "true")
    root = logging.getLogger()
    if late:
        setup_logging()
        configure_secure_redaction()
        attach_secure_redaction(pipeline.handler)
        root.addHandler(pipeline.handler)
    else:
        root.addHandler(pipeline.handler)
        setup_logging()
        configure_secure_redaction()
    with logging_context(_ctx(), activate_trace_context=True):
        try:
            raise ValueError(f"password={CANARY}")
        except ValueError:
            logging.getLogger("native.secure").exception(
                "Bearer %s", CANARY, extra={"token": CANARY, "safe": "ok"}
            )
    (rec,) = pipeline.records()
    assert CANARY not in repr((rec.body, dict(rec.attributes)))
    assert dict(rec.attributes)["safe"] == "ok"
    assert dict(rec.attributes)["invocation_id"] == "inv-1"
