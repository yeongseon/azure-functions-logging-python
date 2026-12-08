"""Logging setup and environment detection."""

from __future__ import annotations

from collections.abc import Callable
import contextvars
import logging
import os
from pathlib import Path
import threading
from typing import Any
import warnings
import weakref

from ._context import (
    ContextFilter,
    _install_context_factory,
    _register_entry_hook,
    _uninstall_context_factory,
    _validate_extra_context_vars,
    set_default_trace_context_activation,
)
from ._formatter import ColorFormatter
from ._host_config import (
    _guard_otel_none_attributes,
    _is_otel_logging_handler,
    warn_host_json_level_conflict,
    warn_otel_logging_misconfig,
)
from ._json_formatter import JsonFormatter

# Track configured logger names to ensure per-logger idempotency (local mode).
_configured_loggers: set[str | None] = set()
_configured_lock = threading.Lock()

# Azure mode: track which handlers have been configured for a given call
# signature. Keyed by (logger_name, use_record_factory) so that a later call
# with different factory semantics gets its own ContextFilter instance.
# WeakSet is used for handlers so stale references are cleaned up automatically
# when the host replaces a handler — preventing both false 'already configured'
# hits from id reuse and unbounded set growth in long-lived workers.
_AzureStateKey = tuple[str | None, bool]
_AzureStateValue = tuple[ContextFilter | None, weakref.WeakSet[logging.Handler]]
_azure_state: dict[_AzureStateKey, _AzureStateValue] = {}
_owned_factory: Callable[..., logging.LogRecord] | None = None


def _remove_context_filters(logger: logging.Logger) -> None:
    """Remove all package-owned ContextFilter instances from *logger* and its handlers.

    Uses ``type(f) is ContextFilter`` so user subclasses with additional behaviour
    are preserved.
    """
    for f in tuple(logger.filters):
        if type(f) is ContextFilter:
            logger.removeFilter(f)
    for handler in logger.handlers:
        for f in tuple(handler.filters):
            if type(f) is ContextFilter:
                handler.removeFilter(f)


def _reconcile_azure_handlers() -> None:
    """Give handlers registered after ``setup_logging()`` the package ``ContextFilter``.

    Runs at invocation entry. Only root handlers not already tracked in the weak
    per-signature state are touched, so repeated entry never duplicates filters.
    Formatters are never changed here (a third-party formatter is not overwritten);
    the record-factory strategy attaches no filter at all.
    """
    if not _is_functions_environment():
        return
    with _configured_lock:
        for context_filter, configured in tuple(_azure_state.values()):
            if context_filter is None:
                continue
            for handler in tuple(logging.getLogger().handlers):
                if handler in configured:
                    continue
                if context_filter not in handler.filters:
                    handler.addFilter(context_filter)
                _guard_otel_none_attributes(handler)
                configured.add(handler)


_register_entry_hook(10, _reconcile_azure_handlers)


def _is_functions_environment() -> bool:
    """Check if running inside Azure Functions (hosted or Core Tools)."""
    return bool(os.environ.get("FUNCTIONS_WORKER_RUNTIME"))


