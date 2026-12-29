"""Windowed gross depth export. See docs/PMP10.md for the reader contract."""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from dataclasses import asdict, dataclass
from math import fsum, isclose, isfinite
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np
from numpy.typing import NDArray

from pmp_toolkit._publication import staged_output
from pmp_toolkit.gis.catchments import validated_crs
from pmp_toolkit.rainfall.temporal import RainfallSeries

if TYPE_CHECKING:
    from pmp_toolkit.methods.gsdm.grid import GriddedRainfall
    from pmp_toolkit.methods.gsdm.spatial import GsdmSpatialResult

# NetCDF4's compiled variable and attribute interfaces are dynamically typed.
# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false

Tile = tuple[NDArray[np.float64], NDArray[np.float64]]
TileReader = Callable[[slice, slice], Tile]


@dataclass(frozen=True, slots=True)
class GrossGrid:
    """Read north-first full-cell equivalent depths (NaN outside) and full physical cell areas in km²."""

    west: float
    north: float
    resolution_m: float
    width: int
    height: int
    crs: str
    duration_s: int
    gross_volume_mm_km2: float
    provenance: str
    read: TileReader

    @classmethod
    def from_gsdm(cls, grid: GriddedRainfall, spatial: GsdmSpatialResult) -> GrossGrid:
        """Build the gross rainfall grid from a GSDM grid and its spatial calculation receipt."""
        grid.validate(spatial)
        spec = grid.spec
        if spec.x_resolution != spec.y_resolution:
            raise ValueError("Square cells required")
        evidence = json.dumps(
            dict(
                scaling=asdict(spatial.scaling),
                normalisation_factor=grid.normalisation_factor,
                resources=[asdict(r) for r in spatial.resources],
                parent=spatial.parent.geometry_sha256,
                placement=asdict(spatial.fit.placement),
            ),
            allow_nan=False,
            sort_keys=True,
        )
        return cls(
            spec.west,
            spec.north,
            spec.x_resolution,
            spec.width,
            spec.height,
            grid.crs_wkt,
            grid.duration_s,
            spatial.gross_volume_mm_km2,
            evidence,
            lambda y, x: (grid.full_cell_gross_depth_mm[y, x], grid.full_area_km2[y, x]),
        )


