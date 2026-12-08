"""Tests for the _azure_functions_metadata convention on with_context."""

from __future__ import annotations

import asyncio
import copy
import inspect
from types import SimpleNamespace
from typing import Any

import pytest

from azure_functions_logging import get_logging_metadata, with_context


class TestWithContextMetadata:
    """Verify that with_context sets toolkit metadata correctly."""

    def test_sync_handler_sets_metadata(self) -> None:
        """Sync handler decorated with @with_context gets logging metadata."""

        @with_context
        def handler(req: object, context: object) -> None:
            pass

        metadata = getattr(handler, "_azure_functions_metadata")
        assert metadata is not None
        assert "logging" in metadata
        meta = metadata["logging"]
        assert meta["version"] == 1
        assert meta["context_param"] == "context"

    def test_async_handler_sets_metadata(self) -> None:
        """Async handler decorated with @with_context gets logging metadata."""

        @with_context
        async def handler(req: object, context: object) -> None:
            pass

        metadata = getattr(handler, "_azure_functions_metadata")
        assert metadata is not None
        meta = metadata["logging"]
        assert meta["version"] == 1
        assert meta["context_param"] == "context"

    def test_custom_param_name_in_metadata(self) -> None:
        """Custom param name is reflected in metadata."""

        @with_context(param="ctx")
        def handler(req: object, ctx: object) -> None:
            pass

        metadata = getattr(handler, "_azure_functions_metadata")
        meta = metadata["logging"]
        assert meta["version"] == 1
        assert meta["context_param"] == "ctx"

    def test_custom_param_async(self) -> None:
        """Async handler with custom param gets correct metadata."""

        @with_context(param="my_context")
        async def handler(req: object, my_context: object) -> None:
            pass

        metadata = getattr(handler, "_azure_functions_metadata")
        meta = metadata["logging"]
        assert meta["version"] == 1
        assert meta["context_param"] == "my_context"


class TestGetLoggingMetadata:
    """Verify the get_logging_metadata getter function."""

    def test_returns_metadata_for_decorated_function(self) -> None:
        @with_context
        def handler(req: object, context: object) -> None:
            pass

        result = get_logging_metadata(handler)
        assert result is not None
        assert result["version"] == 1
        assert result["context_param"] == "context"

    def test_returns_none_for_undecorated_function(self) -> None:
        def handler() -> None:
            pass

        result = get_logging_metadata(handler)
        assert result is None

    def test_returns_none_for_non_dict_metadata(self) -> None:
        def handler() -> None:
            pass

        setattr(handler, "_azure_functions_metadata", "not-a-dict")
        result = get_logging_metadata(handler)
        assert result is None

    def test_returns_none_for_missing_namespace(self) -> None:
        def handler() -> None:
            pass

        setattr(handler, "_azure_functions_metadata", {"other": {}})
        result = get_logging_metadata(handler)
        assert result is None


class TestMetadataNamespacePreservation:
    """Verify that logging metadata preserves other toolkit namespaces."""

    def test_preserves_existing_namespaces(self) -> None:
        """Decorating with @with_context preserves other namespace metadata."""

        def handler(req: object, context: object) -> None:
            pass

        # Manually set metadata for another namespace
        setattr(
            handler,
            "_azure_functions_metadata",
            {"db": {"version": 1, "bindings": []}},
        )

        decorated = with_context(handler)

        metadata = getattr(decorated, "_azure_functions_metadata")
        assert "db" in metadata
        assert "logging" in metadata
        assert metadata["db"] == {"version": 1, "bindings": []}
        assert metadata["logging"]["version"] == 1
        assert metadata["logging"]["context_param"] == "context"

    def test_preserves_existing_namespaces_async(self) -> None:
        """Async handler preserves other namespace metadata."""

        async def handler(req: object, context: object) -> None:
            pass

        setattr(
            handler,
            "_azure_functions_metadata",
            {"validation": {"version": 1, "rules": []}},
        )

        decorated = with_context(handler)

        metadata = getattr(decorated, "_azure_functions_metadata")
        assert "validation" in metadata
        assert "logging" in metadata
        assert metadata["validation"] == {"version": 1, "rules": []}


