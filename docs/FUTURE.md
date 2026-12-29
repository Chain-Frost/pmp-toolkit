# Future feature register

Tracked by #21. These suggestions are retained, not commitments or claims of qualified capability. The entire automated DEM/elevation/terrain scope (#9, draft #33) is long-term deferred; use explicit user-supplied values. Alternative probabilistic PMP-depth estimation is excluded by owner decision. ARR Book 8 assignment of an uncertain AEP to a conventional PMP and rare-to-extreme rainfall interpolation are under [experimental evaluation](RARE_RAINFALL.md) (#62). Promote to an issue with scientific rationale, data/rights admission, interface, verification and dependency gates before starting.

| Feature | Value | Promotion prerequisite |
|---|---|---|
| DEM + outlet delineation, flow conditioning and snapped outlets | Rapid upstream geometry | DEM/flow-path verification, edge/catchment checks |
| Geofabric and catchment ID lookup | Standard national boundaries | Versioned permitted data and provenance |
| WCTas | Specialist national coverage | Primary source and storm transposition qualification |
| GSAM full extension | Southeastern and transition coverage | Dedicated #19, sources and independent benchmarks |
| ARR Book 8 scientific acceptance and optional sensitivity analysis (#62) | Estimates at rare AEPs (e.g. 1e-5/1e-6) within the qualified anchor domain | ARR v4.2 Book 8 §3.4.2 and §3.5.2, compatible areal anchors and independent worked example; no extrapolation beyond PMP endpoint or stochastic PMP-depth engine |
| Automatic report extraction beyond [manual comparison](HISTORICAL.md) | Reproduce historical assessments | Authorised records, precision and independent parsing |
| National tiles beyond [named sites](APPLICABILITY.md) | Regional comparison | Admitted datasets and approximation safeguards |
| Optimisation beyond [explicit placements](PMP10.md) | Flood sensitivity to rainfall placement | Qualified GSDM baseline and explicit downstream evaluation |
| Advanced temporal ensembles/joint probability | Sensitivity and PMPDF research | Scientific eligibility, no implicit AEP neutrality |
| Ensembles beyond [specified climate comparisons](CLI.md#compare-multiple-scenarios) | Scenario assessment | Current ARR and source-specific baseline admission; #15 |
| Model qualification beyond [experimental tiled export](PMP10.md) | Large model domains | Interoperability and conservation |
| Interactive QGIS processing plugin | GIS workflow usability | Stable API and file schemas |
| MCP integration | Programmatic assistant workflows | Stable validated API, local-data and permission controls |
| Catchment comparison dashboards | Multi-site/nested catchment QA | Admitted batch/reporting interface |
| Optional automated data retrieval | Repeatable setup | Provider terms, stable endpoints, checksum and licence confirmation |
| Study reproducibility bundles | Transferable engineering review | Rights-safe manifests and redaction |

Nested catchments, batch sites, manual overrides, reporting, basic storm generation and gross rainfall model adapters remain in initial scope. Advanced variants are deferred; do not omit the foundational capabilities.

