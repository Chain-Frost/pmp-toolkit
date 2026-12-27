"""Explicit engineering declarations. Only vetted, multiplicative units reach Pint."""

from dataclasses import dataclass, field
from fractions import Fraction
from functools import cache
from typing import TYPE_CHECKING

from pmp_toolkit.core.validation import require_number

if TYPE_CHECKING:
    from pint import UnitRegistry


# Shared spellings follow Ryan Tools engineering_units. Do not parse free-form expressions.
_GROUPS = (
    ("area", "m**2", ("m²", "m2", "m^2", "m**2", "square meter", "square metre")),
    ("area", "ha", ("ha", "hectare")),
    ("area", "km**2", ("km²", "km2", "km^2", "km**2", "square kilometer", "square kilometre")),
    ("length", "mm", ("mm", "millimeter", "millimetre")),
    ("length", "cm", ("cm", "centimeter", "centimetre")),
    ("length", "m", ("m", "meter", "metre")),
    ("length", "km", ("km", "kilometer", "kilometre")),
    ("length", "inch", ("in", "inch")),
    ("ratio", "dimensionless", ("dimensionless", "m/m", "fraction", "1")),
    ("ratio", "percent", ("%", "percent")),
    ("time", "s", ("s", "second")),
    ("time", "min", ("min", "minute")),
    ("time", "h", ("h", "hr", "hour")),
    ("volume", "m**3", ("m³", "m3", "m^3", "m**3", "cubic meter", "cubic metre")),
    ("volume", "L", ("L", "liter", "litre")),
    ("volume", "mm * km**2", ("mm km²", "mm km2")),
    ("intensity", "mm/h", ("mm/h", "mm/hr", "millimeter/hour", "millimetre/hour")),
    ("intensity", "mm/min", ("mm/min", "millimeter/minute", "millimetre/minute")),
    ("intensity", "mm/s", ("mm/s", "millimeter/second", "millimetre/second")),
)
_UNITS = {label: (family, name) for family, name, labels in _GROUPS for label in labels}
_KINDS = {
    "area": "area",
    "volume": "volume",
    "duration": "time",
    "rainfall_intensity": "intensity",
    "rainfall_depth": "length",
    "elevation": "length",
    "epw": "length",
    "terrain_fraction": "ratio",
    "eaf": "ratio",
    "maf": "ratio",
    "daf": "ratio",
    "taf": "ratio",
}


def _unit(label: object) -> tuple[str, str]:
    if not isinstance(label, str) or label not in _UNITS:
        raise ValueError(f"Unknown unit {label!r}")
    return _UNITS[label]


@cache
def _registry() -> "UnitRegistry[Fraction]":
    from pint import UnitRegistry

    return UnitRegistry[Fraction](non_int_type=Fraction)  # pyright: ignore[reportArgumentType]


@cache
def _scale(source: str, target: str) -> Fraction:
    # Pint's context keywords lack annotations. Cache only validated unit pairs.
    return _registry().convert(Fraction(1), source, target)  # pyright: ignore[reportUnknownMemberType]


def convert_exact(value: Fraction, source: str, target: str) -> Fraction:
    """Retain decimal source precision for printed depths and integer clocks."""
    family, start = _unit(source)
    expected, end = _unit(target)
    if family != expected:
        raise ValueError(f"Incompatible units {source!r} and {target!r}")
    return value if start == end else value * _scale(start, end)


def convert_value(value: float, source: str, target: str) -> float:
    """Explicitly convert a finite magnitude, rejecting overflow and underflow."""
    require_number(value, "quantity")
    if _unit(source) == _unit(target):
        return value
    exact = convert_exact(Fraction(str(value)), source, target)
    try:
        result = float(exact)
    except OverflowError as exc:
        raise ValueError("Unit conversion overflow") from exc
    if exact and not result:
        raise ValueError("Unit conversion underflow")
    return result


@dataclass(frozen=True, slots=True)
class Quantity:
    """A declared input. Use kind to distinguish physically compatible engineering quantities."""

    value: float
    unit: str
    kind: str | None = field(default=None, kw_only=True)
    supplied: "Quantity | None" = field(default=None, init=False, compare=False, repr=False)

    def __post_init__(self) -> None:
        require_number(self.value, "quantity")
        family, _ = _unit(self.unit)
        if self.kind is not None and (type(self.kind) is not str or _KINDS.get(self.kind) != family):
            raise ValueError(f"Incompatible quantity kind {self.kind!r} for {self.unit!r}")

    def to(self, unit: str) -> "Quantity":
        """Convert explicitly, retaining the original declaration across conversions."""
        origin = self.supplied or self
        result = Quantity(convert_value(origin.value, origin.unit, unit), unit, kind=self.kind)
        object.__setattr__(result, "supplied", origin)
        return result

    def matches_unit(self, unit: str) -> bool:
        return unit in _UNITS and _unit(self.unit) == _unit(unit)

    def value_in(self, unit: str) -> float | None:
        """Accept aliases only. Rescaling requires explicit conversion."""
        return self.value if self.matches_unit(unit) else None

    def as_value(self, unit: str, *, kind: str) -> float:
        """Normalize a declared input for a specific domain field."""
        if self.kind not in (None, kind) or _KINDS.get(kind) != _unit(unit)[0]:
            raise ValueError(f"Expected {kind}, received {self.kind!r} in {self.unit!r}")
        origin = self.supplied or self
        return convert_value(origin.value, origin.unit, unit)

    def seconds(self) -> int:
        """Convert a time edge or duration without rounding fractional seconds."""
        origin = self.supplied or self
        exact = convert_exact(Fraction(str(origin.value)), origin.unit, "s")
        if exact.denominator != 1:
            raise ValueError("Expected whole seconds")
        require_number(exact.numerator, "seconds")
        return exact.numerator