def write_grid_rf(grid: GrossGrid, series: RainfallSeries, destination: Path, *, tile: int = 256) -> None:
    """Write gross gridded rainfall on its original interval clock.

    Parameters
    ----------
    grid : GrossGrid
        North-first grid of full-cell equivalent depths in millimetres, with
        physical cell areas in square kilometres and projected metre coordinates.
    series : RainfallSeries
        Matching temporal distribution, including all original dry intervals.
    destination : Path
        Output NetCDF path with an .nc extension.
    tile : int, optional
        Positive tile edge size in cells, at most 2048.

    Notes
    -----
    Apply each interval fraction to the selected grid depth after checking
    parent volume closure. Preserve simulation zero and exact ending times.
    """
    from netCDF4 import Dataset

    if destination.suffix.lower() != ".nc":
        raise ValueError("Expected .nc destination")
    if any(type(v) is not int or v <= 0 for v in (grid.width, grid.height, tile, grid.duration_s)) or tile > 2048:
        raise ValueError("Expected positive dimensions, seconds and tile size at most 2048")
    if not grid.provenance.strip() or series.selection.duration_seconds != grid.duration_s:
        raise ValueError("Grid provenance and matching storm duration required")
    if (
        not all(
            type(v) in (int, float) and isfinite(v)
            for v in (grid.west, grid.north, grid.resolution_m, grid.gross_volume_mm_km2)
        )
        or grid.resolution_m <= 0
        or grid.gross_volume_mm_km2 < 0
    ):
        raise ValueError("Invalid grid extent, resolution or volume")
    crs = validated_crs(grid.crs)
    if not crs.is_projected or any(axis.unit_conversion_factor != 1 for axis in crs.axis_info):
        raise ValueError("Projected metre coordinates required")
    area = series.selection.catchment_area_km2
    if (
        not isfinite(area)
        or area <= 0
        or not isclose(series.gross_depth_mm * area, grid.gross_volume_mm_km2, rel_tol=1e-9, abs_tol=1e-12)
    ):
        raise ValueError("Parent rainfall volume differs from grid")
    with staged_output(destination) as path, Dataset(str(path), "w", format="NETCDF4_CLASSIC") as ds:
        ds.title = "Gridded Rainfall"
        ds.source = "PMP Toolkit"
        ds.spatial_provenance = grid.provenance
        ds.temporal_provenance = json.dumps(asdict(series.selection), sort_keys=True, allow_nan=False)
        ds.createDimension("time", None)
        ds.createDimension("bounds", 2)
        for name, count, origin in (("x", grid.width, grid.west), ("y", grid.height, grid.north)):
            ds.createDimension(name, count)
            axis = ds.createVariable(name, "f8", (name,))
            axis.units = "m"
            axis.standard_name = f"projection_{name}_coordinate"
            axis.axis = name.upper()
            previous = None
            for start in range(0, count, tile):
                stop = min(start + tile, count)
                indices = np.arange(start, stop, dtype=np.float64)
                coords = origin + ((indices if name == "x" else indices - count) + 0.5) * grid.resolution_m
                if (
                    not np.isfinite(coords).all()
                    or (np.diff(coords) <= 0).any()
                    or (previous is not None and coords[0] <= previous)
                ):
                    raise ValueError("Grid coordinates cannot be represented")
                axis[start:stop] = coords
                previous = float(coords[-1])
        mapping = ds.createVariable("crs", "i4")
        mapping.spatial_ref = mapping.crs_wkt = crs.to_wkt()
        clock = ds.createVariable("time", "f8", ("time",))
        clock.units, clock.axis, clock.standard_name, clock.bounds = "hours", "T", "time", "time_bounds"
        seconds = series.time_edges_seconds
        if seconds[-1] > 2**53:
            raise ValueError("Rainfall clock exceeds the consecutive integer range of binary64")
        edges = np.array(seconds, dtype=np.float64) / 3600
        if (np.diff(edges) <= 0).any() or not np.array_equal(np.rint(edges * 3600), seconds):
            raise ValueError("Rainfall clock cannot be represented in hours")
        clock[:] = edges
        bounds = ds.createVariable("time_bounds", "f8", ("time", "bounds"))
        bounds[:] = np.column_stack((np.r_[0.0, edges[:-1]], edges))
        rain = ds.createVariable(
            "rainfall_depth",
            "f8",
            ("time", "y", "x"),
            fill_value=-999.0,
            chunksizes=(1, min(tile, grid.height), min(tile, grid.width)),
            zlib=True,
            complevel=2,
        )
        rain.units, rain.grid_mapping = "mm", "crs"
        rain.set_var_chunk_cache(4 * 1024**2, 521, 0.75)

        def volumes() -> Iterator[float]:
            for bottom in range(0, grid.height, tile):
                top = min(bottom + tile, grid.height)
                for left in range(0, grid.width, tile):
                    right = min(left + tile, grid.width)
                    depth, areas = grid.read(slice(grid.height - top, grid.height - bottom), slice(left, right))
                    shape = (top - bottom, right - left)
                    if any(np.ma.isMaskedArray(a) or a.shape != shape or a.dtype != np.float64 for a in (depth, areas)):
                        raise ValueError("Wrong tile shape, mask or dtype")
                    if not np.isfinite(areas).all() or (areas <= 0).any() or np.isinf(depth).any() or (depth < 0).any():
                        raise ValueError("Invalid full cell area or rainfall")
                    inside = ~np.isnan(depth)
                    if inside.any():
                        yield float(np.sum(depth[inside] * areas[inside]))
                    for i, fraction in enumerate((0.0, *(row.fraction for row in series.intervals))):
                        values = depth * fraction
                        if fraction > 0 and ((depth > 0) & (values == 0)).any():
                            raise ValueError("Rainfall increment underflow")
                        rain[i, bottom:top, left:right] = np.where(inside, values, -999.0)[::-1]

        partials = volumes()
        first = next(partials, None)
        if first is None:
            raise ValueError("Grid has no active cells")
        total = first + fsum(partials)
        if not isclose(total, grid.gross_volume_mm_km2, rel_tol=1e-9, abs_tol=1e-12):
            raise ValueError("Gross grid volume mismatch")