def setup_logging(
    *,
    level: int = logging.INFO,
    format: str = "color",
    logger_name: str | None = None,
    functions_formatter: logging.Formatter | None = None,
    host_json_path: Path | str | None = None,
    use_record_factory: bool = False,
    extra_context_vars: dict[str, contextvars.ContextVar[Any]] | None = None,
    activate_trace_context: bool | None = None,
) -> None:
    """Configure logging for the current environment.
    Behavior depends on the detected environment:

    - **Azure / Core Tools** (``use_record_factory=False``, default): Installs
      ``ContextFilter`` on the root logger's existing handlers **and** on the
      root logger itself (so records emitted directly on the root logger also
      carry context fields; note this does not cover records that merely
      propagate up from named child loggers — those are filtered only by the
      handler-level filters). Does NOT add new handlers or modify the root
      logger level (respects ``host.json`` configuration). If
      ``functions_formatter`` is provided, it is applied to every root handler
      before the filter is added.
      When ``use_record_factory=True``, no ``ContextFilter`` is attached;
      context injection happens via the global ``LogRecordFactory`` instead.
    - **Standalone local development**: Adds a ``StreamHandler`` with
      ``ColorFormatter`` or ``JsonFormatter`` to the specified logger
      (or root logger if ``logger_name`` is None). Sets the level.
      Pass an explicit ``logger_name`` to avoid modifying the root logger;
      when a handler is added to a named logger this way, its
      ``propagate`` flag is set to ``False`` so records are not also emitted
      by an ancestor (e.g. root) handler, which would double-log.

    **Reconfiguration (calling ``setup_logging()`` more than once).**
    Repeat calls are safe and never double-install filters or handlers. The
    exact contract depends on the detected environment:

    - **Standalone local mode** is fully idempotent per ``logger_name``: state
      is tracked in a process-wide set, so the *first* call for a given
      ``logger_name`` wins and later calls for that same name return early —
      ``level``, ``format``, and the added handler are applied only once.
      Configure a different ``logger_name`` to set up an additional logger.
    - **Azure / Core Tools mode** is idempotent per
      ``(logger_name, use_record_factory)`` at the *handler* level: each root
      handler is given the ``ContextFilter`` (and ``functions_formatter``, if
      supplied) exactly once, tracked by a ``WeakSet``. Repeat calls therefore
      *recover* by picking up any handlers the host attached after the previous
      call, without duplicating filters. The root logger's level and handler
      list are never modified (``host.json`` owns the level).

    **Strategy lifetime.** ``use_record_factory`` selects a process-wide strategy.
    Reconfigure only while application logging is quiescent, not per invocation.
    Enabling the factory removes exact package-owned ``ContextFilter`` instances
    from all registered loggers/handlers, preserving user subclasses. Switching
    back restores the preceding factory only if our factory is still the active
    global factory, then configures filters on the selected target. Configure
    other standalone targets again after switching back. If another library
    replaces or wraps our factory, reconfiguration raises ``RuntimeError`` before
    changing anything; restore our factory through that library's teardown first.
    A bare call selects filter mode too. Keep passing ``use_record_factory=True``
    on repeated setup calls if creation-time snapshots are required.

    **Switching ``activate_trace_context``.** A bare ``setup_logging()`` (the
    default ``activate_trace_context=None``) leaves the previously configured
    activation default untouched; pass ``True``/``False`` to change it.

    Args:
        level: Logging level for local development. Ignored in Azure/Core Tools.
        format: Log output format for local development. Supported values are
            ``"color"`` (default) and ``"json"``. Ignored when
            ``functions_formatter`` is provided. In Azure/Core Tools, passing
            ``format="json"`` without ``functions_formatter`` emits a warning.
        logger_name: Optional logger name to configure. When None, configures
            the root logger (local dev) or installs filter on root handlers (Azure).
            In Azure/Core Tools mode it is **not** a target: root handlers are
            always the ones configured and the name only keys setup bookkeeping.
        functions_formatter: Optional custom formatter applied to all root
            handlers when running inside Azure/Core Tools. Useful for
            injecting a custom JSON formatter or third-party formatter
            without losing ContextFilter integration.
        host_json_path: Optional explicit path to a ``host.json`` file used by
            the host-level conflict warning. When ``None`` (default),
            ``host.json`` is auto-discovered by walking up from the current
            working directory (bounded). Pass an explicit path to disable
            auto-discovery in environments where it might pick the wrong file.
        use_record_factory: When True, install the global ``LogRecordFactory``
            so context fields are injected at LogRecord creation time and are
            preserved through queued, delayed, or cross-thread handling. When
            this option is enabled, ``ContextFilter`` is **not** attached to
            handlers, because the global ``LogRecordFactory`` would be
            overwritten by the filter at handler dispatch time. Defaults to
            False to preserve the existing handler-filter-only behavior.
            See how correlation works, injection modes:
            https://yeongseon.dev/azure-functions-python/logging/how-correlation-works/#3-two-ways-the-id-lands-on-a-record
        extra_context_vars: Optional mapping of ``field_name -> ContextVar``
            whose current values are copied onto each LogRecord, alongside the
            built-in context fields. Field names must not collide with the
            built-in fields (raises ``ValueError`` otherwise). Applies to both
            injection strategies: the default ``ContextFilter`` and the global
            ``LogRecordFactory`` (``use_record_factory=True``).
        activate_trace_context: Sets the process-wide default that
            ``logging_context`` and ``with_context`` consult to attach the
            host's W3C trace context (via OpenTelemetry) — making OTel log
            records inherit the host span's ``trace_id``/``span_id``. Requires
            the ``[otel]`` extra; degrades to a silent no-op when OpenTelemetry
            is not installed. ``True``/``False`` force the default on/off. The
            default ``None`` leaves the stored default unchanged (which itself
            defaults to ``False`` — activation is strictly opt-in). A per-call
            ``activate_trace_context`` argument overrides this default.

    .. warning::

        ``use_record_factory=True`` modifies the **global**
        ``logging.LogRecordFactory``, which affects all loggers in the process
        (including third-party libraries). The four context field names
        (``invocation_id``, ``function_name``, ``trace_id``, ``cold_start``)
        become reserved LogRecord attributes — passing them via ``extra=`` to
        stdlib loggers will raise ``KeyError``. Prefer :class:`FunctionLogger`
        (which sanitizes ``extra`` keys automatically) when this option is on.
    """
    if format not in {"color", "json"}:
        msg = "format must be 'color' or 'json'"
        raise ValueError(msg)

    global _owned_factory
    _validate_extra_context_vars(extra_context_vars)
    with _configured_lock:
        current = logging.getLogRecordFactory()
        if _owned_factory is not None and current is not _owned_factory:
            raise RuntimeError(
                "LogRecordFactory changed after setup; restore the package-owned factory "
                "before reconfiguring context injection"
            )
        if use_record_factory:
            enabling = _owned_factory is None
            _install_context_factory(extra_context_vars)
            _owned_factory = logging.getLogRecordFactory()
            for logger in (logging.getLogger(), *tuple(logging.Logger.manager.loggerDict.values())):
                if isinstance(logger, logging.Logger):
                    _remove_context_filters(logger)
            if enabling:
                _azure_state.clear()
        elif _owned_factory is not None:
            _uninstall_context_factory()
            _owned_factory = None
            _azure_state.clear()
            _configured_loggers.clear()

        # Only override the process-wide activation default when the caller
        # explicitly opts in or out. A bare ``setup_logging()`` (where
        # ``activate_trace_context`` is ``None``) must not silently revert a
        # previously-configured default — that would break idempotency.
        if activate_trace_context is not None:
            set_default_trace_context_activation(activate_trace_context)

        is_functions_env = _is_functions_environment()

        if is_functions_env:
            # Azure or Core Tools: install filter on handlers, don't touch level.
            #
            # Recovery semantics: if the host attaches new handlers after the
            # first call, subsequent calls will pick them up. We track which
            # handler ids have already been configured so we don't add duplicate
            # filters/formatters, and reuse the same ContextFilter instance so
            # that root.addFilter() is idempotent (identity-based check).
            if format != "color" and functions_formatter is None:
                warnings.warn(
                    "The 'format' parameter is ignored in Azure Functions environment. "
                    "Pass functions_formatter=JsonFormatter() to set JSON output on host handlers.",
                    stacklevel=2,
                )

            # Retrieve or create the per-call-signature state.
            _state_key: _AzureStateKey = (logger_name, use_record_factory)
            if _state_key not in _azure_state:
                ctx_filter: ContextFilter | None = (
                    None if use_record_factory else ContextFilter(extra_context_vars)
                )
                _azure_state[_state_key] = (ctx_filter, weakref.WeakSet())
            context_filter, configured_handlers = _azure_state[_state_key]
            root = logging.getLogger()
            for handler in root.handlers:
                if handler in configured_handlers:
                    continue  # already configured — skip to avoid duplicates
                if functions_formatter is not None and not _is_otel_logging_handler(handler):
                    handler.setFormatter(functions_formatter)
                if context_filter is not None:
                    handler.addFilter(context_filter)
                _guard_otel_none_attributes(handler)
                configured_handlers.add(handler)
            # Install the filter on the root logger itself so records emitted
            # directly on the root logger also carry context. This does NOT
            # apply to records propagating up from named child loggers, which
            # are only seen by the handler-level filters added above.
            if context_filter is not None and context_filter not in root.filters:
                root.addFilter(context_filter)

            warn_host_json_level_conflict(level, host_json_path=host_json_path)
            warn_otel_logging_misconfig(
                functions_formatter=functions_formatter,
                host_json_path=host_json_path,
            )

        else:
            # Standalone local development: full idempotency via logger name.
            if logger_name in _configured_loggers:
                return

            # When the LogRecordFactory is active, attaching ContextFilter would
            # overwrite factory-injected fields at handler dispatch time.
            context_filter = None if use_record_factory else ContextFilter(extra_context_vars)
            target = logging.getLogger(logger_name)
            target.setLevel(level)

            # Add colored handler only if no handlers exist
            if not target.handlers:
                handler = logging.StreamHandler()
                handler.setFormatter(ColorFormatter() if format == "color" else JsonFormatter())
                if context_filter is not None:
                    handler.addFilter(context_filter)
                target.addHandler(handler)
                if logger_name is not None:
                    # This named logger now owns its output via the handler we
                    # just added. Stop propagation to ancestor loggers so a
                    # handler already on the root logger (e.g. from
                    # ``basicConfig``, pytest, or a framework) does not emit
                    # every record a SECOND time. The root logger
                    # (``logger_name=None``) has no ancestor to double-emit to,
                    # so its propagation is left untouched.
                    target.propagate = False
            elif context_filter is not None:
                # Add filter to existing handlers
                for handler in target.handlers:
                    handler.addFilter(context_filter)
                    _guard_otel_none_attributes(handler)

            _configured_loggers.add(logger_name)
