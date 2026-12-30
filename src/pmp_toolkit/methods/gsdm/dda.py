"""Typed Figure 4 tabulations and explicit, bounded interpolation."""

from bisect import bisect_left
from dataclasses import dataclass
from enum import StrEnum
from math import exp, isfinite, log, log10
from typing import cast

from pmp_toolkit.core.models import ResourceReference
from pmp_toolkit.data.contract import PackError
from pmp_toolkit.data.registry import Registry

RESOURCE_ID = "gsdm.dda"
SCHEMA_ID = "gsdm.dda-v1"
DURATIONS_MIN = (15, 30, 45, 60, 90, 120, 150, 180, 240, 300, 360)
DURATIONS_S = tuple(minutes * 60 for minutes in DURATIONS_MIN)


class Terrain(StrEnum):
    """Identify the combined, smooth or rough DDA curve category."""

    COMBINED = "combined"
    SMOOTH = "smooth"
    ROUGH = "rough"


class GsdmError(ValueError):
    """Signal missing, invalid or out-of-domain GSDM input."""


def finite_number(value: object, name: str) -> float:
    """Convert a real number to a finite binary64 value.

    Parameters
    ----------
    value : object
        Candidate integer or floating-point value.
    name : str
        Field label for error messages.

    Returns
    -------
    float
        Finite value in the input's units.

    Raises
    ------
    GsdmError
        If the value is a boolean, nonnumeric, non-finite or outside binary64 range.
    """
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise GsdmError(f"{name} must be a finite number")
    try:
        number = float(value)
    except OverflowError as exc:
        raise GsdmError(f"{name} exceeds binary64 range") from exc
    if not isfinite(number):
        raise GsdmError(f"{name} must be finite")
    return number


def positive_number(value: object, name: str) -> float:
    """Require a strictly positive finite real number.

    Parameters
    ----------
    value : object
        Candidate integer or floating-point value.
    name : str
        Field label for error messages.

    Returns
    -------
    float
        Strictly positive finite value in the input's units.

    Raises
    ------
    GsdmError
        If the value is invalid or not strictly positive.
    """
    number = finite_number(value, name)
    if number <= 0:
        raise GsdmError(f"{name} must be positive")
    return number


def validate_area(area_km2: float) -> None:
    """Check the GSDM area domain.

    Parameters
    ----------
    area_km2 : float
        Catchment area in square kilometres. Zero denotes a point.

    Raises
    ------
    GsdmError
        If the area is invalid or outside the inclusive range from zero to 1000 square kilometres.
    """
    if not 0 <= finite_number(area_km2, "area_km2") <= 1000:
        raise GsdmError("GSDM area must be in 0..1000 km²")


def validate_duration(duration_s: int) -> None:
    """Check the GSDM duration domain.

    Parameters
    ----------
    duration_s : int
        Requested duration in whole seconds.

    Raises
    ------
    GsdmError
        If the duration is invalid or outside the inclusive range from 900 to 21600 seconds.

    Notes
    -----
    The request must also meet the separately established catchment-specific duration limit.
    """
    if type(duration_s) is not int or not DURATIONS_S[0] <= duration_s <= DURATIONS_S[-1]:
        raise GsdmError("GSDM duration must be integer seconds in 900..21600")


def _object(value: object, required: set[str], optional: set[str] | None = None) -> dict[str, object]:
    if not isinstance(value, dict):
        raise GsdmError("Expected DDA object")
    fields = cast(dict[object, object], value)
    if not required <= fields.keys() or not fields.keys() <= required | (optional or set()):
        raise GsdmError("Unexpected or missing DDA fields")
    return cast(dict[str, object], fields)


def _array(value: object, minimum: int, maximum: int) -> list[object]:
    if not isinstance(value, list):
        raise GsdmError("Invalid DDA array type")
    items = cast(list[object], value)
    if not minimum <= len(items) <= maximum:
        raise GsdmError("Invalid DDA array length")
    return items


@dataclass(frozen=True, slots=True)
class _Sample:
    log10_area_km2: float
    depth_mm: float | None
    unavailable_reason: str | None

    def require_depth(self) -> float:
        if self.depth_mm is None:
            raise GsdmError(f"Unqualified DDA endpoint: {self.unavailable_reason}")
        return self.depth_mm


