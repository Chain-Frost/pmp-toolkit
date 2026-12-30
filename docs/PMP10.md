# Placement comparisons, gross rainfall grids and Word templates

## Compare placements (#99)

Use the same parent, DDA estimate, Table 2, template and child polygons as
[the spatial calculation](../tests/test_placement_comparison.py). Each centre
requires a CRS and evidence. Angles rotate the supplied template clockwise
from its unrotated orientation (projected grid axes or true north at a geographic
anchor). No automatic translation, best orientation or flood ranking is inferred.

```python
from pmp_toolkit.methods.gsdm.sensitivity import StormCentre, compare_placements

reference = StormCentre("A", x, y, crs, 0, "Project reference")
alternate = StormCentre("B", x, y, crs, 90, "Rotation sensitivity")
comparison = compare_placements(
    parent,
    template,
    reference,
    (alternate,),
    estimate,
    dda,
    table2,
    children,
)
comparison.write(output_directory)
```

The first row is the reference. Read the subarea changes in mm in
placements.csv and the contours, parent and raw rings in each ID-keyed
GeoPackage (filename in the CSV, omitted for refused rows). A missing
reference leaves changes blank. The typed row retains the exact spatial
receipt and refusals. Pass an explicit SpatialScaling to normalise to an
evidenced adopted depth. Use the same temporal selection for all alternatives
when generating gross storms. A candidate changing the reference calculation frame or depth basis is refused.
Use a common projected CRS for translated centres.

To compare flood response, run each accepted rainfall field through the same
independently reviewed loss, routing and hydraulic models. Hold other inputs,
initial conditions and clocks fixed. Compare peak flows, levels and timing at
the same locations. A rainfall delta alone cannot establish a critical flood.
See the [paired BC export](MODEL_EXPORTS.md#write-a-standalone-tuflow-bc-database).

## Windowed export (#102)

Install the netcdf extra. The target is the [TUFLOW Classic/HPC 2026.3
gridded rainfall interface](https://docs.tuflow.com/classic-hpc/manual/2026.3/07-Boundaries-and-Initial-Conditions.html)
and [NetCDF format description](https://wiki.tuflow.com/TUFLOW_NetCDF_Rainfall_Format).
Format testing only. No native reader qualification. The documented example
shows classic storage and single precision. This experimental export uses
losslessly compressed NetCDF-4 classic-model storage and float64 depths.
Check support in the intended executable before engineering use.

```python
from pmp_toolkit.rainfall.netcdf import GrossGrid, write_grid_rf

grid = GrossGrid.from_gsdm(gridded_rainfall, spatial_result)
write_grid_rf(grid, series, output_directory / "event.nc", tile=256)
```

The existing GSDM overlay budget remains in force. Its receipt validation uses whole-grid arrays.
The bounded memory benchmark covers the windowed writer only. For a larger previously
qualified grid supply GrossGrid with a window reader as in the benchmark.
Return north-first float64 full-cell equivalent gross mm and full cell areas
(km²) for the requested row and column slices. Use NaN only outside coverage.
The caller supplies the physical area and provenance. A volume check cannot
prove geographic alignment. Projected metre axes and square cells are required.

The file stores rainfall_depth(time,y,x) in NetCDF C order, increasing cell
centre coordinates and CRS WKT. Fill is -999, distinct from dry zero.
Time is simulation hours from zero, with a zero initial slice and depths
for preceding intervals including the final shortened interval. Bounds
preserve the source clock. No trailing timestep, remapping, losses, climate
adjustment or ARF is added. Check model start/end behaviour outside this
clock separately. The supplied gross parent volume and tile sum must agree
within relative 1e-9 or absolute 1e-12 mm km². Publication is exclusive.

### Synthetic benchmark

Run each case with a new destination, e.g.
`python scripts/benchmark_grid_rf.py 4096 128 large.nc`.
Linux CPython 3.12.16, NumPy 2.5.5, netCDF4 1.7.6, libnetcdf 4.10.1.
Six equal intervals plus simulation zero, constant 100 mm total on 10 m
cells. Process maximum RSS includes imports. File sizes reflect unusually
compressible input. Single runs, no timing guarantees.

| Grid side | Tile side | Seconds | Peak KiB | Bytes |
|---:|---:|---:|---:|---:|
| 512 | 128 | 0.19 | 93052 | 113549 |
| 2048 | 128 | 1.01 | 93564 | 1294814 |
| 4096 | 128 | 3.49 | 97060 | 5079552 |
| 2048 | 256 | 0.82 | 97192 | 1126670 |
| 2048 | 2048 | 1.10 | 321540 | 1083369 |

[Independent h5py readback](../tests/test_grid_rf.py) compares three tile
sizes against an explicit array and reconstructs each interval volume.

## Corporate Word styles (#103)

Pass `template=path.read_bytes()` to render_docx or write_assessment.
Use only an authorised, trusted DOCX. This validation is not a document
sanitiser. Keep private headers, metadata and outputs outside public CI.
Use one empty section, a single column, no body elements, macros, external
links or embedded objects. Define paragraph styles Normal, Title, Heading 1,
Heading 2, Body Text, Caption, Caption Table and Caption Figure, character
style Strong and table style Table Grid. The mapping is by exact name.
Headers and footers are inherited. Fields are not evaluated. The report
sets portrait A4 with 25 mm horizontal margins and 15 mm vertical margins.
Captions are numbered separately as editable text. Core identifier stores
the template SHA-256. No template path is recorded. Default rendering is
unchanged. Check the intended corporate template in Word before adoption.
