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
import importlib.metadata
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


def _sdk_version() -> tuple[int, ...]:
    return tuple(
        int(part) for part in importlib.metadata.version("opentelemetry-sdk").split(".")[:2]
    )


def _is_sdk_handler(pipe: Any) -> bool:
    return type(pipe.handler).__module__.startswith("opentelemetry.sdk")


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


def _require_none_attributes_accepted(pipe: _Pipeline) -> None:
    """Skip where the SDK handler cannot export ContextFilter's ``None`` placeholders.

    ``opentelemetry.sdk._logs.LoggingHandler`` before SDK 1.33 logs a warning for every
    ``None`` attribute; that warning reaches the same root handler, whose filter adds
    ``None`` attributes again, so emission recurses until ``RecursionError``.
    """
    if _is_sdk_handler(pipe) and _sdk_version() < (1, 33):
        pytest.skip("SDK handler before 1.33 recurses on None attributes (see issue #762)")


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
    _require_none_attributes_accepted(root_with_native)
    # When a record is logged afterwards
    logging.getLogger("native.stale").info("outside")
    outside = root_with_native.last()
    # Then no invocation values or native trace ids leak into it
    attrs = dict(outside.attributes)
    assert attrs.get("invocation_id") is None
    assert attrs.get("trace_id") is None
    assert attrs.get("cold_start") is None
    assert outside.trace_id in (0, None)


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
    _require_none_attributes_accepted(root_with_native)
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