@dataclass(frozen=True, slots=True)
class _Curve:
    duration_minutes: int
    terrain: Terrain
    point_depth_mm: float
    samples: tuple[_Sample, ...]

    def depth(self, area_km2: float) -> float:
        if area_km2 == 0:
            return self.point_depth_mm
        if area_km2 < 1:
            return (1 - area_km2) * self.point_depth_mm + area_km2 * self.samples[0].require_depth()

        # Locate brackets in ordinary area so log10 rounding cannot snap a
        # value just beyond an available node away from a missing endpoint.
        areas = tuple(10**sample.log10_area_km2 for sample in self.samples)
        index = bisect_left(areas, area_km2)
        if index < len(areas) and areas[index] == area_km2:
            return self.samples[index].require_depth()
        if not 0 < index < len(areas):
            raise GsdmError("DDA area outside tabulated domain")
        left, right = self.samples[index - 1], self.samples[index]
        fraction = (log10(area_km2) - left.log10_area_km2) / (right.log10_area_km2 - left.log10_area_km2)
        return (1 - fraction) * left.require_depth() + fraction * right.require_depth()


@dataclass(frozen=True, slots=True)
class DdaTable:
    """Hold decoded immutable GSDM curves from the prepared DDA resource."""

    curves: tuple[_Curve, ...]

    def _native_depth(self, duration_s: int, terrain: Terrain, area_km2: float) -> float:
        category = Terrain.COMBINED if duration_s <= 3600 else terrain
        for curve in self.curves:
            if curve.duration_minutes * 60 == duration_s and curve.terrain is category:
                return curve.depth(area_km2)
        raise GsdmError(f"Missing DDA curve for {duration_s} seconds, {category}")

    def depth(self, duration_s: int, terrain: Terrain, area_km2: float) -> float:
        """Interpolate the raw GSDM depth for one terrain component.

        Parameters
        ----------
        duration_s : int
            Requested whole-second duration from 900 to 21600 seconds inclusive.
        terrain : Terrain
            Terrain category. Short durations use the combined curve regardless of
            category. Above one hour, supply smooth or rough terrain.
        area_km2 : float
            Catchment area from zero to 1000 square kilometres inclusive. Zero is a point.

        Returns
        -------
        float
            Raw depth in millimetres.

        Raises
        ------
        GsdmError
            If inputs are outside the supported domain or a required curve or bracket depth is unavailable.

        Notes
        -----
        Between the point and 1 km², interpolate depth in linear area. Above 1 km²,
        interpolate depth in log area. Between native durations, interpolate log depth
        in linear duration. A missing endpoint prevents any interpolation using it.

        References
        ----------
        Bureau of Meteorology, June 2003, The Estimation of Probable Maximum
        Precipitation in Australia: Generalised Short-Duration Method, Figure 4.
        """
        validate_area(area_km2)
        validate_duration(duration_s)
        if type(terrain) is not Terrain or (duration_s > 3600 and terrain is Terrain.COMBINED):
            raise GsdmError("Long durations require smooth or rough terrain")
        index = bisect_left(DURATIONS_S, duration_s)
        if DURATIONS_S[index] == duration_s:
            return self._native_depth(duration_s, terrain, area_km2)
        lower, upper = DURATIONS_S[index - 1], DURATIONS_S[index]
        fraction = (duration_s - lower) / (upper - lower)
        first = self._native_depth(lower, terrain, area_km2)
        second = self._native_depth(upper, terrain, area_km2)
        return exp((1 - fraction) * log(first) + fraction * log(second))


def _decode_sample(value: object) -> _Sample:
    fields = _object(value, {"log10_area_km2", "depth_mm"}, {"unavailable_reason"})
    area = finite_number(fields["log10_area_km2"], "log10 area")
    if not 0 <= area <= 3:
        raise GsdmError("DDA log10 area must be in 0..3")
    if fields["depth_mm"] is None:
        reason = fields.get("unavailable_reason")
        if not isinstance(reason, str) or not reason.strip() or len(reason) > 4096:
            raise GsdmError("Missing DDA depth requires a nonblank reason")
        return _Sample(area, None, reason)
    if "unavailable_reason" in fields:
        raise GsdmError("Available DDA depth cannot have an unavailable reason")
    return _Sample(area, positive_number(fields["depth_mm"], "DDA depth"), None)


