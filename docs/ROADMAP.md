# Initial programme and release gates

See [#1](https://github.com/Chain-Frost/pmp-toolkit/issues/1). This table records work-package responsibilities and dependencies. The [current status matrix](STATUS.md) distinguishes implemented software, diagnostic data and scientific acceptance; closure of a bounded implementation is not an engineering or release decision.

| WP | Issue | Scope | Dependencies | Current scope |
|---|---|---|---|---|
| 00 | #2 | Packaging, CI and governance | — | Complete |
| 01 | #3 | Scientific and rights admission | — | Complete — public.3 admission |
| 02 | #4 | Common typed contracts | 00 | Complete |
| 03 | #5 | GIS and input adapters | 02 | Complete |
| 04 | #6 | Resource registry, external geospatial data and raster extraction | 01, 02 | Complete |
| 04a | #24 | One-time chart digitisation, table transcription and packaged JSON | 01, 02, 04 (schema/provider contract) | Complete — prepared profiles |
| 04b | #25 | One-time PDF map and vector conversion to qualified GIS resources | 01–04 (schema/provider contract) | Complete — bounded rule mapping |
| 04c | #27 | National grid conversion and complete prepared runtime data pack | 01, 02, 04 (schema/provider contract) | Complete — raster preparation |
| 04d | #28 | Separate canonical datapack repository, versioned release distribution | 00/01/02 coordination; 04 schema/provider contract before integration | Complete — public.3 distribution |
| 05 | #7 | Applicability and zones | 01–04, 04b; 04c for grid-backed workflow | Complete — bounded rule loader; #54 extension |
| 06 | #8 | GSDM depth engine | 01, 02, 04a | Complete |
| 07 | #9 | DEM terrain and elevation | 03, 04 | Long-term deferred — manual inputs |
| 08 | #10 | GTSMR depth engine | 01, 02, 04, 04a; 04c for GIS factors | Complete |
| 09 | #11 | Candidate envelope and 12-hour estimates | 06, 08 | Complete — provisional envelope |
| 10 | #12 | Temporal patterns | 01, 02, 04a, 06, 08, 09 | Complete |
| 11 | #13 | GSDM spatial distribution | 01, 03, 04a, 04b, 06 | Complete — spatial integration |
| 12 | #14 | GTSMR spatial distribution | 03, 04, 04c, 08 | Complete |
| 13 | #15 | Seasonal estimates and climate interface | 01, 04a, 06, 08, 09 | Complete — diagnostic scenarios |
| 14 | #16 | API, CLI and batch | 02–12 as relevant | Complete — bounded workflow; practical extension |
| 15 | #17 | Audit reports and GIS outputs | 12, 14 and relevant methods | Complete — reporting |
| 16 | #18 | Rainfall model exports | 10–12, 14 | Complete — consumer integration |
| 17 | #19 | GSAM qualification (extended coverage) | 01–05 | Ordinary preliminary GSAM complete; public.4 published and dev3 pairing accepted; conditional scientific extensions remain |
| 18 | #20 | Independent verification and release | Relevant admitted WPs | Complete — bounded acceptance and prereleases |
| Future | #21 | Deferred backlog | Explicit promotion | Deferred |
| Local | #22 | Settings and private source custody | Owner/local access | Complete — custody/admin |

## Current work and release boundaries

Use [current releases](RELEASE.md#current-standard-release) and the [workflow matrix](WORKFLOW_REGRESSION.md).
The initial programme table records the original work packages. The entries below distinguish
supported work in this checkout from extensions that require additional evidence.

| Work | Disposition |
|---|---|
| #97 and #98 | [Named-site screening](APPLICABILITY.md) and [historical transcription comparison](HISTORICAL.md) implemented. Nationwide tiling and automatic document extraction are outside this delivery. |
| #71 | [Complete storms](MODEL_EXPORTS.md#automatic-gsam-pre-burst) supported for the published [v1.3.1 supplement](DATAPACK.md#install-the-gsam-pre-burst-supplement) and baseline. Preserve case eligibility and independent longer-duration comparisons. |
| #62 | [Equation checks pass](validation/numerical-dispositions.md). The inconsistent published example keeps the annual API experimental. |
| #19, #54 | Retain ordinary preliminary GSAM and the three-hour GSDM automatic limit. New geographic domains require independent evidence. |
| #9 and draft #33, #70, #99–103 | Deferred under [future work](FUTURE.md). Retain manual terrain inputs and the registered validation branches in [status](STATUS.md). |

The next consolidated Datapack release is planned to include pre-burst in one
complete download. Until publication, use the [two published profiles](DATAPACK.md#current-profiles).

### Historical development releases

The [dev4 workflow](https://github.com/Chain-Frost/pmp-toolkit/actions/runs/50571577484)
pairs the v2 installer with [Datapack v1.2](DATAPACK.md#install-datapack-v12).
One complete profile replaces the historical public.3 and public.4 selections.
The [dev3 closeout](https://github.com/Chain-Frost/pmp-toolkit/issues/1#issuecomment-7439842748)
records the earlier scientific and installation scope.

## Proposed first standard release (0.1.1)

The [first standard release](RELEASE.md#toolkit-011) passed. These were its [acceptance criteria](RELEASE_READINESS.md).

- Record the exact candidate, wheel, source distribution, dependency versions
  and data pins. Check supported imports, API and CLI on Python 3.11–3.14.
  Run isolated installed-wheel acceptance on Windows 3.11 and 3.14.
- Replay the [worked examples](PRACTICAL_WORKFLOW.md) offline. Compare GSDM,
  GTSMR and ordinary GSAM against their accepted controls and retain refusals
  for missing evidence and unsupported domains, including WA Inland GSAM.
- Check an authorised polygon workflow with manual terrain evidence. Reopen
  editable DOCX and GIS outputs. Verify rainfall mass, clocks and identifiers
  in gross PyRORB/RORB and TUFLOW exports against the accepted inputs.
- Reuse unchanged scientific evidence. Record discrepancies, obtain independent
  review and confirm the owner decision on the supported scope before tagging.
  Keep automatic terrain classification, unqualified extensions and site
  adoption outside this milestone.

Future software candidates must preserve the accepted limits and identify
exact source, distribution and compatible profiles. Do not hold them for
separately qualified extensions or site-specific adoption. Follow the
owner-approved protected-main publication process in [RELEASE.md](RELEASE.md);
PyPI and Datapack publication require separate owner approval.

## Earlier development work — PMP2

| Assignment | Scope | Dependency / disposition |
|---|---|---|
| A | Current documentation, release readiness, independent review and integration | Programme #1; accepted bounded baseline |
| B | Practical assessment workflow and engineering examples | Coordinate CLI/workflow with C; provide G with practical inputs and receipts |
| C | Code simplification | Preserve existing scientific results and public interfaces; coordinate shared files with B/E/F |
| E | GSDM geographic duration applicability | #54; existing three-hour automatic floor retained until independently qualified |
| F | GSAM scientific qualification | #19; continued as PMP3-B/C/D; ordinary preliminary scope integrated and accepted |
| G | Real-project engineering acceptance | Pinned wheel/public.3 and manual terrain/elevation inputs; site-specific findings, no private inputs in public Git/CI |

#9 and draft #33 are long-term deferred in full. #21 remains the future
backlog. [#62 annual interpolation](RARE_RAINFALL.md) is experimental pending scientific acceptance.
Alternative probabilistic PMP-depth estimation is excluded. No standalone GUI.
See [#1](https://github.com/Chain-Frost/pmp-toolkit/issues/1) for live ownership,
branches, PRs and dependencies rather than a second acceptance register.

## PMP3 GSAM integration

The [bounded integration and acceptance receipt](https://github.com/Chain-Frost/pmp-toolkit/issues/1#issuecomment-7387629064)
records merged Toolkit #68 and Datapack #15, final CI and distribution identity.
PMP3-B/C/D are complete for ordinary evidence-bound preliminary GSAM.
Retain #19 for unresolved WA Inland GSAM numerical eligibility and other
dual-method applications, final-envelope/anchor/12-hour routes and any
new source-specific admission. The owner-cancelled minor precision
investigations are not deferred work. The WA transition implementation
(#76) preserves supported Coastal GTSMR and withholds Inland GSAM; no
automatic national GSAM or unsupported final adoption.

## PMP4/PMP5 delivery

The [owner-confirmed resource-specific broader-use disposition](https://github.com/Chain-Frost/pmp-toolkit/issues/3#issuecomment-7397083620)
supersedes the prior authorised-local-only GSAM resource hold. Datapack #16
integrated the independently reviewed public.4 GSAM/vectors package record.
The published dev3 wheel and exact public.4 pairing passed acceptance
(see [exact installed acceptance](https://github.com/Chain-Frost/pmp-toolkit/issues/1#issuecomment-7439719962)). PMP5-A completed the separate public data publication. PMP5-B documents the
verified public.3 and separate public.4 installation and practical examples.
No further scientific qualification is implied by this delivery.

## PMP6 transport cutover

Hydrology Datapack is the renamed canonical repository. Toolkit #80 and
Datapack #18/#19 are merged; the [cutover verification](https://github.com/Chain-Frost/hydrology-datapack/issues/20#issuecomment-7452623350)
records the v2-only transport and exact installed checks. The published complete
profile supersedes the planned split baseline and GSAM distribution.
ARR admission and production consumer acceptance are separate
under [Datapack #20](https://github.com/Chain-Frost/hydrology-datapack/issues/20). No v1 compatibility shim or new method.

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
