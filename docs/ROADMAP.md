# Initial programme and release gates

See [#1](https://github.com/Chain-Frost/pmp-toolkit/issues/1). This table records work-package responsibilities and dependencies. The [current status matrix](STATUS.md) distinguishes implemented software, diagnostic data and scientific acceptance; closure of a bounded implementation is not an engineering or release decision.

| WP | Issue | Scope | Dependencies | Current scope |
|---|---|---|---|---|
| 00 | #2 | Packaging, CI and governance | — | Complete |
| 01 | #3 | Scientific and rights admission | — | Open — rights/notices |
| 02 | #4 | Common typed contracts | 00 | Complete |
| 03 | #5 | GIS and input adapters | 02 | Complete |
| 04 | #6 | Resource registry, external geospatial data and raster extraction | 01, 02 | Complete |
| 04a | #24 | One-time chart digitisation, table transcription and packaged JSON | 01, 02, 04 (schema/provider contract) | Open — final prepared profiles |
| 04b | #25 | One-time PDF map and vector conversion to qualified GIS resources | 01–04 (schema/provider contract) | Open — source-backed rule mapping |
| 04c | #27 | National grid conversion and complete prepared runtime data pack | 01, 02, 04 (schema/provider contract) | Complete — raster preparation |
| 04d | #28 | Separate canonical datapack repository, versioned release distribution | 00/01/02 coordination; 04 schema/provider contract before integration | Open — distribution/submodule |
| 05 | #7 | Applicability and zones | 01–04, 04b; 04c for grid-backed workflow | Open — authoritative rule loader |
| 06 | #8 | GSDM depth engine | 01, 02, 04a | Complete |
| 07 | #9 | DEM terrain and elevation | 03, 04 | Deferred — manual inputs |
| 08 | #10 | GTSMR depth engine | 01, 02, 04, 04a; 04c for GIS factors | Complete |
| 09 | #11 | Candidate envelope and 12-hour estimates | 06, 08 | Complete — provisional envelope |
| 10 | #12 | Temporal patterns | 01, 02, 04a, 06, 08, 09 | Complete |
| 11 | #13 | GSDM spatial distribution | 01, 03, 04a, 04b, 06 | Open — spatial integration |
| 12 | #14 | GTSMR spatial distribution | 03, 04, 04c, 08 | Complete |
| 13 | #15 | Seasonal estimates and climate interface | 01, 04a, 06, 08, 09 | Complete — diagnostic scenarios |
| 14 | #16 | API, CLI and batch | 02–12 as relevant | Open — workflow integration |
| 15 | #17 | Audit reports and GIS outputs | 12, 14 and relevant methods | Open — reporting |
| 16 | #18 | Rainfall model exports | 10–12, 14 | Open — final consumer integration |
| 17 | #19 | GSAM qualification (extended coverage) | 01–05 | Deferred — separately qualified |
| 18 | #20 | Independent verification and release | Relevant admitted WPs | Open — acceptance/release |
| Future | #21 | Deferred backlog | Explicit promotion | Deferred |
| Local | #22 | Settings and private source custody | Owner/local access | Complete — custody/admin |

## Release boundaries (planned, not released)
- v0.1: manual factors and separately admitted GSDM/GTSMR depth engines; versioned prepared numerical resources, with public packaging subject to rights, basic CLI and reference checks.
- v0.2: polygon and screening inputs, GIS factor extraction from prepared numerical/spatial resources and versioned data pack if needed, method routing, reviewed duration envelopes and batch.
- v0.3: admitted spatial and temporal patterns, seasonal cases, reports and gross rainfall export; climate scenario interface only until independently qualified.
- v0.4: GSAM and transition-zone extension after source admission.
- v1.0: independently qualified supported-calculation matrix, installation and model interoperability checks, owner release approval. Every advertised capability must pass a clean installed test with prepared resources only, no original BoM files, source conversion or network. Missing required data or methods must be visible, including transition-zone coverage gaps.

## Cross-repository ownership

The separate `Chain-Frost/pmp-datapack` is the canonical data project (#28), independently versioned from Toolkit. #27 national raster preparation is complete. #24/#25 own remaining source-backed data/rules, #28 final prepared distribution, and #16 runtime workflow. The bounded #6 runtime registry/installer is complete; #20 owns the single scientific acceptance register. Small admitted assets in ordinary Git, large prepared assets and bundles in versioned Releases; no Git LFS initially. Agree schemas with #4/#6 before integration. Synthetic infrastructure may proceed while rights remain unresolved; release requires #3 and independent scientific qualification. No real data publication or PyPI publishing by default.

## Execution
The completed foundation, contracts, providers, depth engines and temporal/seasonal interfaces are integrated. Finish source-backed applicability (#7/#25), GSDM spatial (#13), reporting (#17), workflow/model consumption (#16/#18) and prepared distribution (#3/#24/#28). Qualify the final compatible installed candidate in #20. Keep manual terrain inputs, GSAM and future features distinct. Use scoped branches, coordinated integration, independent reviewers and explicit dependency checks. Work on synthetic fixtures while real source rights are unresolved. Prefer hosted Python 3.11 PR checks, full 3.11/3.14 local and integration/release checks; expand matrix when dependency evidence requires. No release publication until approved. Each issue needs exact commit, tests, supported domain and outstanding limitations before closure.

