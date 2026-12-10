"""Minimal Azure Functions app wiring azure-monitor-opentelemetry + this package.

Demonstrates OpenTelemetry trace correlation (see docs/opentelemetry.md):

- ``configure_azure_monitor()`` is called **before** ``setup_logging()`` so the
  OTel ``LoggingHandler`` exists when context filters (and any PII filters) are
  attached to it.
- ``activate_trace_context=True`` makes ``logging_context`` attach the host's
  W3C trace context, so emitted OTel log records inherit the invocation span's
  ``trace_id`` / ``span_id`` — without this package ever creating a span.

Deploy/run with the Azure Functions Core Tools:

    func start --script-root examples/otel_app

Requires ``pip install "azure-functions-logging[otel]"`` (0.16.0 or later, for
``configure_secure_redaction()``) plus
``azure-monitor-opentelemetry`` and an ``APPLICATIONINSIGHTS_CONNECTION_STRING``.
"""

from __future__ import annotations

import json

import azure.functions as func
from azure.monitor.opentelemetry import configure_azure_monitor

from azure_functions_logging import (
    configure_secure_redaction,
    get_logger,
    logging_context,
    setup_logging,
)

# 1. Configure the exporter first — this attaches the OTel LoggingHandler to root.
configure_azure_monitor()

# 2. Now decorate the handler that already exists and enable trace activation.
setup_logging(activate_trace_context=True)

# 3. Enable the secure redaction preset after exporter and package setup. It
#    protects the handlers that exist now (including the OTel handler) and
#    re-protects handlers registered later at the next invocation entry.
configure_secure_redaction()

logger = get_logger(__name__)
app = func.FunctionApp()


@app.route(route="orders", auth_level=func.AuthLevel.ANONYMOUS)
def process_order(req: func.HttpRequest, context: func.Context) -> func.HttpResponse:
    """Emit a correlated, redacted, structured log for one invocation."""
    order_id = req.params.get("order_id", "o-demo")

    with logging_context(context):
        # Every record below shares one invocation_id (and the host trace when
        # activate_trace_context=True), so the sequence stays correlated.
        logger.info("Request received", extra={"order_id": order_id})
        logger.info("Validating order", extra={"order_id": order_id})

        if order_id == "o-demo":
            logger.warning(
                "Missing order_id, using demo fallback",
                extra={"order_id": order_id},
            )

        # `password` is masked by the secure preset before it becomes an attribute.
        logger.info(
            "Processing order",
            extra={"order_id": order_id, "password": "should-be-masked"},  # nosec B105 - placeholder that the secure preset masks
        )
        logger.info("Order processed", extra={"order_id": order_id})
        return func.HttpResponse(
            json.dumps({"processed": True, "order_id": order_id}),
            mimetype="application/json",
        )
