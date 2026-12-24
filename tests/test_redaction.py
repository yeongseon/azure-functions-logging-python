from __future__ import annotations

import re
import time

import pytest

from azure_functions_logging._redaction import is_sensitive, mask_patterns, mask_value


def test_is_sensitive_when_key_uses_header_case() -> None:
    key = "X-Functions-Key"

    result = is_sensitive(key)

    assert result is True


def test_is_sensitive_when_key_uses_camel_case() -> None:
    key = "xFunctionsKey"

    result = is_sensitive(key)

    assert result is True


def test_mask_value_when_nested_segment_is_sensitive() -> None:
    payload = {"hint": "first pet"}

    result = mask_value("account.password", payload)

    assert result == "***"


def test_mask_patterns_when_message_contains_secret_prefix() -> None:
    message = "connecting with token=ghp_abcdefghijklmnopqrstuvwxyz"

    result = mask_patterns(message)

    assert result == "connecting with token=***"


def test_mask_patterns_when_custom_pattern_has_no_keep_group() -> None:
    patterns = (re.compile(r"secret-[0-9]+"),)

    result = mask_patterns("value secret-42", patterns=patterns, mask="[MASKED]")

    assert result == "value [MASKED]"


@pytest.mark.parametrize("length", [255, 256, 257, 258, 4096])
@pytest.mark.parametrize("unit", ["a", "}}", "; "])
def test_mask_patterns_handles_long_braced_values(length: int, unit: str) -> None:
    value = "{" + unit * length + "}"
    assert mask_patterns(f"Pwd={value};Db=y") == "Pwd=***;Db=y"
    assert mask_patterns(f"Pwd={value}") == "Pwd=***"
    assert mask_patterns(f"Pwd={value}\nDb=y") == "Pwd=***\nDb=y"


def test_mask_patterns_masks_long_unterminated_braced_value_to_end_of_line() -> None:
    text = "pwd={" + "a; " * 200 + "\nnext line"
    assert mask_patterns(text) == "pwd=***\nnext line"


@pytest.mark.parametrize("opener", ["pwd={ ", "pwd={;", "pwd={}}} "])
def test_mask_patterns_repeated_braced_openers_stay_fast(opener: str) -> None:
    start = time.perf_counter()
    mask_patterns(opener * 20_000 + "x" * 100_000)
    assert time.perf_counter() - start < 5.0
