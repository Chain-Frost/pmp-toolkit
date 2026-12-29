# Programme roadmap

## Current work and release boundaries

Use [current releases](RELEASE.md#current-standard-release) and the [workflow matrix](WORKFLOW_REGRESSION.md).
The [programme history](PROGRAMME_HISTORY.md) records the original work packages. The entries below distinguish
supported work in this checkout from extensions that require additional evidence.

| Work | Disposition |
|---|---|
| #97 and #98 | [Named-site screening](APPLICABILITY.md) and [historical transcription comparison](HISTORICAL.md) implemented. Nationwide tiling and automatic document extraction are outside this delivery. |
| #71 | [Complete storms](MODEL_EXPORTS.md#automatic-gsam-pre-burst) supported for the [pre-burst and baseline profiles](DATAPACK.md#current-profiles). Preserve case eligibility and independent longer-duration comparisons. |
| #62 | [Equation checks pass](validation/numerical-dispositions.md). The inconsistent published example keeps the annual API experimental. |
| #19, #54 | Retain ordinary preliminary GSAM and the three-hour GSDM automatic limit. New geographic domains require independent evidence. |
| #99, #100 | [Placement comparisons](PMP10.md) and [climate comparisons](CLI.md#compare-multiple-scenarios) are available for explicit inputs. No automatic optimisation or scenario adoption. |
| #102, #103 | [Tiled NetCDF and Word templates](PMP10.md) have bounded checks. Verify target model interoperability and the intended corporate template separately. |
| #9 and draft #33, #70, #101 | Deferred under [future work](FUTURE.md). Retain manual terrain inputs and the registered validation branches in [status](STATUS.md). |

The [v1.4.0 complete ZIP](DATAPACK.md#use-datapack-v140) provides both profiles
in one download with distinct configuration files and index pins.

## Cross-repository ownership

Datapack owns canonical preparation, verification and immutable versioned
distribution (#28 complete); Toolkit owns runtime installation and calculation.
#24/#25/#27, #3 and #20 are closed for the delivered bounded resources and
scientific scope. New data or scientific changes require separate scoped
admission and review; do not rebuild or republish unchanged profiles.
Small admitted assets in ordinary Git; large prepared assets in Releases,
not Git LFS. Agree shared schemas before integration.

## Execution

Use scoped PRs, independent reviewers, and explicit dependency checks.
Routine PR/main CI is one Windows Python 3.11 job in each repository.
Python 3.11–3.14 compatibility remains supported; targeted extra checks
only when materially justified. Reuse prior exact receipts for unchanged
scientific paths and qualify affected paths at the final combined candidate.
Keep #9/#33 deferred and use explicit manual elevation/terrain inputs.
No merge or publication without the applicable review, protections and owner
approval. Record exact commit, tests, supported domain and limitations.
