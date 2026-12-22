"""Shared input checks. Domain-specific constraints belong to the calling method."""

from math import isfinite
from typing import cast


def require_instance(value: object, expected: type[object], name: str) -> None:
    """Require the exact declared type, excluding subclasses such as bool for int."""
    if type(value) is not expected:
        raise ValueError(f"{name} must be a {expected.__name__}")


def require_items(value: object, expected: type[object], name: str) -> None:
    if not isinstance(value, tuple):
        raise ValueError(f"{name} must be an immutable tuple")
    for item in cast(tuple[object, ...], value):
        require_instance(item, expected, name)


def require_number(value: object, name: str, *, nonnegative: bool = False) -> None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a finite real number")
    try:
        finite = isfinite(value)
    except OverflowError:
        finite = False
    if not finite or (nonnegative and value < 0):
        raise ValueError(f"{name} is outside its numeric domain")


def require_positive_int(value: object, name: str) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(f"{name} must be a positive integer")


def require_text(value: object, name: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be nonblank text")


def json_array(value: object) -> list[object]:
    if not isinstance(value, list):
        raise ValueError("Expected a JSON array")
    return cast(list[object], value)


def json_object(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        raise ValueError("Expected a JSON object")
    return cast(dict[str, object], value)
