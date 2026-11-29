# Current capability status — pre-alpha

This is an implementation and evidence index, not a second acceptance register.
The baseline is Toolkit `7949789dce3504ba9a29f38ab75e7dc34919bb21`
([successful main CI](https://github.com/Chain-Frost/pmp-toolkit/actions/runs/46260184264))
and Datapack `11eff8525f2a8155e0a1ddb9735c280598dd0d1e`
([successful main CI](https://github.com/Chain-Frost/pmp-datapack/actions/runs/46259568996)).
Consult [#1](https://github.com/Chain-Frost/pmp-toolkit/issues/1) for the latest
integration checkpoint and [#20](https://github.com/Chain-Frost/pmp-toolkit/issues/20)
for scientific disposition. No public data release or PyPI publication is authorized.

| Capability | Integrated software / resource evidence | Remaining gate |
|---|---|---|
| Contracts, GIS, offline registry | v1 typed requests/results, polygon and screening routes, pinned profiles, native grid reads; #4/#5/#6 closed | Engineering inputs GDA94/GDA2020; WGS84 interchange; no legacy datum support or invented coverage |
| GSDM depth | Manual factors and native EPW/104.5; DDA and candidate rounding; #8 closed | Missing rough endpoints, Sorell 45 min and original terrain/elevation evidence retained in #20 |
| GTSMR depth and envelope | Annual/inland/SW WA winter table routes, reviewed working log-area policy, constrained candidates; #10/#11 closed. [A/B installed diagnostic](https://github.com/Chain-Frost/pmp-toolkit/issues/11#issuecomment-7254543806) | 15/17 long rounded results match; A 72 h/B winter 36 h discrepancies, precision, eligibility and final adoption. 12 h omit or referenced manual input |
| Temporal | Explicit pattern and gross interval series with mass closure; #12 closed. [Private temporal compatibility](https://github.com/Chain-Frost/pmp-toolkit/issues/12#issuecomment-7243569670) | Pattern normalization, 12 h eligibility and combined-profile scientific acceptance |
| GTSMR spatial | Native TAF, raw/normalized depth and volume receipts, explicit scenario scaling; #14 closed | Historic datum/native boundary convention; normalized TAF design pathway per HRS8 Eq (11), raw imbalance diagnostic only; parent-target consumer closure and adoption ([#20 disposition](https://github.com/Chain-Frost/pmp-toolkit/issues/20#issuecomment-7257816469)) |
| GSDM spatial | Datapack v2 ellipse parameters accepted by owner; Toolkit #44 not integrated at baseline | Shared geographic partition finding, integration and site-specific placement. No runtime fitted/trace curves required |
| Seasonal / climate | Explicit seasonal candidates, ARR scenarios and historical-case replay; #15 closed. [Owner-local receipt](https://github.com/Chain-Frost/pmp-toolkit/issues/15#issuecomment-7254152252) | 2.5 h interpolation development-only; preserve seasonal limits, source terms and single application; no automatically adopted climate curve |
| Applicability and workflow | Explicit candidate/JSONL/envelope/storm/scenario CLI and Python qualified-rule adapter | Authoritative zone/coverage mapping and rule loader #7/#25; no automatic national applicability |
| Model exports | Neutral gross rainfall receipts, native-format STM and TUFLOW rainfall CSV via optional PyRORB >=26.11.29.2 | Model/order/geometry responsibility stays with caller; #18 final GSDM consumer; no loss, ARF, runoff or PMF claim |
| Reports | #45 development branch, not integrated at baseline | Editable A4 DOCX, 25 mm horizontal margins, named styles/distinct captions, typed plot data, GIS exports and visual/template acceptance; no HTML/PDF/LibreOffice dependency |
| Data preparation | Four lossless native Float64 grids, GDA94 assignment only; #27 closed. [Grid receipt](https://github.com/Chain-Frost/pmp-toolkit/issues/27#issuecomment-7242999826) | #24/#28 final compatible profiles and distribution; #3 original notices, original-source links and transformation disclosures |
| GSAM and automatic terrain | Deferred; #19 and #9/#33 retain evidence | Separately qualified extension; not an initial release gate |

Keep the immutable private profiles and exact receipts; do not repeat extraction or
rewrite historical versions. A successful calculation or pack integrity check
is not source qualification or engineering adoption. See [CLI examples](CLI.md),
[model export examples](MODEL_EXPORTS.md), [data contracts](DATAPACK.md) and
[verification](VERIFICATION.md).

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
