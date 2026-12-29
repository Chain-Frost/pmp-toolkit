"""Shared input checks. Domain-specific constraints belong to the calling method."""

from typing import cast

from ryan_core.functions.numeric_validation import strict_finite_float, strict_positive_integer


def require_instance(value: object, expected: type[object], name: str) -> None:
    """Require the exact declared type, excluding subclasses such as bool for int."""
    if type(value) is not expected:
        raise ValueError(f"{name} must be a {expected.__name__}")


def require_items(value: object, expected: type[object], name: str) -> None:
    """Require a tuple whose entries have exactly the specified type."""
    if not isinstance(value, tuple):
        raise ValueError(f"{name} must be an immutable tuple")
    for item in cast(tuple[object, ...], value):
        require_instance(item, expected, name)


def require_number(value: object, name: str, *, nonnegative: bool = False) -> None:
    """Require a finite number and optionally reject negative values."""
    number = strict_finite_float(value, name)
    if nonnegative and number < 0:
        raise ValueError(f"{name} is outside its numeric domain")


def require_positive_int(value: object, name: str) -> None:
    """Require a strictly positive integer."""
    strict_positive_integer(value, name)


def require_text(value: object, name: str) -> None:
    """Reject empty or whitespace-only strings and non-text inputs."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be nonblank text")


def json_array(value: object) -> list[object]:
    """Require a decoded JSON array and return its elements as a list."""
    if not isinstance(value, list):
        raise ValueError("Expected a JSON array")
    return cast(list[object], value)


def json_object(value: object) -> dict[str, object]:
    """Require a decoded JSON object and return its mapping."""
    if not isinstance(value, dict):
        raise ValueError("Expected a JSON object")
    return cast(dict[str, object], value)
