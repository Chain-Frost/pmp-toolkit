"""Prepared temporal pattern selection and mass-conserving gross rainfall."""

from bisect import bisect_left
from dataclasses import dataclass
from math import isfinite

from pmp_toolkit.core.models import Method, ResourceReference, SeasonKind
from pmp_toolkit.core.validation import json_array as _array
from pmp_toolkit.core.validation import json_object
from pmp_toolkit.data.contract import IncompatibleResource
from pmp_toolkit.data.registry import Registry
from pmp_toolkit.methods.gsam import WORKSHEET_DURATIONS_S
from pmp_toolkit.rainfall._gross import closes, rainfall_sum

SCHEMA = "pmp.temporal-v1"
RESOURCE_IDS = {
    "gsam.temporal.coastal": (Method.GSAM, "coastal"),
    "gsam.temporal.inland": (Method.GSAM, "inland"),
    "gsdm.temporal": (Method.GSDM, None),
    "gtsmr.temporal.coastal": (Method.GTSMR, "coastal"),
    "gtsmr.temporal.inland": (Method.GTSMR, "inland"),
    "gtsmr.temporal.swwa": (Method.GTSMR, "swwa"),
}
_GSAM_AREAS = (100, 500, 1000, 2500, 5000, 10000, 20000, 40000)
_STANDARD_DURATIONS = (43200, 86400, 129600, 172800, 259200, 345600, 432000)


