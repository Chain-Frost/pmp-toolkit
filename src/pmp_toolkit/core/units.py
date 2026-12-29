"""Explicit engineering declarations. Only vetted, multiplicative units reach Pint."""

from dataclasses import dataclass, field
from fractions import Fraction

from ryan_core.functions import engineering_units

from pmp_toolkit.core.validation import require_number

# PMP accepts a narrower vocabulary than Core. New upstream labels require explicit review.
_LABELS = {
    "area": (
        "m²",
        "m2",
        "m^2",
        "m**2",
        "square meter",
        "square metre",
        "ha",
        "hectare",
        "km²",
        "km2",
        "km^2",
        "km**2",
        "square kilometer",
        "square kilometre",
    ),
    "length": (
        "mm",
        "millimeter",
        "millimetre",
        "cm",
        "centimeter",
        "centimetre",
        "m",
        "meter",
        "metre",
        "km",
        "kilometer",
        "kilometre",
        "in",
        "inch",
    ),
    "ratio": ("dimensionless", "m/m", "fraction", "1", "%", "percent"),
    "time": ("s", "second", "min", "minute", "h", "hr", "hour"),
    "volume": ("m³", "m3", "m^3", "m**3", "cubic meter", "cubic metre", "L", "liter", "litre", "mm km²", "mm km2"),
    "intensity": (
        "mm/h",
        "mm/hr",
        "millimeter/hour",
        "millimetre/hour",
        "mm/min",
        "millimeter/minute",
        "millimetre/minute",
        "mm/s",
        "millimeter/second",
        "millimetre/second",
    ),
}
_UNITS = {label: family for family, labels in _LABELS.items() for label in labels}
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


def _unit(label: object) -> str:
    if not isinstance(label, str) or label not in _UNITS:
        raise ValueError(f"Unknown unit {label!r}")
    return _UNITS[label]


def convert_exact(value: Fraction, source: str, target: str) -> Fraction:
    """Retain decimal source precision for printed depths and integer clocks."""
    _unit(source)
    _unit(target)
    return engineering_units.convert_exact(value, source, target)


def convert_value(value: float, source: str, target: str) -> float:
    """Convert a finite magnitude between compatible declared units.

    Parameters
    ----------
    value : float
        Magnitude in the source unit.
    source, target : str
        Supported input and output unit labels.

    Returns
    -------
    float
        Magnitude in the target unit.

    Raises
    ------
    ValueError
        If a unit is unknown or the supplied magnitude is nonfinite.

    Examples
    --------
    >>> convert_value(250.0, "ha", "km2")
    2.5
    """
    require_number(value, "quantity")
    _unit(source)
    _unit(target)
    if engineering_units.Quantity(value, source).matches_unit(target):
        return value
    exact = engineering_units.convert_exact(Fraction(str(value)), source, target)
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
        family = _unit(self.unit)
        if self.kind is not None and (type(self.kind) is not str or _KINDS.get(self.kind) != family):
            raise ValueError(f"Incompatible quantity kind {self.kind!r} for {self.unit!r}")

    def to(self, unit: str) -> "Quantity":
        """Convert explicitly, retaining the original declaration across conversions."""
        origin = self.supplied or self
        result = Quantity(convert_value(origin.value, origin.unit, unit), unit, kind=self.kind)
        object.__setattr__(result, "supplied", origin)
        return result

    def matches_unit(self, unit: str) -> bool:
        """Check for equivalent unit labels without rescaling the magnitude."""
        return unit in _UNITS and engineering_units.Quantity(self.value, self.unit).matches_unit(unit)

    def value_in(self, unit: str) -> float | None:
        """Accept aliases only. Rescaling requires explicit conversion."""
        return self.value if self.matches_unit(unit) else None

    def as_value(self, unit: str, *, kind: str) -> float:
        """Normalize a declared input for a specific domain field."""
        if self.kind not in (None, kind) or _KINDS.get(kind) != _unit(unit):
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