class TestNoWrappedAttribute:
    """Regression: wrapper must not expose ``__wrapped__`` (Azure worker would follow it)."""

    def test_sync_wrapper_has_no_dunder_wrapped(self) -> None:
        @with_context
        def handler(req: object, context: object) -> None:
            pass

        assert not hasattr(handler, "__wrapped__")

    def test_async_wrapper_has_no_dunder_wrapped(self) -> None:
        @with_context
        async def handler(req: object, context: object) -> None:
            pass

        assert not hasattr(handler, "__wrapped__")

    def test_wrapper_dict_is_not_aliased_to_func_dict(self) -> None:
        def handler(req: object, context: object) -> None:
            pass

        decorated = with_context(handler)
        assert decorated.__dict__ is not handler.__dict__

    def test_metadata_does_not_leak_onto_original_func(self) -> None:
        def handler(req: object, context: object) -> None:
            pass

        with_context(handler)
        assert not hasattr(handler, "_azure_functions_metadata")

    def test_wrapper_preserves_signature_for_worker_introspection(self) -> None:
        import inspect as _inspect

        def handler(req: object, context: object) -> None:
            pass

        decorated = with_context(handler)
        sig = _inspect.signature(decorated)
        assert list(sig.parameters.keys()) == ["req", "context"]


_ENDPOINT_V1 = {"version": 1, "route": "orders", "methods": ["GET"]}
_ENDPOINT_V2 = {"version": 2, "route": "orders/{id}", "methods": ["GET", "PUT"], "auth": "function"}


def _handler_with_endpoint(payload: dict[str, Any], is_async: bool) -> Any:
    if is_async:

        async def async_handler(req: object, context: object) -> str:
            return "async-ok"

        handler: Any = async_handler
    else:

        def sync_handler(req: object, context: object) -> str:
            return "sync-ok"

        handler = sync_handler
    setattr(handler, "_azure_functions_metadata", {"endpoint": copy.deepcopy(payload)})
    return handler


class TestSharedCarrierWithNeighborEndpointMetadata:
    """``with_context`` leaves a neighbor's endpoint payload intact and bindable."""

    @pytest.mark.parametrize("is_async", [False, True])
    @pytest.mark.parametrize("payload", [_ENDPOINT_V1, _ENDPOINT_V2], ids=["v1", "v2"])
    def test_endpoint_payload_survives_and_handler_still_runs(
        self, payload: dict[str, Any], is_async: bool
    ) -> None:
        # Given a handler carrying another producer's endpoint metadata
        handler = _handler_with_endpoint(payload, is_async)
        # When it is wrapped
        wrapped = with_context(handler)
        # Then the payload is unchanged, logging is added next to it, the signature binds
        meta = getattr(wrapped, "_azure_functions_metadata")
        assert meta["endpoint"] == payload
        assert meta["logging"] == {"version": 1, "context_param": "context"}
        inspect.signature(wrapped).bind(object(), object())
        # And the wrapped handler returns the original result
        ctx = SimpleNamespace(invocation_id="i", function_name="f")
        result = wrapped(object(), ctx)
        assert (asyncio.run(result) if is_async else result) == (
            "async-ok" if is_async else "sync-ok"
        )

    def test_handlers_keep_independent_carriers(self) -> None:
        # Given two handlers with different endpoint versions, one wrapped with a custom param
        first = with_context(_handler_with_endpoint(_ENDPOINT_V1, False))
        second = with_context(_handler_with_endpoint(_ENDPOINT_V2, True))
        before = copy.deepcopy(getattr(first, "_azure_functions_metadata"))
        # When the second one's carrier is edited
        getattr(second, "_azure_functions_metadata")["logging"]["context_param"] = "edited"
        getattr(second, "_azure_functions_metadata")["endpoint"] = {"version": 3}
        # Then the first handler's metadata is unaffected
        assert getattr(first, "_azure_functions_metadata") == before
        assert getattr(first, "_azure_functions_metadata") is not getattr(
            second, "_azure_functions_metadata"
        )
        assert get_logging_metadata(first) == {"version": 1, "context_param": "context"}
