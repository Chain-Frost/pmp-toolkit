# WP11 shared-boundary integration acceptance

## Scope and retained baseline

This bounded correction addresses [PR #44's geographic partition finding](https://github.com/Chain-Frost/pmp-toolkit/pull/44#discussion_r4731097481).
The starting WP11 head is `413299ebad95f44fa37a51602ae0e1cf47492e7b`.
Main `7949789dce3504ba9a29f38ab75e7dc34919bb21` was incorporated while
preserving WP11/main ancestry, climate, workflow and merged model-export
functionality. Final commit, hosted CI and review identities are recorded
on PR #44.

The accepted v2 ellipse parameters, immutable `0.1.0-local.wp11.2` profile,
prescribed areas and existing worksheet/Windows private replay evidence
remain unchanged. No original source preparation, refitting or 49-row
private worksheet replay was repeated. See the
[owner decision](https://github.com/Chain-Frost/pmp-toolkit/issues/13#issuecomment-7254796264)
and [retained CRS replay](https://github.com/Chain-Frost/pmp-toolkit/issues/13#issuecomment-7254729517).

## Defect and correction

The original implementation independently segmentized each child before
projection. New child vertices on a parent edge changed the sample locations;
nonlinear projection then produced different straight-segment approximations
of the supposedly shared boundary. Five valid geographic regression cases
failed containment on the original code. Four source gap/overlap cases were
also refused for the projection artefact before the true source defect was
identified (initial new-case baseline: 9 failed, 3 passed).

`reproject_polygon_partition` validates the exact common-source partition
first, nodes the shared source boundary network, projects each interior atom
once and reuses its reversed path for the adjacent face. Parent junctions
interpolate on the original parent's projected chords. Both all individual
target faces and the grouped children must exactly partition the same noded
target parent. Source-face ownership is checked using full coverage. Input,
segmentization and actual projected-coordinate budgets are enforced.

No snapping, buffer, topology repair or new geometry tolerance is used.
The original calculation parent, fitted ellipses and rings are not replaced.
Floating-point insertion on an existing chord can fail exact collinearity
against an unsegmented edge; the consistently noded validation parent avoids
that predicate artefact. Existing per-ring and raw/normalised/gross area and
volume checks remain at their original `1e-9` relative / `1e-12` absolute
numerical bounds. True source defects at `1e-12` degrees are still refused.

Native projected input in the calculation CRS retains its exact geometry.
Other-CRS child inputs retain the prior strict calculation-frame validation;
this correction does not infer a common original partition for them.

## Public synthetic regression coverage

The 14 new spatial cases cover GDA94 and GDA2020, local LAEA and explicit
MGA calculation frames, parent-edge subdivisions, asymmetric child vertices,
reversed rings, a slanted three-child T-junction, holes, multipart components
and projected-source-to-different-projected-frame calculation. They also
cover true gaps, overlaps, outside coverage and invalid geometry refusals.

Invariants include unchanged parent/ring WKB, prescribed fully filled area,
independent partial intersections, child ordering and source identity,
raw/normalised/climate volume closure, caller-selected output CRS and grid
closure. The 61-test spatial module passes after the final topology checks.

Six new model-export cases pass actual GSDM `SubareaGrossDepth` receipts to
`storm_from_spatial_depths`, RORB STM and TUFLOW CSV. Raw, normalised and
climate-adjusted stages are each checked with wet and dry final bins. Native
record/CSV consumption checks physical areas, clocks, reordered IDs, dry
intervals, per-series depths and whole-event volume without factor
reapplication. Published PyRORB `26.11.29.2` was used.

## Local and installed verification

Linux Python 3.11.18: Ruff check/format and strict Pyright passed (zero errors
or warnings). All 197 tests in the final focused integration selection passed:

```sh
python -m pytest -q tests/test_gsdm_spatial.py tests/test_gsdm_spatial_resources.py \
  tests/test_gsdm_model_exports.py tests/test_gis_catchments.py tests/test_model_exports.py \
  tests/test_climate_seasonal.py tests/test_scenario_data.py \
  tests/test_workflow.py tests/test_rule_workflow.py
```

Both distributions built successfully. The repository's standard wheel/sdist
content and isolated offline smoke checks passed on Python 3.11.18.

| Artifact | SHA-256 |
| --- | --- |
| `pmp_toolkit-0.1.0.dev1-py3-none-any.whl` | `871b535074717ccd3dcbe7a28ab0c5a4c939a59c3a9356c8f3f088e716cf2c67` |
| `pmp_toolkit-0.1.0.dev1.tar.gz` | `efae970e7767767c5e564135c515408394783e5a79c290b1851b4abf32d18206` |

Fresh installed environments on Python 3.11.18 and 3.14.10 each passed all
20 new spatial/export cases (47 earlier spatial tests deliberately deselected).
Installation used local wheelhouses with `--no-index`; execution used isolated
interpreters outside the source tree, disabled PROJ networking and refused
Python socket connections. All 38 installed package files were compared
byte-for-byte with the wheel. Only public synthetic fixture preparation was
available; no original reference files or private packs were used.

Shapely 2.2.0 / GEOS 3.14.1 was used on both interpreters. Python 3.11 used
PyProj 3.7.2 / PROJ 9.5.1; Python 3.14 used PyProj 3.8.0 / PROJ 9.8.1.
Exact final source and hosted review/check evidence
is retained in PR #44 rather than inferred from the earlier 357-test baseline.

## Separate engineering responsibilities

This verifies the bounded software correction and exporter integration.
Site-specific catchment quality, chosen placement/orientation, appropriate
projection, model-area/ID mapping and engineering adoption remain external
responsibilities. Existing worksheet precision discrepancies and broader
scientific qualification stay in #20. No global optimisation, flood/PMF
qualification, new native solver execution, data release or software
publication is claimed.
