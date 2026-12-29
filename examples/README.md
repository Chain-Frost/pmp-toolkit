# Toolkit examples

Run these commands from the root of the Toolkit checkout with its verified
software installed. Replace `project.json` with the extracted config for
the selected Datapack. Use fresh filenames for outputs. Follow the
[installation guide](../docs/INSTALL.md) and
[practical workflow](../docs/PRACTICAL_WORKFLOW.md) for configuration,
CLI equivalents, expected results and evidence requirements.

| Task | Command | Requirements |
| --- | --- | --- |
| Generate the historical GSDM control geometry | `python examples/make_gsdm_control.py control.geojson` | Python standard library. The assessment commands in the workflow also use the complete profile and `gis,reports`. |
| Assess two independent catchments in CSV order | `python examples/assess_batch.py --config project.json --summary summary.csv` | Complete profile, `gis`, and the supplied GeoJSON and CSV beside the script. Exit 8 retains incomplete rows alongside successful rows. |
| Generate an ordinary GSAM arithmetic request | `python examples/gsam_arithmetic.py gsam-control.json` | Toolkit. Add `--config project.json` to also evaluate the typed candidate with the installed complete profile. |
| Exercise model export of a synthetic complete storm | `python examples/complete_storm.py` | `models`. Prints the burst offset, depth, volume, STM and TUFLOW CSV. |
| Exercise ordinary GSAM pre-burst selection and longer-duration checks | `python examples/gsam_complete_storm.py --burst ROOT INDEX SHA256 --preburst PRE_ROOT PRE_INDEX PRE_SHA256` | `models`, separately pinned burst and pre-burst profiles. See [the profile and clock requirements](../docs/MODEL_EXPORTS.md#automatic-gsam-pre-burst). |

The polygons, adjustment factors and storm inputs are software controls.
For a real project, use independently reviewed evidence for applicability,
terrain, depth selection, pattern choice and model mapping. The checked-in
`*-project.json` files pin historical Datapack examples. Use the verified
current configuration from the installation guide for the workflows above.
