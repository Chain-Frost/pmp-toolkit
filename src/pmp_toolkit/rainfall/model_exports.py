"""Model-neutral gross interval rainfall for downstream model exports."""

import csv
import io
from dataclasses import dataclass
from itertools import pairwise
from math import fsum, isclose, isfinite
from pathlib import Path

from pmp_toolkit.rainfall.temporal import RainfallSeries


def _tuple(value: object) -> None:
    if not isinstance(value, tuple):
        raise ValueError("Expected an immutable tuple")


def _identity(value: object) -> None:
    if not isinstance(value, str) or not value.strip() or value != value.strip() or any(c in value for c in "\r\n\0"):
        raise ValueError("Expected a nonblank, single-line identity without surrounding whitespace")


def _number(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("Expected a finite nonnegative number")
    try:
        result = float(value)
    except OverflowError as exc:
        raise ValueError("Expected a finite nonnegative number") from exc
    if not isfinite(result) or result < 0:
        raise ValueError("Expected a finite nonnegative number")
    return result


def _sum(values: tuple[float, ...]) -> float:
    try:
        return _number(fsum(values))
    except OverflowError as exc:
        raise ValueError("Rainfall total is not representable") from exc


def _volume(area_km2: float, depth_mm: float) -> float:
    # 1 km² × 1 mm = 1,000 m³.
    result = _number(area_km2 * depth_mm * 1000)
    if area_km2 > 0 and depth_mm > 0 and result == 0:
        raise ValueError("Rainfall volume underflow")
    return result


def _close(actual: float, expected: float) -> bool:
    return isclose(actual, expected, rel_tol=1e-12, abs_tol=0)


@dataclass(frozen=True, slots=True)
class SubareaRainfall:
    """An already distributed gross depth and its ordered interval depths."""

    subarea_id: str
    area_km2: float
    gross_depth_mm: float
    depths_mm: tuple[float, ...]

    def __post_init__(self) -> None:
        _identity(self.subarea_id)
        if _number(self.area_km2) <= 0:
            raise ValueError("Subarea area must be positive for volume accounting")
        _tuple(self.depths_mm)
        if not self.depths_mm:
            raise ValueError("At least one interval required")
        if not _close(_sum(tuple(_number(depth) for depth in self.depths_mm)), _number(self.gross_depth_mm)):
            raise ValueError("Subarea interval depths do not match declared gross depth")
        if not _close(self.volume_m3, _volume(self.area_km2, self.gross_depth_mm)):
            raise ValueError("Subarea volume does not close")

    @property
    def total_depth_mm(self) -> float:
        return _sum(self.depths_mm)

    @property
    def volume_m3(self) -> float:
        return _sum(tuple(_volume(self.area_km2, depth) for depth in self.depths_mm))


@dataclass(frozen=True, slots=True)
class GrossStorm:
    """One event on a common integer-second clock; not a native model file."""

    event_id: str
    depth_kind: str
    depth_reference: str
    time_edges_seconds: tuple[int, ...]
    subareas: tuple[SubareaRainfall, ...]
    rainfall_kind: str = "gross"

    def __post_init__(self) -> None:
        _identity(self.event_id)
        _identity(self.depth_reference)
        if self.rainfall_kind != "gross":
            raise ValueError("Only gross interval-depth rainfall is supported")
        if self.depth_kind not in ("historical", "scenario"):
            raise ValueError("Explicit historical or scenario depth identity required")
        _tuple(self.time_edges_seconds)
        _tuple(self.subareas)
        edges = self.time_edges_seconds
        if (
            len(edges) < 2
            or any(type(edge) is not int for edge in edges)
            or edges[0] != 0
            or any(start >= end for start, end in pairwise(edges))
        ):
            raise ValueError("Time edges must be strictly increasing integer seconds starting at zero")
        if not self.subareas or any(type(area) is not SubareaRainfall for area in self.subareas):
            raise ValueError("Explicit nonempty subarea rainfall required")
        if len({area.subarea_id for area in self.subareas}) != len(self.subareas):
            raise ValueError("Duplicate subarea identity")
        if any(len(area.depths_mm) != len(edges) - 1 for area in self.subareas):
            raise ValueError("Every subarea must cover exactly the common intervals")
        _number(self.total_area_km2)
        if not _close(self.total_volume_m3, _sum(self.interval_volumes_m3)):
            raise ValueError("Aggregate interval volume does not close")
        if _number(self.mean_depth_mm) == 0 and self.total_volume_m3 > 0:
            raise ValueError("Mean rainfall depth underflow")

    @property
    def total_area_km2(self) -> float:
        return _sum(tuple(area.area_km2 for area in self.subareas))

    @property
    def interval_volumes_m3(self) -> tuple[float, ...]:
        return tuple(
            _sum(tuple(_volume(area.area_km2, area.depths_mm[i]) for area in self.subareas))
            for i in range(len(self.time_edges_seconds) - 1)
        )

    @property
    def total_volume_m3(self) -> float:
        return _sum(tuple(area.volume_m3 for area in self.subareas))

    @property
    def mean_depth_mm(self) -> float:
        return self.total_volume_m3 / 1000 / self.total_area_km2

    @property
    def uniform_timestep_seconds(self) -> int | None:
        steps = {end - start for start, end in pairwise(self.time_edges_seconds)}
        return next(iter(steps)) if len(steps) == 1 else None

    def to_csv(self) -> str:
        """Deterministic long-form neutral interchange, not a TUFLOW BC CSV."""
        stream = io.StringIO(newline="")
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(
            (
                "event_id",
                "depth_kind",
                "depth_reference",
                "rainfall_kind",
                "subarea_id",
                "area_km2",
                "start_seconds",
                "end_seconds",
                "depth_mm",
                "gross_depth_mm",
            )
        )
        for area in self.subareas:
            for (start, end), depth in zip(pairwise(self.time_edges_seconds), area.depths_mm, strict=True):
                writer.writerow(
                    (
                        self.event_id,
                        self.depth_kind,
                        self.depth_reference,
                        self.rainfall_kind,
                        area.subarea_id,
                        area.area_km2,
                        start,
                        end,
                        depth,
                        area.gross_depth_mm,
                    )
                )
        return stream.getvalue()

    def write_csv(self, path: Path) -> None:
        """Create a new neutral CSV without overwriting an existing file."""
        if path.suffix.lower() != ".csv":
            raise ValueError("Neutral rainfall output requires a .csv extension")
        payload = self.to_csv()
        with path.open("x", encoding="utf-8", newline="") as stream:
            stream.write(payload)


def storm_from_series(
    *,
    event_id: str,
    depth_kind: str,
    depth_reference: str,
    series: tuple[tuple[str, float, RainfallSeries], ...],
) -> GrossStorm:
    """Project WP10 series without reapplying any rainfall factor.

    The explicit subarea area is physical partition area, not the area used to
    select a temporal pattern. Partition/coverage verification belongs upstream.
    """
    _tuple(series)
    edges: tuple[int, ...] | None = None
    subareas: list[SubareaRainfall] = []
    for subarea_id, area_km2, rainfall in series:
        if not rainfall.intervals:
            raise ValueError("Missing rainfall intervals")
        candidate = (rainfall.intervals[0].start_seconds, *(row.end_seconds for row in rainfall.intervals))
        if (
            any(
                row.start_seconds != start or type(row.start_seconds) is not int
                for row, start in zip(rainfall.intervals, candidate[:-1], strict=True)
            )
            or candidate[-1] != rainfall.selection.duration_seconds
        ):
            raise ValueError("Rainfall intervals do not cover the declared duration contiguously")
        if edges is not None and edges != candidate:
            raise ValueError("Subarea rainfall clocks differ")
        edges = candidate
        subareas.append(
            SubareaRainfall(
                subarea_id, area_km2, rainfall.gross_depth_mm, tuple(r.depth_mm for r in rainfall.intervals)
            )
        )
    if edges is None:
        raise ValueError("At least one rainfall series required")
    return GrossStorm(event_id, depth_kind, depth_reference, edges, tuple(subareas))