def _number(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("Expected a finite number")
    try:
        result = float(value)
    except OverflowError as exc:
        raise ValueError("Expected a finite number") from exc
    if not isfinite(result):
        raise ValueError("Expected a finite number")
    return result


def _seconds(value: object) -> int:
    if type(value) is not int or value <= 0:
        raise ValueError("Duration and timestep must be positive integer seconds")
    return value


def _text(value: object) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Expected a nonblank string")
    return value


def _record(value: object, keys: str) -> dict[str, object]:
    record = json_object(value)
    if record.keys() != set(keys.split()):
        raise ValueError(f"Unexpected or missing fields: {record.keys() ^ set(keys.split())}")
    return record


def _check_tuple(value: object) -> None:
    if not isinstance(value, tuple):
        raise ValueError("Pattern axes must be immutable tuples")


@dataclass(frozen=True, slots=True)
class TemporalPattern:
    """Represent a source temporal pattern as paired dimensionless axes.

    Attributes
    ----------
    time_fractions : tuple of float
        Strictly increasing elapsed duration fractions from zero to one.
    cumulative_fractions : tuple of float
        Nondecreasing rainfall depth fractions from zero to one.
    standard_area_km2 : float or None
        Source standard area in square kilometres where applicable.
    source_duration_seconds : int or None
        Source duration in seconds where specified.
    """

    pattern_id: str
    kind: str
    standard_area_km2: float | None
    source_duration_seconds: int | None
    source_locator: str
    time_fractions: tuple[float, ...]
    cumulative_fractions: tuple[float, ...]

    def __post_init__(self) -> None:
        _text(self.pattern_id)
        _text(self.source_locator)
        if self.kind not in ("gsdm", "avm", "individual", "alternative_12h"):
            raise ValueError("Unsupported pattern kind")
        if self.standard_area_km2 is not None and _number(self.standard_area_km2) <= 0:
            raise ValueError("Standard area must be positive")
        if self.source_duration_seconds is not None:
            _seconds(self.source_duration_seconds)
        times, depths = self.time_fractions, self.cumulative_fractions
        _check_tuple(times)
        _check_tuple(depths)
        if len(times) != len(depths) or len(times) < 2:
            raise ValueError("Pattern axes must have equal length and at least two nodes")
        if any(not 0 <= _number(v) <= 1 for v in (*times, *depths)):
            raise ValueError("Pattern fractions must lie in [0, 1]")
        if (times[0], times[-1], depths[0], depths[-1]) != (0, 1, 0, 1):
            raise ValueError("Both axes must start at zero and end at one")
        if any(b <= a for a, b in zip(times, times[1:])):
            raise ValueError("Time fractions must increase strictly")
        if any(b < a for a, b in zip(depths, depths[1:])):
            raise ValueError("Cumulative rainfall must not decrease")

    def cumulative_at(self, time_fraction: float) -> float:
        """Interpolate cumulative rainfall fraction at an elapsed duration fraction.

        Parameters
        ----------
        time_fraction : float
            Dimensionless elapsed fraction in the closed interval [0, 1].

        Returns
        -------
        float
            Piecewise-linear cumulative fraction in the closed interval [0, 1].

        Raises
        ------
        ValueError
            If the fraction is nonfinite or outside the source domain.
        """
        t = _number(time_fraction)
        if not 0 <= t <= 1:
            raise ValueError("Time fraction must lie in [0, 1]")
        i = bisect_left(self.time_fractions, t)
        if self.time_fractions[i] == t:
            return self.cumulative_fractions[i]
        left, right = self.time_fractions[i - 1 : i + 1]
        low, high = self.cumulative_fractions[i - 1 : i + 1]
        return min(high, max(low, low + (high - low) * ((t - left) / (right - left))))


@dataclass(frozen=True, slots=True)
class PatternGroup:
    """Collect source patterns for one declared duration and season."""

    season: SeasonKind | None
    duration_seconds: int | None
    standard_areas_km2: tuple[float, ...]
    patterns: tuple[TemporalPattern, ...]


@dataclass(frozen=True, slots=True)
class PatternCatalog:
    """Hold supported pattern groups for one method and zone."""

    method: Method
    zone: str | None
    groups: tuple[PatternGroup, ...]

    def __post_init__(self) -> None:
        if (
            type(self.method) is not Method
            or self.method not in (Method.GSAM, Method.GSDM, Method.GTSMR)
            or not self.groups
        ):
            raise ValueError("Unsupported or empty temporal catalogue")
        if self.method is Method.GSDM and self.zone is not None:
            raise ValueError("GSDM uses a normalised, zone-independent pattern")
        if self.method is Method.GTSMR and self.zone not in ("coastal", "inland", "swwa"):
            raise ValueError("Unsupported GTSMR zone")
        if self.method is Method.GSAM and self.zone not in ("coastal", "inland"):
            raise ValueError("Unsupported GSAM zone")
        keys: set[tuple[SeasonKind | None, int | None]] = set()
        for group in self.groups:
            key = (group.season, group.duration_seconds)
            if key in keys:
                raise ValueError("Duplicate duration/season group")
            keys.add(key)
            areas = group.standard_areas_km2
            if not group.patterns:
                raise ValueError("Empty pattern group")
            if self.method is Method.GSDM:
                if key != (None, None) or areas or len(group.patterns) != 1:
                    raise ValueError("GSDM requires one normalised pattern")
            elif self.method is Method.GSAM:
                if key[0] is not SeasonKind.ANNUAL or key[1] not in WORKSHEET_DURATIONS_S or areas != _GSAM_AREAS:
                    raise ValueError("GSAM requires an annual design duration and the complete Table 4.1 area axis")
                if sorted(p.standard_area_km2 for p in group.patterns if p.standard_area_km2 is not None) != list(
                    areas
                ):
                    raise ValueError("GSAM requires one AVM pattern per standard area")
            else:
                self._validate_gtsmr(group)
            seen: set[tuple[float | None, str]] = set()
            for pattern in group.patterns:
                if self.method is Method.GSDM:
                    if (
                        pattern.kind != "gsdm"
                        or pattern.standard_area_km2 is not None
                        or pattern.source_duration_seconds is not None
                    ):
                        raise ValueError("Invalid GSDM pattern metadata")
                elif self.method is Method.GSAM:
                    duration = group.duration_seconds
                    if (
                        pattern.kind != "avm"
                        or pattern.pattern_id != "avm"
                        or pattern.standard_area_km2 not in areas
                        or duration is None
                        or pattern.source_duration_seconds != duration
                        or pattern.time_fractions != tuple(t / duration for t in range(0, duration + 1, 10800))
                    ):
                        raise ValueError("Invalid GSAM design pattern or native 3-hour timing")
                else:
                    if pattern.standard_area_km2 not in areas:
                        raise ValueError("Pattern area not on the declared standard-area axis")
                    if group.duration_seconds == 43200:
                        if pattern.kind != "alternative_12h":
                            raise ValueError("12-hour alternatives must be explicitly prepared")
                    elif (
                        pattern.kind not in ("avm", "individual")
                        or pattern.source_duration_seconds != group.duration_seconds
                    ):
                        raise ValueError("Invalid native GTSMR pattern kind or source duration")
                    if self.zone == "swwa" and pattern.kind == "avm":
                        raise ValueError("SW WA winter has no AVM")
                identity = (pattern.standard_area_km2, pattern.pattern_id)
                if identity in seen:
                    raise ValueError("Duplicate pattern identity")
                seen.add(identity)

    def _validate_gtsmr(self, group: PatternGroup) -> None:
        if group.season not in (SeasonKind.ANNUAL, SeasonKind.SUMMER, SeasonKind.WINTER):
            raise ValueError("GTSMR requires explicit annual, summer or winter source season")
        if self.zone == "swwa" and group.season is not SeasonKind.WINTER:
            raise ValueError("SW WA group must be winter")
        if self.zone == "inland" and group.season is SeasonKind.WINTER:
            raise ValueError("Inland winter is unsupported")
        if group.duration_seconds not in _STANDARD_DURATIONS:
            raise ValueError("Unsupported GTSMR duration")
        if group.duration_seconds == 432000 and (self.zone != "coastal" or group.season is SeasonKind.WINTER):
            raise ValueError("120 hours is restricted to the coastal annual/summer group")
        areas = group.standard_areas_km2
        if not areas or any(not 0 < _number(a) <= 150000 for a in areas):
            raise ValueError("Invalid standard-area axis")
        if any(b <= a for a, b in zip(areas, areas[1:])):
            raise ValueError("Standard areas must increase strictly")


@dataclass(frozen=True, slots=True)
class SelectedPattern:
    """Retain the selected pattern, event duration in seconds and catchment area in square kilometres."""

    method: Method
    zone: str | None
    season: SeasonKind | None
    duration_seconds: int
    catchment_area_km2: float
    pattern: TemporalPattern
    resource: ResourceReference | None = None


@dataclass(frozen=True, slots=True)
class RainfallInterval:
    """Record rainfall fraction, increment and cumulative depth on a clock in seconds."""

    start_seconds: int
    end_seconds: int
    fraction: float
    depth_mm: float
    cumulative_depth_mm: float


def _increment(depth: float, fraction: float) -> float:
    amount = depth * fraction
    if fraction < 0 or (depth > 0 and fraction > 0 and amount == 0):
        raise ValueError("Rainfall increment is not representable")
    return amount


@dataclass(frozen=True, slots=True)
class RainfallSeries:
    """Hold contiguous gross rainfall intervals that close to the selected depth in millimetres."""

    selection: SelectedPattern
    gross_depth_mm: float
    intervals: tuple[RainfallInterval, ...]

    def __post_init__(self) -> None:
        """Check recorded rainfall once, including series reconstructed without the generator."""
        _check_tuple(self.intervals)
        depth = _number(self.gross_depth_mm)
        if depth < 0 or not self.intervals:
            raise ValueError("A nonnegative gross depth and rainfall intervals are required")
        duration = _seconds(self.selection.duration_seconds)
        previous = 0.0
        end = 0
        for row in self.intervals:
            if (
                type(row.start_seconds) is not int
                or type(row.end_seconds) is not int
                or row.start_seconds != end
                or not end < row.end_seconds <= duration
            ):
                raise ValueError("Rainfall intervals must cover the declared duration contiguously")
            end = row.end_seconds
            fraction = _number(row.fraction)
            if not 0 <= fraction <= 1 or _number(row.depth_mm) != _increment(depth, fraction):
                raise ValueError("Parent rainfall intervals do not match their recorded fractions")
            cumulative = _number(row.cumulative_depth_mm)
            if not closes(previous + row.depth_mm, cumulative):
                raise ValueError("Cumulative rainfall differs from the recorded intervals")
            previous = cumulative
        if end != duration:
            raise ValueError("Rainfall intervals must cover the declared duration contiguously")
        if not closes(rainfall_sum(tuple(row.fraction for row in self.intervals)), 1.0):
            raise ValueError("Parent rainfall intervals do not match their recorded fractions")
        if not closes(rainfall_sum(tuple(row.depth_mm for row in self.intervals)), depth):
            raise ValueError("Gross rainfall mass does not close")

    @property
    def time_edges_seconds(self) -> tuple[int, ...]:
        """Return the contiguous clock used by every export adapter."""
        return (0, *(row.end_seconds for row in self.intervals))

    def interval_depths(self, gross_depth_mm: float) -> tuple[float, ...]:
        """Apply the original interval fractions directly, including for a dry parent."""
        depth = _number(gross_depth_mm)
        if depth < 0:
            raise ValueError("Gross depth must be nonnegative")
        return tuple(_increment(depth, row.fraction) for row in self.intervals)


def decode_temporal(value: object) -> PatternCatalog:
    """Decode a canonical prepared v1 JSON payload; never read original workbooks."""
    root = _record(value, "method zone groups")
    groups: list[PatternGroup] = []
    for raw_group in _array(root["groups"]):
        group = _record(raw_group, "season duration_seconds standard_areas_km2 patterns")
        patterns: list[TemporalPattern] = []
        for raw_pattern in _array(group["patterns"]):
            p = _record(
                raw_pattern,
                "pattern_id kind standard_area_km2 source_duration_seconds source_locator "
                "time_fractions cumulative_fractions",
            )
            patterns.append(
                TemporalPattern(
                    _text(p["pattern_id"]),
                    _text(p["kind"]),
                    None if p["standard_area_km2"] is None else _number(p["standard_area_km2"]),
                    None if p["source_duration_seconds"] is None else _seconds(p["source_duration_seconds"]),
                    _text(p["source_locator"]),
                    tuple(_number(v) for v in _array(p["time_fractions"])),
                    tuple(_number(v) for v in _array(p["cumulative_fractions"])),
                )
            )
        groups.append(
            PatternGroup(
                None if group["season"] is None else SeasonKind(_text(group["season"])),
                None if group["duration_seconds"] is None else _seconds(group["duration_seconds"]),
                tuple(_number(v) for v in _array(group["standard_areas_km2"])),
                tuple(patterns),
            )
        )
    return PatternCatalog(
        Method(_text(root["method"])),
        None if root["zone"] is None else _text(root["zone"]),
        tuple(groups),
    )


def gsam_standard_area(catchment_area_km2: float, standard_area_km2: float | None = None) -> float:
    """Select the nearest GSAM standard area from Table 4.1.

    Parameters
    ----------
    catchment_area_km2 : float
        Catchment area in square kilometres, from 1 to 40,000 inclusive.
    standard_area_km2 : float or None, optional
        Explicit standard area in square kilometres, when supplied for verification.

    Returns
    -------
    float
        Standard area in square kilometres. The larger value wins an exact midpoint tie.

    Raises
    ------
    ValueError
        If the catchment falls outside the GSAM area domain or the supplied
        standard area disagrees with the Table 4.1 selection.
    """
    area = _number(catchment_area_km2)
    if not 1 <= area <= 40_000:
        raise ValueError("Outside the GSAM area domain")
    selected = min(_GSAM_AREAS, key=lambda candidate: (abs(candidate - area), -candidate))
    if standard_area_km2 is not None and _number(standard_area_km2) != selected:
        raise ValueError("Explicit GSAM standard area conflicts with Table 4.1")
    return selected


def select_pattern(
    catalog: PatternCatalog,
    *,
    duration_seconds: int,
    catchment_area_km2: float,
    pattern_id: str,
    season: SeasonKind | None = None,
    standard_area_km2: float | None = None,
    resource: ResourceReference | None = None,
) -> SelectedPattern:
    """Select an exact temporal pattern for the method and event.

    Parameters
    ----------
    catalog : PatternCatalog
        Prepared temporal patterns for the applicable method.
    duration_seconds : int
        Storm duration in seconds.
    catchment_area_km2 : float
        Catchment area in square kilometres for pattern selection.
    pattern_id : str
        Required pattern identifier within the area and duration group.
    season : SeasonKind, optional
        Seasonal filter for methods with seasonal patterns.
    standard_area_km2 : float, optional
        Standard area in square kilometres for GTSMR or GSAM. Omit for GSDM.
    resource : ResourceReference, optional
        Source record to attach to the selection.

    Returns
    -------
    SelectedPattern
        Selected pattern, standard area where applicable and available provenance.

    Notes
    -----
    Geographic method applicability and adopted depth are the caller's responsibility.
    GSDM uses no standard area. GTSMR midpoint ties require an explicit choice.
    GSAM uses the larger standard area at a midpoint under Table 4.1.
    """
    duration = _seconds(duration_seconds)
    area = _number(catchment_area_km2)
    _text(pattern_id)
    if season is not None and type(season) is not SeasonKind:
        raise ValueError("Season must be an explicit SeasonKind")
    if catalog.method is Method.GSDM:
        if standard_area_km2 is not None:
            raise ValueError("GSDM has no standard-area selection")
        if not 900 <= duration <= 21600 or not 0 <= area <= 1000:
            raise ValueError("Outside the GSDM outer area/duration domain")
        group = catalog.groups[0]
        standard_area = None
    else:
        matches = tuple(g for g in catalog.groups if g.duration_seconds == duration and g.season == season)
        if len(matches) != 1:
            raise ValueError("Unsupported duration/season group")
        group = matches[0]
        if catalog.method is Method.GSAM:
            standard_area = gsam_standard_area(area, standard_area_km2)
        else:
            if not 1 <= area <= 150_000:
                raise ValueError("Outside the GTSMR area domain")
            distance = min(abs(a - area) for a in group.standard_areas_km2)
            nearest = tuple(a for a in group.standard_areas_km2 if abs(a - area) == distance)
            if standard_area_km2 is not None:
                standard_area = _number(standard_area_km2)
                if standard_area not in nearest:
                    raise ValueError("Explicit standard area must be a nearest area")
            elif len(nearest) != 1:
                raise ValueError("Equidistant standard areas require explicit selection")
            else:
                standard_area = nearest[0]
    patterns = tuple(p for p in group.patterns if p.pattern_id == pattern_id and p.standard_area_km2 == standard_area)
    if len(patterns) != 1:
        raise ValueError("Pattern unavailable at selected standard area")
    return SelectedPattern(catalog.method, catalog.zone, season, duration, area, patterns[0], resource)


def load_pattern(
    registry: Registry,
    resource_id: str,
    *,
    duration_seconds: int,
    catchment_area_km2: float,
    pattern_id: str,
    season: SeasonKind | None = None,
    standard_area_km2: float | None = None,
) -> SelectedPattern:
    """Select a pattern from a verified installed profile, retaining its reference.

    Parameters
    ----------
    registry : Registry
        Installed profile supplying the pattern catalogue.
    resource_id : str
        Identifier of the prepared temporal patterns.
    duration_seconds : int
        Storm duration in seconds.
    catchment_area_km2 : float
        Catchment area in square kilometres for pattern selection.
    pattern_id : str
        Required pattern identifier within the area and duration group.
    season : SeasonKind, optional
        Seasonal filter for methods with seasonal patterns.
    standard_area_km2 : float, optional
        Standard area in square kilometres for GTSMR or GSAM. Omit for GSDM.

    Returns
    -------
    SelectedPattern
        Selected pattern, standard area where applicable and available provenance.
    """
    if resource_id not in RESOURCE_IDS:
        raise IncompatibleResource(f"Unsupported temporal resource: {resource_id}")
    # The complete 1.2.0 profile uses different labels for GSAM and GSDM/GTSMR.
    if registry.metadata(resource_id)["units"] not in {"dimensionless", "dimensionless fractions", "fraction"}:
        raise IncompatibleResource("Temporal patterns require dimensionless fractions")
    catalog = registry.json_lookup(resource_id, SCHEMA, decode_temporal)
    if (catalog.method, catalog.zone) != RESOURCE_IDS[resource_id]:
        raise IncompatibleResource("Temporal resource identity does not match payload")
    return select_pattern(
        catalog,
        duration_seconds=duration_seconds,
        catchment_area_km2=catchment_area_km2,
        pattern_id=pattern_id,
        season=season,
        standard_area_km2=standard_area_km2,
        resource=registry.reference(resource_id),
    )


def rainfall_series(selection: SelectedPattern, gross_depth_mm: float, timestep_seconds: int) -> RainfallSeries:
    """Distribute an already selected gross depth in time.

    Parameters
    ----------
    selection : SelectedPattern
        Source pattern and positive event duration in seconds.
    gross_depth_mm : float
        Finite nonnegative gross rainfall depth in millimetres.
    timestep_seconds : int
        Positive interval length in whole seconds.

    Returns
    -------
    RainfallSeries
        Contiguous increments and cumulative depths in millimetres. The
        final interval is shorter when the timestep does not divide the duration.

    Notes
    -----
    Each increment is the gross depth multiplied by the difference between
    cumulative fractions at its two time boundaries. The calculation uses the
    supplied gross depth unchanged and retains zero-rainfall intervals.
    """
    depth = _number(gross_depth_mm)
    if depth < 0:
        raise ValueError("Gross depth must be nonnegative")
    duration = _seconds(selection.duration_seconds)
    step = _seconds(timestep_seconds)
    result: list[RainfallInterval] = []
    previous = 0.0
    for start in range(0, duration, step):
        end = min(start + step, duration)
        current = selection.pattern.cumulative_at(end / duration)
        fraction = current - previous
        result.append(RainfallInterval(start, end, fraction, _increment(depth, fraction), depth * current))
        previous = current
    return RainfallSeries(selection, depth, tuple(result))