def _decode_curve(value: object) -> _Curve:
    fields = _object(value, {"duration_minutes", "terrain", "point_depth_mm", "samples"})
    duration = fields["duration_minutes"]
    terrain = fields["terrain"]
    if type(duration) is not int or duration not in DURATIONS_MIN:
        raise GsdmError("Unexpected Figure 4 duration node")
    if not isinstance(terrain, str):
        raise GsdmError("Invalid DDA terrain category")
    try:
        category = Terrain(terrain)
    except ValueError as exc:
        raise GsdmError("Invalid DDA terrain category") from exc
    samples = tuple(_decode_sample(item) for item in _array(fields["samples"], 2, 10001))
    axis = tuple(sample.log10_area_km2 for sample in samples)
    if axis[0] != 0 or axis[-1] != 3 or any(a >= b for a, b in zip(axis, axis[1:], strict=False)):
        raise GsdmError("DDA axis must strictly increase from 0 to 3")
    areas = tuple(10**coordinate for coordinate in axis)
    if any(a >= b for a, b in zip(areas, areas[1:], strict=False)):
        raise GsdmError("DDA area nodes collapse in binary64")
    if any(sample.depth_mm is None for sample in samples[1:-1]):
        raise GsdmError("Unqualified interior DDA samples are unsupported")
    if sum(sample.depth_mm is not None for sample in samples) < 2:
        raise GsdmError("DDA requires at least two available areal samples")
    return _Curve(duration, category, positive_number(fields["point_depth_mm"], "point depth"), samples)


def decode_dda(value: object) -> DdaTable:
    """Decode and validate a prepared gsdm.dda-v1 payload.

    Parameters
    ----------
    value : object
        Parsed JSON-compatible resource payload.

    Returns
    -------
    DdaTable
        Immutable point and areal curve samples with their coverage limits.
    """
    try:
        fields = _object(value, {"schema", "curves"})
        if fields["schema"] != SCHEMA_ID:
            raise GsdmError("Unsupported DDA payload schema")
        curves = tuple(_decode_curve(item) for item in _array(fields["curves"], 18, 18))
        keys = {(curve.duration_minutes, curve.terrain) for curve in curves}
        expected = {
            (duration, terrain)
            for duration in DURATIONS_MIN
            for terrain in ((Terrain.COMBINED,) if duration <= 60 else (Terrain.SMOOTH, Terrain.ROUGH))
        }
        if keys != expected or len(keys) != len(curves):
            raise GsdmError("Incorrect or duplicate Figure 4 duration/terrain keys")
        return DdaTable(curves)
    except GsdmError as exc:
        raise PackError(f"Invalid GSDM DDA: {exc}") from exc


@dataclass(frozen=True, slots=True)
class LoadedDda:
    """Bind a DDA table to its resource reference and distribution status.

    Attributes
    ----------
    table : DdaTable
        Validated Figure 4 depth curves with unavailable samples retained.
    reference : ResourceReference
        Exact selected DDA resource and pack identity.
    distribution : str
        Distribution status reported by the selected registry.
    """

    table: DdaTable
    reference: ResourceReference
    distribution: str


def load_dda(registry: Registry) -> LoadedDda:
    """Load the GSDM DDA table from the selected registry.

    Parameters
    ----------
    registry : Registry
        Selected registry containing the verified resource.

    Returns
    -------
    LoadedDda
        Validated depth curves and the exact selected resource identity.
    """
    if registry.metadata(RESOURCE_ID)["units"] != "mm":
        raise PackError("GSDM DDA resource must declare mm")
    table = registry.json_lookup(RESOURCE_ID, SCHEMA_ID, decode_dda)
    return LoadedDda(table, registry.reference(RESOURCE_ID), registry.distribution)
