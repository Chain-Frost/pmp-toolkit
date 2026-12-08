# Western Australian GSAM–GTSMR transition

Scope: #19 / PMP4-C. This route retains independently calculated preliminary rainfall alternatives. It does not select a governing flood or adopt a PMP.

## Source disposition

The WA transition polygon in the admitted native method-zone resource is the relevant geographic feature. HRS8 (August 2003), §5.3 and Figure 27, contains earlier inland-GTSMR wording. The corrected September 2005 GTSMR guidebook, §2.1.2 and Worksheet 1, and the October 2006 GSAM guide qualification record establish the later Coastal GTSMR / Inland GSAM pairing. See [GSAM qualification](GSAM_QUALIFICATION.md) and [applicability](APPLICABILITY.md). The ordinary GSAM area/duration limits are not independent evidence of a WA-specific domain. No WA GSAM domain is supplied by this implementation. The owner-local readback of the original October 2006 GSAM guide (§2.1.2, Table 1.1, §6 and Worksheet 1) and corrected September 2005 GTSMR guide (§2.1.2, Table 1.1 and Worksheet 1) is complete; see the [source and installed-wheel receipt](https://github.com/Chain-Frost/pmp-toolkit/issues/19#issuecomment-7434319812). The retained sources establish no WA-specific Inland GSAM area, duration and season limits for the mapped transition or any smaller subregion or site. Reconsideration requires a publisher provision establishing both numerical limits and their geographic scope.

* Coastal GTSMR: existing source-standard coastal annual/summer depth calculation, within its existing area and duration limits (1–150,000 km²; 24, 36, 48, 72, 96 and 120 hours). Existing EPW, DAF and TAF and rounding behaviour are unchanged.
* Inland GSAM: annual assessment of the existing summer and autumn alternatives, using separate seasonal EPW factors and modified TAF, the seasonal maximum and preliminary rounding. Only separately qualified WA area/duration domains may activate this method. Engine bounds (1–40,000 km², source worksheet durations) are computational limits, not WA eligibility evidence. No extrapolation, 12-hour interpolation, short-anchor or envelope development.
* Winter and other methods are not part of this paired route. Use the ordinary national assessment for southwest WA winter GTSMR and other established domains. Ordinary GSAM rules exclude the WA transition from both qualified regions and decision coverage, including overlapping native features: an interior or partly overlapping WA catchment therefore remains uncertain rather than eligible or scientifically excluded.

The WA transition must be assessed using the exact admitted vector feature, including boundary uncertainty and complete catchment coverage. Partial overlaps and screening geometry do not establish eligibility.

## Separate data selections

Keep the GTSMR/vector baseline and separately verified GSAM/vector selection in distinct project configurations. With v2 use the [v2 baseline and GSAM selections](DATAPACK.md#install-the-hydrology-datapack-v2-profiles) after verifying the releases. The accepted WA control used the authorised-local `0.1.0-local.gsam.1` selection. The separate public.4 supplement has passed [exact dev3 compatibility](https://github.com/Chain-Frost/pmp-toolkit/issues/1#issuecomment-7439719962) for ordinary GSAM; use its [separate published data selection](DATAPACK.md#gsam-supplement). This pairing does not establish a WA Inland GSAM numerical domain. Do not combine them in one RegistrySet. Each alternative runs with its own immutable manifest pins, and the composed result retains both sets of pins, case-specific resources, decisions and calculation traces. The WA vector payload and feature must agree across the two contexts. The GSAM boundary uncertainty must not be smaller than the independently reviewed tropical uncertainty. See the [Datapack preparation ledger](https://github.com/Chain-Frost/pmp-datapack/blob/6cfd9b77afa994aaf8951bb5d8732b84b89b579a/docs/GSAM_PREPARATION.md).

For GSAM supply a separately independently reviewed qualification sidecar using the existing qualification document structure, bound to the exact selected vectors manifest and payload digest. Its external_domains must contain a specifically reviewed record with role `wa-transition`, season `annual`, explicit durations_s, min_area_km2, max_area_km2 and evidence. The reviewed domain must apply to the WA transition feature; ordinary GSAM role-wide domains, workbook coverage, or an evidence string alone are insufficient. Do not use this full-feature record for evidence covering only a smaller subregion or a single site. Use separately qualified spatial rules for such cases. The sidecar's independently supplied SHA-256 must match the bytes. A digest proves identity, not scientific qualification. No real WA GSAM qualification sidecar is shipped.

## Practical use

Eligibility and preliminary assessment can use the existing commands with the explicit WA flag:

```sh
pmp-toolkit assess-polygon catchment.gpkg --wa-transition --config project.json --area-evidence "Surveyed catchment area" --duration-s 86400 --result-json wa.json --report-docx wa.docx
```

Without a separately qualified GSAM context, GSAM remains blocked; the eligible GTSMR alternative is retained. The duration in this example is a requested assessment duration, not an assertion of WA GSAM eligibility. No WA qualification is supplied. If a relevant WA domain is independently established in future, additionally supply the verified GSAM configuration and qualification (the following illustrates syntax, not currently qualified use):

```text
--gsam-config gsam-project.json
--gsam-qualification WA-reviewed.json
--gsam-qualification-sha256 REVIEWED_SHA256
--gsam-interpolation log-area
```

The interpolation policy must be appropriate for the qualified source calculation. For an existing request JSON, use `assess --wa-transition --route native --area-evidence ...` with the same data and qualification options. Explicit requested durations are required. By default the route requests both methods and annual cases. Method-specific manual inputs, if using the manual route, must be explicitly scoped to their method. Eligibility-only does not compute rainfall. A nonzero assessment status (8) may still carry useful computed alternatives; inspect the typed result, per-duration decisions and diagnostics. Unreadable optional GSAM configuration or qualification inputs are retained as a blocked GSAM case with a diagnostic; explicitly requested pack pins must still match the selected contexts exactly. Invalid required primary configuration is an input error, not a substitute selection.

Python: call `pmp_toolkit.gis.bom_rules.assess_wa_transition` with an AssessmentRequest, the two separately opened RegistrySets (the GSAM selection is optional), reviewed qualification bytes/digest for each where necessary, and existing CandidateOptions. The RuleAssessmentRun is suitable for existing canonical JSON and editable Word reporting. Downstream storm construction/export must select the relevant candidate and its matching registry explicitly. No spatial or temporal export algorithm is changed.

## Acceptance

Predeclared criteria: [issue #19 receipt](https://github.com/Chain-Frost/pmp-toolkit/issues/19#issuecomment-7397031055). Synthetic tests cover independent alternative calculation, provenance, missing/invalid qualification and duration subsets, geographic boundaries and CLI. They are software controls only. Real dual-method scientific acceptance requires an independently reviewed source-backed WA domain, exact pack readback and one independently checked interior WA control with raw depths, factors, seasonal behaviour, depth stages and resource identities. Preserve unsupported cases and discrepancies. The bounded refusal and supported GTSMR calculation passed [independent exact-head review](https://github.com/Chain-Frost/pmp-toolkit/pull/76#pullrequestreview-6203481851) and [focused offline installed acceptance](https://github.com/Chain-Frost/pmp-toolkit/issues/19#issuecomment-7439157984) on the reviewed wheel SHA-256 `ee91fa62c683cac107004ce2dd6a4488707f4ee9c6cda155efdbe8c9a8d94674` (Windows CPython 3.11.16). The 100 km² / 24 h control reproduced 1,327 mm raw, 612.7799893974006 mm adjusted, 610 mm preliminary. Both selected-but-unqualified and omitted GSAM contexts returned status 8 with no GSAM or adopted depth; national ordinary GSAM was uncertain. Required Windows Python 3.11 CI passed 524 tests. The reviewed tree was integrated at `3c21dd69bbfad1f1cd1b94f49947a631d912a6d7`. This is not real dual-method WA GSAM qualification, data publication or site adoption.
