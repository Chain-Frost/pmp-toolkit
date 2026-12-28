"""Run each case in its own process and record Linux peak RSS in KiB."""

import sys
from pathlib import Path
from time import perf_counter

import numpy as np

from pmp_toolkit.core.models import Method
from pmp_toolkit.rainfall.netcdf import GrossGrid, Tile, write_grid_rf
from pmp_toolkit.rainfall.temporal import SelectedPattern, TemporalPattern, rainfall_series


def read(y: slice, x: slice) -> Tile:
    shape = (y.stop - y.start, x.stop - x.start)
    return np.full(shape, 100.0), np.full(shape, 0.0001)


def main(size: int, tile: int, destination: Path) -> None:
    area = size**2 * 0.0001
    grid = GrossGrid(500000, 6400000, 10, size, size, "EPSG:7850", 3600, area * 100, "synthetic", read)
    pattern = TemporalPattern("benchmark", "gsdm", None, None, "synthetic", (0, 1), (0, 1))
    series = rainfall_series(SelectedPattern(Method.GSDM, None, None, 3600, area, pattern), 100, 600)
    start = perf_counter()
    write_grid_rf(grid, series, destination, tile=tile)
    print(size, tile, perf_counter() - start, destination.stat().st_size)
    if sys.platform == "linux":
        import resource

        print("Peak RSS (KiB)", resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)


if __name__ == "__main__":
    main(int(sys.argv[1]), int(sys.argv[2]), Path(sys.argv[3]))
