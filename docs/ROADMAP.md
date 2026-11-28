# Initial programme and release gates

See [#1](https://github.com/Chain-Frost/pmp-toolkit/issues/1). All issues are planned scope, not claims of implemented or verified capability.

| WP | Issue | Scope | Dependencies |
|---|---|---|---|
| 00 | #2 | Packaging, CI and governance | — |
| 01 | #3 | Scientific and rights admission | — |
| 02 | #4 | Common typed contracts | 00 |
| 03 | #5 | GIS and input adapters | 02 |
| 04 | #6 | Resource registry, external geospatial data and raster extraction | 01, 02 |
| 04a | #24 | One-time chart digitisation, table transcription and packaged JSON | 01, 02, 04 (schema/provider contract) |
| 04b | #25 | One-time PDF map and vector conversion to qualified GIS resources | 01–04 (schema/provider contract) |
| 04c | #27 | National grid conversion and complete prepared runtime data pack | 01, 02, 04 (schema/provider contract) |
| 04d | #28 | Separate canonical datapack repository, versioned release distribution | 00/01/02 coordination; 04 schema/provider contract before integration |
| 05 | #7 | Applicability and zones | 01–04, 04b; 04c for grid-backed workflow |
| 06 | #8 | GSDM depth engine | 01, 02, 04a |
| 07 | #9 | DEM terrain and elevation | 03, 04 |
| 08 | #10 | GTSMR depth engine | 01, 02, 04, 04a; 04c for GIS factors |
| 09 | #11 | Candidate envelope and 12-hour estimates | 06, 08 |
| 10 | #12 | Temporal patterns | 01, 02, 04a, 06, 08, 09 |
| 11 | #13 | GSDM spatial distribution | 01, 03, 04a, 04b, 06 |
| 12 | #14 | GTSMR spatial distribution | 03, 04, 04c, 08 |
| 13 | #15 | Seasonal estimates and climate interface | 01, 04a, 06, 08, 09 |
| 14 | #16 | API, CLI and batch | 02–12 as relevant |
| 15 | #17 | Audit reports and GIS outputs | 12, 14 and relevant methods |
| 16 | #18 | Rainfall model exports | 10–12, 14 |
| 17 | #19 | GSAM qualification (extended coverage) | 01–05 |
| 18 | #20 | Independent verification and release | Relevant admitted WPs |
| Future | #21 | Deferred backlog | Explicit promotion |
| Local | #22 | Settings and private source custody | Owner/local access |

## Release boundaries
- v0.1: manual factors and separately admitted GSDM/GTSMR depth engines; versioned prepared numerical resources, with public packaging subject to rights, basic CLI and reference checks.
- v0.2: polygon and screening inputs, GIS factor extraction from prepared numerical/spatial resources and versioned data pack if needed, method routing, reviewed duration envelopes and batch.
- v0.3: admitted spatial and temporal patterns, seasonal cases, reports and gross rainfall export; climate scenario interface only until independently qualified.
- v0.4: GSAM and transition-zone extension after source admission.
- v1.0: independently qualified supported-calculation matrix, installation and model interoperability checks, owner release approval. Every advertised capability must pass a clean installed test with prepared resources only, no original BoM files, source conversion or network. Missing required data or methods must be visible, including transition-zone coverage gaps.

## Cross-repository ownership

The proposed `Chain-Frost/pmp-datapack` is the canonical data project (#28), independently versioned from Toolkit. Data conversion/qualification work packages #24/#25/#27 remain distinct; #6/#16 own runtime registry/installer and CLI. Small admitted assets in ordinary Git, large prepared assets and bundles in versioned Releases; no Git LFS initially. Agree schemas with #4/#6 before integration. Synthetic infrastructure may proceed while rights remain unresolved; release requires #3 and independent scientific qualification. No real data publication or PyPI publishing by default.

## Execution
Start WP00 and WP01 concurrently. Freeze common typed interfaces before parallel GIS and independent GSDM/GTSMR engines. Use separate branches, small PRs, one coordinator, independent reviewers and explicit dependency checks. Work on synthetic fixtures while real source rights are unresolved. Prefer hosted Python 3.11 PR checks, full 3.11/3.14 local and integration/release checks; expand matrix when dependency evidence requires. No release publication until approved. Each issue needs exact commit, tests, supported domain and outstanding limitations before closure.

