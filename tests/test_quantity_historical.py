"""Verify declared historical units and original source precision."""

from math import inf, nextafter

import pytest

from pmp_toolkit.historical import HISTORY_HEADER, read_history


def test_historical_inches_preserve_source_and_exact_half_step() -> None:
    header = ",".join(HISTORY_HEADER)
    rows = read_history(
        f"{header}\n"
        "pmp-history/1,S,2001,T1,A,polygon-1,20,east,gtsmr,annual,"
        "86400,historical,adjusted,,not_adopted,1.50,inch,0.020\n"
        "pmp-history/1,S,2001,T2,A,polygon-1,20,east,gtsmr,annual,"
        "86400,historical,adjusted,,not_adopted,38.100,mm,0.508\n"
    )
    original, canonical = rows
    assert (original.depth, original.unit, original.resolution) == ("1.50", "inch", "0.020")
    assert original.depth_mm == canonical.depth_mm == 38.1
    assert original.half_step_mm == canonical.half_step_mm == 0.254
    for row in rows:
        assert row.within_half_step(37.846)
        assert row.within_half_step(38.354)
        assert not row.within_half_step(nextafter(37.846, -inf))
        assert not row.within_half_step(nextafter(38.354, inf))


@pytest.mark.parametrize(
    ("unit", "value_mm"),
    [
        ("millimeter", 1.0),
        ("millimetre", 1.0),
        ("centimeter", 10.0),
        ("centimetre", 10.0),
        ("meter", 1000.0),
        ("metre", 1000.0),
    ],
)
def test_historical_accepts_singular_length_aliases(unit: str, value_mm: float) -> None:
    header = ",".join(HISTORY_HEADER)
    (row,) = read_history(
        f"{header}\npmp-history/1,S,2001,T1,A,polygon-1,20,east,gtsmr,annual,"
        f"86400,historical,adjusted,,not_adopted,1.0,{unit},0.1\n"
    )
    assert row.unit == unit
    assert row.depth_mm == value_mm


@pytest.mark.parametrize("unit", ["mm/h", "h", "km²", "ft"])
def test_historical_rejects_unsupported_depth_units(unit: str) -> None:
    header = ",".join(HISTORY_HEADER)
    valid = "pmp-history/1,S,2001,T1,A,polygon-1,20,east,gtsmr,annual,86400,historical,adjusted,,not_adopted,1.0,mm,0.1"
    invalid = valid.replace(",mm,", f",{unit},")
    with pytest.raises(ValueError, match="History line 3: Unsupported unit"):
        read_history(f"{header}\n{valid}\n{invalid}\n")
