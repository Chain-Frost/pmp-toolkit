# Current capability status

This is a capability index, not a new acceptance register.
For installation use the [current standard release](RELEASE.md#current-standard-release).
The [workflow matrix](WORKFLOW_REGRESSION.md) and [numerical review](validation/numerical-dispositions.md)
describe supported cases and open differences in this checkout.
See the [GTSMR correction](RELEASE_READINESS.md#native-gtsmr-polygons) before reusing older results.

**Standard releases** — use the [latest standard release](https://github.com/Chain-Frost/pmp-toolkit/releases/latest)
and the matching [publication receipt](https://github.com/Chain-Frost/pmp-toolkit/issues/1).

See the [v0.1.10 publication receipt](https://github.com/Chain-Frost/pmp-toolkit/issues/1#issuecomment-8177972443)
for a verified software checkpoint and the [single-ZIP acceptance](https://github.com/Chain-Frost/pmp-toolkit/issues/1#issuecomment-8155445581)
for the tested v0.1.8 pairing. For new assessments follow [installation](INSTALL.md)
and record the exact wheel and both selected data identities where applicable.

## Assessment capabilities

| Capability | Implemented and bounded acceptance | Remaining limitations / adoption |
|---|---|---|
| Contracts, GIS, offline registry | v1 typed requests/results, polygon and screening routes, pinned prepared profiles and native grid reads | GDA94/GDA2020, WGS84 interchange; no legacy datum support, inferred geometry repair or invented coverage |
| GSDM depth | Manual terrain/elevation inputs, native EPW/104.5, DDA and candidate rounding; bounded installed acceptance | No automatic DEM processing (#9); preserve rough endpoint limitations and Sorell 45 min +10 mm discrepancy |
| GTSMR depth and envelope | Annual coastal/inland and SW WA winter tables, working log-area interpolation, constrained envelope; bounded installed acceptance | Retain A annual 72 h +10 mm published-final residual and B winter 36 h 350 mm lower bound vs published 340 mm; explicit 12 h omission in accepted annual example, no automatic 12 h adoption |
| Temporal | Source pattern selection, gross interval series and mass closure | Respect method/season/duration/area eligibility, including explicit 12 h alternatives; no silent substitution |
| GTSMR spatial | Native TAF, separate raw and normalized depths/volumes, checked independent parent target, scenario scaling and installed GIS readback | Raw imbalance is diagnostic; normalized design pathway per HRS8 Eq (11); site partition and input review |
| GSDM spatial | Accepted analytic ellipse parameters, geographic partition correction, GSDM model-format checks and installed GIS readback | Site-specific placement/orientation, factors and adoption; no global maximisation claim or runtime trace/refit |
| Seasonal / climate | Explicit seasonal candidates, ARR scenarios; see [climate and seasonal inputs](CLIMATE_SEASONAL.md) | Preserve source season limits, 2.5 h development-only approximation and single factor application; no automatically adopted future climate curve |
| Applicability and workflow | Installed source-backed rule loader, `assess` and `assess-polygon`, explicit candidate/batch/envelope/storm/scenario interfaces | Three-hour automatic GSDM floor; 5 km conservative project screen (source positional accuracy unknown); retain uncertain/blocked cases and explicit evidenced manual route. Longer geographic qualification under #54 |
| Model exports | Gross rainfall STM and TUFLOW BC data CSV via optional PyRORB; independent parent-volume check for design route | Caller verifies model order/geometry; no losses, ARF, runoff or PMF |
| Reports | Editable A4 DOCX, 25 mm horizontal margins, named styles/distinct captions, typed plot data and GIS outputs; Word acceptance (31 pages) and canonical output checks | Optional [corporate template](PMP10.md) (#103); no HTML/PDF/LibreOffice dependency; site-specific review |
| Data preparation | [One ZIP](DATAPACK.md#current-profiles), 27 baseline resources and nine pre-burst series, four lossless native Float64 grids, EPSG:4283 assignment only; six relocated QGIS layers and separate rule binding verified | Keep source notices, attribution, transformation records and immutable profile pins; no source conversion at runtime |
| GSAM | [Ordinary evidence-bound preliminary depth, scoped applicability, annual AVM, modified TAF, reporting and gross exports](GSAM_QUALIFICATION.md); baseline selection via `project.json` | Independent case eligibility within source region/area/duration limits; no automatic national GSAM calculation; transition, envelope, anchor and 12 h alternatives conditional |
| WA transition | [Explicit paired assessment](WA_TRANSITION.md), supported Coastal GTSMR preserved; ordinary GSAM WA eligibility corrected; installed 24 h control gives 610 mm preliminary | No WA Inland GSAM numerical domain supplied; GSAM remains blocked, partial overlap uncertain; separate pinned contexts, no adoption |
| WCTas | Applicability/external-method representation only | Long-term deferred (#70); no unsupported calculation |
| DEM and rare AEP | Explicit user-supplied elevation or elevation factor and terrain fractions | Entire DEM scope long-term deferred (#9/#33); [Experimental annual interpolation](RARE_RAINFALL.md) pending ARR example reconciliation (#62); alternative probabilistic PMP-depth estimation excluded |

Retain the [exact installed scientific receipt](https://github.com/Chain-Frost/pmp-toolkit/issues/20#issuecomment-7277336817), published
asset receipts and original discrepancies. A successful computation, source
admission or software release is not site-specific engineering adoption.
The practical workflow, code simplification, broader applicability and
real-project assessment tranche is coordinated in [#1](https://github.com/Chain-Frost/pmp-toolkit/issues/1).
New scientific extensions do not gate the already accepted bounded release.
See [CLI](CLI.md), [model exports](MODEL_EXPORTS.md), [Datapack](DATAPACK.md)
and [verification](VERIFICATION.md).

## Additional workflows

- [Compare placements](PMP10.md) or [climate scenarios](CLI.md#compare-multiple-scenarios) against a common baseline. Selection remains an engineering decision.
- [Historical annual GSAM complete storms](MODEL_EXPORTS.md#automatic-gsam-pre-burst) require separate pre-burst selection and [longer-duration checks](STORM_CONSISTENCY.md).
- [Windowed NetCDF export and corporate Word styles](PMP10.md) require project-specific model and template checks. NetCDF is experimental.

## Earlier release checkpoints

The verified [v0.1.7 checkpoint](https://github.com/Chain-Frost/pmp-toolkit/issues/1#issuecomment-8149117588)
includes the [native sampling and storm evidence corrections](https://github.com/Chain-Frost/pmp-toolkit/pull/117)
and [declared engineering units](COMMON_CONTRACTS.md#declared-engineering-units).
Its Windows 3.11 and 3.14 installed checks used the 27-resource baseline.
For supported historical annual complete storms, verify both profiles in
the [v1.4.0 complete ZIP](DATAPACK.md#use-datapack-v140). See
[storm consistency](STORM_CONSISTENCY.md) for the
longer-duration evidence required for gross rainfall export.

**Historical v1 software:** [published dev3](https://github.com/Chain-Frost/pmp-toolkit/releases/tag/v0.1.0.dev3)
at `32d1befec34334531940f2c8f7991d72da5ff450`; [release closeout](https://github.com/Chain-Frost/pmp-toolkit/issues/1#issuecomment-7439842748) confirms the exact released wheel with all
seven public.3 profiles/20 resources. The separately reviewed two-profile
public.4 GSAM supplement also passed [exact installed acceptance](https://github.com/Chain-Frost/pmp-toolkit/issues/1#issuecomment-7439719962) (ten resources, 590 mm
preliminary 24 h control, missing-evidence refusal exit 2). The supplement
was published and later retired. For archived copies,
see [installation](DATAPACK.md#gsam-supplement) and the [verified publication receipt](https://github.com/Chain-Frost/pmp-toolkit/pull/82#issuecomment-7443640260). No PyPI release.

## Historical baseline and integration evidence

The [bounded scientific
acceptance](https://github.com/Chain-Frost/pmp-toolkit/issues/20#issuecomment-7277935764) and [published software preview](https://github.com/Chain-Frost/pmp-toolkit/releases/tag/v0.1.0.dev1)
use Toolkit `18148f454a55a5aa3db7353ac431597480efe0e3`.
The [public Datapack release](https://github.com/Chain-Frost/pmp-datapack/releases/tag/v0.1.0-public.3) at
`ef694013d6a346d6a424ed25d23b796a9a6060d6` contains all 20 accepted resources
across seven profiles plus a separate QGIS companion. The [distribution
receipt](https://github.com/Chain-Frost/pmp-datapack/issues/11#issuecomment-7296341904) records identical sealed payloads and offline
installation/rule loading on Windows Python 3.11.16 and 3.14.6. #3, #20,
#24, #25, #28 and Datapack #11 are closed. These are immutable prereleases;
these previews were never published to PyPI.

The [PMP2 bounded integration receipt](https://github.com/Chain-Frost/pmp-toolkit/issues/1#issuecomment-7379215100)
pins the [published dev2 GSDM/GTSMR preview](https://github.com/Chain-Frost/pmp-toolkit/releases/tag/v0.1.0.dev2) at
`35d67062505a41cfa4f380337b2399f9ab689dce`.
The [PMP3 GSAM integration receipt](https://github.com/Chain-Frost/pmp-toolkit/issues/1#issuecomment-7387629064)
pins Toolkit `0c388460ecba593a82e8d4e572b4062c52e27bbd`
([CI](https://github.com/Chain-Frost/pmp-toolkit/actions/runs/47160968681), 494 tests)
and Datapack `6cfd9b77afa994aaf8951bb5d8732b84b89b579a`
([CI](https://github.com/Chain-Frost/pmp-datapack/actions/runs/47160909923),
244 pytest and three GIS tests). Both merged trees match the reviewed candidates;
the GSAM main wheel and sdist match the previously accepted GSAM distribution
bytes. The historical GSAM dev2-labelled wheel is not the published bounded
dev2 wheel. The distinct published dev3 wheel is identified above.
The [public.4 GSAM supplement](DATAPACK.md#gsam-supplement) passed
[independent package review](https://github.com/Chain-Frost/pmp-datapack/pull/16#pullrequestreview-6203205140) and its
admission record is integrated in Datapack. Exact dev3 pairing and separate
public distribution subsequently passed.
[WA transition #76](https://github.com/Chain-Frost/pmp-toolkit/pull/76#pullrequestreview-6203481851) was independently accepted
and integrated at `3c21dd69bbfad1f1cd1b94f49947a631d912a6d7` (524 tests at the reviewed head). Python 3.11–3.14 remains
supported subject to dependency compatibility; routine CI is Windows 3.11.
See [release preparation](RELEASE.md).

## Retained one-off validation evidence

The following branches have unique validation workflows and successful runs.
Keep their refs reachable; do not merge temporary workflow files into main.
A commit URL or retained workflow run alone is not a replacement for a durable
Git ref or an independently held reproducible evidence bundle. If archiving
these branches later, retain equivalent refs, exact workflow source, run
receipts and required artifacts before deleting any branch. Private inputs and
results remain in authorised local custody, not public Git or CI.

| Branch | Exact validation commit | Successful run |
|---|---|---|
| `validation/wp11-gis-wheel` | [1d581403869177b7d7edf53c2a0be7cf2964d500](https://github.com/Chain-Frost/pmp-toolkit/commit/1d581403869177b7d7edf53c2a0be7cf2964d500) | [46243507644](https://github.com/Chain-Frost/pmp-toolkit/actions/runs/46243507644), [46243117170](https://github.com/Chain-Frost/pmp-toolkit/actions/runs/46243117170) |
| `validation/wp12-gis-wheel` | [8c2ad54ba4a98118b814b7217fcaae0b3a438c27](https://github.com/Chain-Frost/pmp-toolkit/commit/8c2ad54ba4a98118b814b7217fcaae0b3a438c27) | [46239613207](https://github.com/Chain-Frost/pmp-toolkit/actions/runs/46239613207) |
| `validation/wp13-arr-source` | [6332cbdc20d96acd63c6218f4c09007d53920d77](https://github.com/Chain-Frost/pmp-toolkit/commit/6332cbdc20d96acd63c6218f4c09007d53920d77) | [46246319642](https://github.com/Chain-Frost/pmp-toolkit/actions/runs/46246319642) |
| `validation/wp13-installed-wheel` | [b00aa00d67adc4ac007032f0315c5a8f4e322251](https://github.com/Chain-Frost/pmp-toolkit/commit/b00aa00d67adc4ac007032f0315c5a8f4e322251) | [46244074611](https://github.com/Chain-Frost/pmp-toolkit/actions/runs/46244074611) |

The WP13 ARR run's original PDF and regenerated payload hashes are recorded in
[#20](https://github.com/Chain-Frost/pmp-toolkit/issues/20#issuecomment-7253659348).
The WP11/WP12 and WP13 owner-local replays remain linked from #13, #14 and #15.
