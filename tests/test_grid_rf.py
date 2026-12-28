"""Independent HDF5 readback. Absolute tolerance 1e-12 mm km² for the small control."""

from dataclasses import replace
from pathlib import Path

import h5py
import numpy as np
import pytest
from numpy.typing import NDArray

from pmp_toolkit.core.models import Method
from pmp_toolkit.methods.gsdm.dda import LoadedDda
from pmp_toolkit.methods.gsdm.engine import calculate_gsdm
from pmp_toolkit.methods.gsdm.grid import GridSpec, grid_rainfall
from pmp_toolkit.methods.gsdm.spatial import SpatialScaling, calculate_spatial
from pmp_toolkit.rainfall.netcdf import GrossGrid, Tile, write_grid_rf
from pmp_toolkit.rainfall.temporal import (
    RainfallInterval,
    RainfallSeries,
    SelectedPattern,
    TemporalPattern,
    rainfall_series,
)
from tests.gsdm_fixtures import PLACEMENT, TABLE, TEMPLATE, estimate_input, parent_box
from tests.gsdm_fixtures import dda as dda

# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false, reportUnknownVariableType=false
# pyright: reportUnknownArgumentType=false


def test_tiled_grid_rf(tmp_path: Path) -> None:
    depth = np.array([[1.0, 0.0, np.nan, 9.0, 5.0], [10.0, 11.0, 12.0, 13.0, 14.0], [22.0, 23.0, 24.0, 25.0, 26.0]])
    areas = np.full_like(depth, 0.01)
    volume = float(np.nansum(depth) * 0.01)
    grid = GrossGrid(
        500000, 6400000, 100, 5, 3, "EPSG:7850", 1000, volume, "test gross", lambda y, x: (depth[y, x], areas[y, x])
    )
    pattern = TemporalPattern("id", "gsdm", None, None, "test", (0, 0.4, 0.8, 1), (0, 0.25, 0.25, 1))
    series = rainfall_series(SelectedPattern(Method.GSDM, None, None, 1000, 0.14, pattern), volume / 0.14, 400)
    direct: NDArray[np.float64] = np.stack(
        [np.where(np.isnan(depth), -999.0, depth * f)[::-1] for f in (0.0, 0.25, 0.0, 0.75)]
    )
    for size in (1, 2, 8):
        path = tmp_path / f"rain-{size}.nc"
        write_grid_rf(grid, series, path, tile=size)
        with h5py.File(path, "r") as ds:

            def field(name: str) -> h5py.Dataset:
                value = ds[name]
                assert isinstance(value, h5py.Dataset)
                return value

            np.testing.assert_array_equal(field("x")[:], [500050, 500150, 500250, 500350, 500450])
            np.testing.assert_array_equal(field("y")[:], [6399750, 6399850, 6399950])
            np.testing.assert_allclose(field("time")[:] * 3600, [0, 400, 800, 1000])
            np.testing.assert_allclose(field("time_bounds")[:] * 3600, [[0, 0], [0, 400], [400, 800], [800, 1000]])
            assert field("rainfall_depth").compression == "gzip"
            data = field("rainfall_depth")[:]
            np.testing.assert_array_equal(data, direct)
            totals = np.sum(np.where(data == -999.0, 0.0, data) * areas[::-1], axis=(1, 2))
            np.testing.assert_allclose(totals, [0, volume * 0.25, 0, volume * 0.75], atol=1e-12, rtol=0)
            assert sum(totals) == pytest.approx(volume, abs=1e-12)
    bad = tmp_path / "bad.nc"

    def doubled(y: slice, x: slice) -> Tile:
        return depth[y, x] * 2, areas[y, x]

    def whole(y: slice, x: slice) -> Tile:
        return depth, areas

    end = 2**54
    oversized = RainfallSeries(
        replace(series.selection, duration_seconds=end + 1),
        series.gross_depth_mm,
        (
            RainfallInterval(0, end, 1.0, series.gross_depth_mm, series.gross_depth_mm),
            RainfallInterval(end, end + 1, 0.0, 0.0, series.gross_depth_mm),
        ),
    )
    with pytest.raises(ValueError, match="clock"):
        write_grid_rf(replace(grid, duration_s=end + 1), oversized, bad)
    assert not bad.exists()
    for invalid in (
        replace(grid, crs="EPSG:4283"),
        replace(grid, duration_s=999),
        replace(grid, read=doubled),
        replace(grid, read=whole),
    ):
        with pytest.raises(ValueError):
            write_grid_rf(invalid, series, bad, tile=2)
        assert not bad.exists()


def test_grid_rf_preserves_adopted_and_climate_scaling(tmp_path: Path, dda: LoadedDda) -> None:
    parent = parent_box()
    result = calculate_spatial(
        parent,
        TEMPLATE,
        PLACEMENT,
        calculate_gsdm(estimate_input(parent), dda),
        dda,
        TABLE,
        scaling=SpatialScaling(250, "adopted control", 1.2, "climate control"),
    )
    grid = grid_rainfall(result, GridSpec(-2000, -2999000, 1000, 1000, 4, 3))
    pattern = TemporalPattern("clock", "gsdm", None, None, "test", (0, 1), (0, 1))
    series = rainfall_series(SelectedPattern(Method.GSDM, None, None, 3600, 4.5, pattern), 300, 1000)
    path = tmp_path / "scaled.nc"
    write_grid_rf(GrossGrid.from_gsdm(grid, result), series, path, tile=3)
    with h5py.File(path, "r") as ds:
        field = ds["rainfall_depth"]
        assert isinstance(field, h5py.Dataset)
        data = field[:]
        assert (data[:, 0, :] == -999).all()
        volumes = (np.where(data == -999.0, 0.0, data) * grid.full_area_km2[::-1]).sum(axis=(1, 2))
        np.testing.assert_allclose(volumes, [0, 375, 375, 375, 225], atol=1e-12, rtol=0)
