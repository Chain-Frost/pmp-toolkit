"""Boundary checks shared across the core, climate, GIS and GTSMR contracts."""

import pytest

from pmp_toolkit.core import validation
from pmp_toolkit.rainfall import climate


@pytest.mark.parametrize("value", [True, False, float("nan"), float("inf"), -float("inf"), 10**400, "1"])
def test_invalid_real_numbers(value: object) -> None:
    with pytest.raises(ValueError, match="^depth "):
        validation.require_number(value, "depth")


def test_nonnegative_is_explicit_and_does_not_exclude_zero() -> None:
    validation.require_number(-1, "offset")
    validation.require_number(0, "depth", nonnegative=True)
    with pytest.raises(ValueError, match="outside its numeric domain"):
        validation.require_number(-1, "depth", nonnegative=True)


def test_integer_checks_exclude_boolean_values() -> None:
    validation.require_items((1, 2), int, "durations")
    with pytest.raises(ValueError, match="immutable tuple"):
        validation.require_items([1, 2], int, "durations")
    with pytest.raises(ValueError, match="durations must be"):
        validation.require_items((1, True), int, "durations")
    with pytest.raises(ValueError, match="positive integer"):
        validation.require_positive_int(True, "duration")


def test_climate_validator_imports_remain_usable() -> None:
    climate.require_instance(1, int, "identifier")
    climate.require_items(("a",), str, "names")
    climate.require_number(0, "depth", nonnegative=True)
    climate.require_positive_int(1, "duration")
    with pytest.raises(ValueError, match="nonblank text"):
        climate.require_text(" ", "reference")


def test_json_arrays_and_objects_are_distinct() -> None:
    assert validation.json_array([1]) == [1]
    assert validation.json_object({"id": 1}) == {"id": 1}
    with pytest.raises(ValueError, match="Expected a JSON array"):
        validation.json_array((1,))
    with pytest.raises(ValueError, match="Expected a JSON object"):
        validation.json_object([("id", 1)])
