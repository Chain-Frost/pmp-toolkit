"""Boundary controls for labelled input, exact thresholds and dimensional failures."""

from fractions import Fraction
from math import inf, nan, nextafter

import pytest

from pmp_toolkit.core.units import Quantity, convert_exact, convert_value


def test_original_declaration_and_aliases() -> None:
    source = Quantity(50000, "ha", kind="area")
    assert source.value_in("hectare") == 50000
    assert source.value_in("km2") is None
    converted = source.to("m²").to("km2")
    assert converted.supplied is source
    assert converted.value_in("km²") == 500
    assert converted.kind == "area"
    assert convert_exact(Fraction(1), "inch", "mm") == Fraction(127, 5)
    assert convert_value(1, "mm/min", "mm/h") == 60
    assert convert_value(1000, "L", "m³") == 1


@pytest.mark.parametrize("limit", [500, 1000])
def test_adjacent_area_limits(limit: int) -> None:
    hectares = limit * 100
    assert convert_value(hectares, "ha", "km2") == limit
    assert convert_value(nextafter(hectares, 0), "ha", "km2") < limit
    assert convert_value(nextafter(hectares, inf), "ha", "km2") > limit


@pytest.mark.parametrize("value", [True, inf, nan, -inf, 10**400])
def test_refuse_invalid_magnitude(value: float) -> None:
    with pytest.raises(ValueError):
        Quantity(value, "mm")


def test_reject_overflow_underflow_and_mixed_families() -> None:
    for value, source, target in [
        (1e308, "km", "mm"),
        (5e-324, "mm", "m"),
        (1, "mm/h", "mm"),
        (1, "m/s", "mm/h"),
        (1, "ft", "m"),
        (1, "mm", "m2"),
    ]:
        with pytest.raises(ValueError):
            convert_value(value, source, target)
    with pytest.raises(ValueError):
        Quantity(1, "mm", kind="elevation").as_value("mm", kind="rainfall_depth")
    with pytest.raises(ValueError):
        Quantity(1, "mm", kind="area")
    with pytest.raises(ValueError):
        Quantity(1.0000000000000002, "s").seconds()


def test_core_conversion_preserves_pmp_scope() -> None:
    assert convert_exact(Fraction(1, 3), "mm km2", "m³") == Fraction(1000, 3)
    assert Quantity(0.25, "dimensionless", kind="taf").to("%").value == 25
    assert Quantity(1, "inch").matches_unit("in")
    assert not Quantity(1, "inch").matches_unit("inches")
    with pytest.raises(ValueError, match="Unknown unit"):
        convert_exact(Fraction(1), "ft", "m")
