"""Exercise a polygon assessment through installed synthetic profiles."""

# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false, reportUnknownVariableType=false
# pyright: reportUnknownArgumentType=false
import csv
import json
from dataclasses import replace
from pathlib import Path
from zipfile import ZipFile, is_zipfile

import numpy as np
import pytest
import shapely
from pyogrio.raw import write
from shapely.geometry import Polygon, box

from pmp_toolkit.cli import main
from pmp_toolkit.core.codec import result_from_json
from pmp_toolkit.core.models import (
    Applicability,
    AssessmentRequest,
    CalculationStatus,
    Method,
    SeasonKind,
    VectorCatchment,
)
from pmp_toolkit.data.config import read_project_config
from pmp_toolkit.data.registry import RegistrySet
from pmp_toolkit.gis.applicability import ZoneRule
from pmp_toolkit.gis.bom_rules import (
    ANNUAL,
    RULE_ID,
    ZONE_ID,
    assess_australian,
)
from pmp_toolkit.methods.gtsmr import (
    ANNUAL_EPW_ID,
)
from pmp_toolkit.rainfall.assessment import assessed_storm_request
from pmp_toolkit.rainfall.climate import (
    DepthStage,
    Evidence,
    Period,
    RateChoice,
    Warming,
    calculate_assessment_scenario,
)
from pmp_toolkit.rainfall.design import generate_design_storm
from pmp_toolkit.rainfall.gtsmr_spatial import SelectedGrossDepth, distribute_from_registry
from pmp_toolkit.rainfall.model_exports import (
    ParentGrossTarget,
    design_storm_from_spatial_depths,
    render_rorb_stm,
    render_tuflow_csv,
)
from pmp_toolkit.rainfall.scenario_data import RATE_ID, load_rates
from pmp_toolkit.rainfall.spatial import SubareaGrossDepth
from pmp_toolkit.reporting import write_assessment
from pmp_toolkit.spatial_reporting import write_gtsmr_geopackage
from pmp_toolkit.workflow import (
    CandidateOptions,
    DepthKind,
    FactorRoute,
    RuleAssessmentRun,
    StormRequest,
    assess_polygon,
    assess_with_rules,
    generate_storm,
    polygon_overrides,
)
from scripts.synthetic_pack import stage_temporal
from tests.bom_fixtures import VERSION, install_profile, native_project

Site = tuple[Path, RegistrySet, Polygon, Path, Path]


@pytest.fixture(scope="module")
def site(tmp_path_factory: pytest.TempPathFactory) -> Site:
    tmp_path = tmp_path_factory.mktemp("polygon-input")
    config, _ = native_project(tmp_path)
    project = read_project_config(config)
    assert project.root is not None
    staged = tmp_path / "temporal" / "staged"
    staged.parent.mkdir()
    stage_temporal(staged, VERSION)
    _, index = install_profile(staged, project.root)
    settings = json.loads(config.read_bytes())
    settings["indices"].append({"path": str(index.path.relative_to(tmp_path)), "sha256": index.sha256})
    config.write_text(json.dumps(settings), encoding="utf-8")
    registries = read_project_config(config).open_registries(allow_synthetic=True)
    # Node the parent on the common source boundary before projection.
    parent = Polygon(
        [
            (140.50, -30.98),
            (140.52, -30.98),
            (140.52, -30.991),
            (140.52, -31),
            (140.50, -31),
            (140.50, -30.991),
        ]
    )
    gpkg = tmp_path / "site.gpkg"
    shp = tmp_path / "site.shp"
    for path, driver in ((gpkg, "GPKG"), (shp, "ESRI Shapefile")):
        write(
            path,
            shapely.to_wkb((parent,)),
            [np.array(["site"], dtype=object)],
            ["site_id"],
            driver=driver,
            geometry_type="Polygon",
            crs="EPSG:4283",
        )
    return config, registries, parent, gpkg, shp


def test_polygon_formats_and_eligibility(site: Site) -> None:
    _, registries, _, gpkg, shp = site
    # Independent calls reuse one verified project selection; neither adopts a depth.
    for path in (gpkg, shp):
        run = assess_polygon(
            path,
            registries,
            methods=(Method.GSDM,),
            seasons=(ANNUAL,),
            durations_s=(3600, 7200),
            mean_elevation_m=1200,
            smooth_fraction=0.6,
            rough_fraction=0.4,
            area_evidence="invented polygon",
            input_evidence="invented factors",
        )
        (case,) = run.result.cases
        assert case.calculation is CalculationStatus.COMPUTED
        assert len(case.depths) == 2
        assert all(depth.adopted_mm is None for depth in case.depths)
        ((_, candidate),) = run.candidates
        assert all(depth.raw_maf == depth.raw_eaf == 1 for depth in candidate.gsdm)
        assert {resource.resource_id for resource in case.resources} >= {RULE_ID, ANNUAL_EPW_ID}
        assert run == assess_australian(
            run.result.request,
            registries,
            default_options=CandidateOptions(FactorRoute.NATIVE, "invented polygon"),
        )

    eligibility = assess_polygon(gpkg, registries, methods=(Method.GSDM,), seasons=(ANNUAL,), durations_s=(7200,))
    assert eligibility.result.cases[0].applicability is Applicability.APPLICABLE
    assert not eligibility.result.cases[0].depths
    assert not eligibility.candidates

    blocked = assess_polygon(
        gpkg,
        registries,
        methods=(Method.GSDM,),
        seasons=(ANNUAL,),
        durations_s=(7200,),
        eaf=1,
        area_evidence="invented polygon",
        input_evidence="invented factors",
    )
    assert blocked.result.cases[0].calculation is CalculationStatus.BLOCKED
    assert not blocked.result.cases[0].depths
    assert any("Terrain fractions required" in d.message for d in blocked.result.cases[0].diagnostics)
    with pytest.raises(ValueError, match="Explicit evidence"):
        assess_polygon(gpkg, registries, area_evidence="invented polygon", eaf=1)


def test_polygon_cli_publication(site: Site, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    config, _, _, gpkg, _ = site
    report = tmp_path / "assessment.docx"
    canonical = tmp_path / "assessment.json"
    args = [
        "assess-polygon",
        str(gpkg),
        "--config",
        str(config),
        "--allow-synthetic",
        "--method",
        "gsdm",
        "--season",
        "annual",
        "--duration-s",
        "3600",
        "--area-evidence",
        "invented polygon",
        "--eaf",
        "1",
        "--input-evidence",
        "invented factors",
        "--full-worksheet",
        "--report-docx",
        str(report),
        "--result-json",
        str(canonical),
        "--run-json",
        str(tmp_path / "run.json"),
    ]
    assert main(args[: args.index("--report-docx")]) == 2
    assert "--full-worksheet requires --report-docx" in capsys.readouterr().err
    invalid = args.copy()
    invalid[args.index("--result-json") + 1] = str(tmp_path / "invalid.txt")
    assert main(invalid) == 2
    assert not report.exists() and not (tmp_path / "run.json").exists()
    canonical.write_bytes(b"keep")
    assert main(args) == 7
    assert canonical.read_bytes() == b"keep"
    assert not report.exists() and not (tmp_path / "run.json").exists()
    canonical.unlink()
    capsys.readouterr()
    assert main(args) == 0
    output = json.loads(capsys.readouterr().out)
    assert output["kind"] == "australian_rule_assessment"
    assert json.loads((tmp_path / "run.json").read_text(encoding="utf-8")) == output
    assert output["run"]["catchment"]["source_geometry_sha256"]
    assert is_zipfile(report)
    with ZipFile(report) as document:
        assert b"Full evidence worksheet" in document.read("word/document.xml")
    result = result_from_json(canonical.read_text(encoding="utf-8"))
    assert result.cases[0].calculation is CalculationStatus.COMPUTED
    assert result.cases[0].depths[0].adopted_mm is None


def test_practical_polygon_workflow(site: Site, tmp_path: Path) -> None:
    _, registries, parent, gpkg, _ = site
    long_run = assess_polygon(
        gpkg,
        registries,
        area_evidence="invented polygon",
        methods=(Method.GTSMR,),
        seasons=(ANNUAL,),
        durations_s=(86400,),
    )
    case = next(case for case in long_run.result.cases if case.zone_id == "coastal")
    assert case.calculation is CalculationStatus.COMPUTED
    assert len(case.depths) == 1
    baseline = Period(1961, 1990)
    evidence = Evidence("invented evidence", "test")
    scenario = calculate_assessment_scenario(
        long_run.result,
        case.case_id,
        DepthStage.ADJUSTED,
        baseline,
        evidence,
        Warming("invented scenario", 2, baseline, 0, evidence),
        load_rates(registries.resolve(RATE_ID)),
        RateChoice.CENTRAL,
        development_only=True,
    )
    (projection,) = scenario.depths
    historical_depth = case.depths[0].adjusted_mm
    assert historical_depth is not None
    assert projection.depth_mm == pytest.approx(historical_depth * 1.08**2)
    spatial = distribute_from_registry(
        registries,
        SelectedGrossDepth(86400, projection.depth_mm, "invented selected depth", "invented scenario"),
        catchment_wkt=parent.wkt,
        subareas=(
            ("north", box(140.50, -30.991, 140.52, -30.98).wkt),
            ("south", box(140.50, -31, 140.52, -30.991).wkt),
        ),
        crs="EPSG:4283",
        normalization_reference="invented explicit normalization",
    )
    target = ParentGrossTarget(
        "invented event",
        "scenario",
        "invented selected depth",
        86400,
        long_run.catchment.area_km2,
        projection.depth_mm,
    )
    temporal = generate_storm(
        StormRequest(
            Method.GTSMR,
            SeasonKind.ANNUAL,
            target.area_km2,
            86400,
            21600,
            target.gross_depth_mm,
            "fixture",
            DepthKind.SCENARIO,
            target.depth_reference,
            "invented eligibility",
            "coastal",
        ),
        registries,
    )
    storm = design_storm_from_spatial_depths(
        parent=target,
        subareas=spatial.gross_subareas,
        selection=temporal.series.selection,
        timestep_seconds=21600,
    )
    assert storm.parent_target_verified
    expected = target.area_km2 * target.gross_depth_mm * 1000
    assert storm.total_volume_m3 == pytest.approx(expected, rel=1e-12)
    assert storm.interval_volumes_m3 == pytest.approx((expected / 4, 0, expected / 2, expected / 4), rel=1e-12)
    write_gtsmr_geopackage(spatial, tmp_path / "rainfall.gpkg", event_reference=target.event_id)
    render_rorb_stm(storm, ("north", "south"), 200, title="Synthetic workflow").write_stm(tmp_path / "event.stm")
    render_tuflow_csv(storm, (("north", "Rain_N"), ("south", "Rain_S"))).write_csv(tmp_path / "rainfall.csv")
    for name in ("rainfall.gpkg", "event.stm", "rainfall.csv"):
        assert (tmp_path / name).stat().st_size > 0


@pytest.mark.parametrize(("method", "duration"), [(Method.GSDM, 3600), (Method.GTSMR, 86400)])
def test_assessed_storm(
    site: Site, tmp_path: Path, capsys: pytest.CaptureFixture[str], method: Method, duration: int
) -> None:
    config, registries, _, gpkg, _ = site
    short = method is Method.GSDM
    zone = "short-duration" if short else "coastal"
    coverage = box(600000, -3700000, 1100000, -3100000)
    rule = ZoneRule(
        method, ANNUAL, zone, coverage, coverage, (duration,), 0, 100, 0, registries.resolve(ZONE_ID).reference(ZONE_ID)
    )
    overrides = (
        polygon_overrides(
            area_evidence="fixture",
            mean_elevation_m=None,
            eaf=1,
            smooth_fraction=0.6,
            rough_fraction=0.4,
            input_evidence="fixture",
        )
        if short
        else ()
    )
    run = assess_with_rules(
        AssessmentRequest(
            VectorCatchment(str(gpkg)),
            methods=(method,),
            seasons=(ANNUAL,),
            durations_s=(duration,),
            overrides=overrides,
        ),
        registries,
        (rule,),
        qualification_reference="synthetic domain",
        case_options={(method, ANNUAL, zone): CandidateOptions(FactorRoute.NATIVE, "fixture")},
        automatic_gsdm_limit=True,
    )
    case = next(c for c in run.cases if c.calculation is CalculationStatus.COMPUTED)
    (depth,) = case.depths
    mm = depth.preliminary_rounded_mm
    assert mm is not None
    audit = tmp_path / "run.json"
    write_assessment(run, run_json=audit)
    before = audit.read_bytes()
    step = duration // 4

    def select(source: bytes | RuleAssessmentRun = before) -> StormRequest:
        return assessed_storm_request(
            source,
            registries,
            case_id=case.case_id,
            duration_s=duration,
            depth_stage=DepthStage.PRELIMINARY_ROUNDED,
            pattern_season=SeasonKind.ANNUAL,
            pattern_id="fixture",
            timestep_s=step,
            eligibility_reference="test",
        )

    request = select(run)
    assert request == select()
    direct = StormRequest(
        method,
        SeasonKind.ANNUAL,
        run.catchment.area_km2,
        duration,
        step,
        mm,
        "fixture",
        DepthKind.HISTORICAL,
        request.depth_reference,
        "test",
        None if short else "coastal",
    )
    assert request == direct
    design = generate_design_storm(request, registries, event_id="A")
    assert design.run == generate_storm(direct, registries)
    storm = design.for_export()
    expected = [mm / 4, 0, mm / 2, mm / 4]
    assert storm.parent_target_verified
    assert storm.total_volume_m3 == pytest.approx(1000 * run.catchment.area_km2 * mm, rel=1e-12)
    stm = tmp_path / "rain.stm"
    render_rorb_stm(storm, ("A",), 200, title="Synthetic").write_stm(stm)
    lines = stm.read_text().splitlines()
    assert float(lines[3].split(",")[0]) * 3600 == step and lines[5] == "0,4"
    assert list(map(float, lines[7:-1])) == expected
    database = tmp_path / "bc_dbase.csv"
    data = tmp_path / "rain.csv"
    export = render_tuflow_csv(storm, (("A", "Depth"),))
    export.write_bc_files(database, data, boundary_names={"A": "RF_A"})
    with pytest.raises(FileExistsError):
        export.write_bc_files(database, data, boundary_names={"A": "RF_A"})
    with database.open(newline="") as stream:
        (binding,) = csv.DictReader(stream)
    assert binding["Name"] == "RF_A"
    with (database.parent / binding["Source"]).open(newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert [float(row[binding["Column 1"]]) * 3600 for row in rows] == [i * step for i in range(6)]
    assert [float(row[binding["Column 2"]]) for row in rows] == [0, *expected, 0]

    args = [
        "storm-from-assessment",
        str(audit),
        "--config",
        str(config),
        "--allow-synthetic",
        "--case-id",
        case.case_id,
        "--depth-stage",
        "preliminary_rounded_mm",
        "--duration-s",
        str(duration),
        "--pattern-id",
        "fixture",
        "--pattern-season",
        "annual",
        "--eligibility-reference",
        "test",
        "--timestep-s",
        str(step),
    ]
    assert main(args) == 0
    assert json.loads(capsys.readouterr().out)["run"]["request"]["depth_reference"] == request.depth_reference
    for value, bad in [(case.case_id, "missing"), ("preliminary_rounded_mm", "adopted_mm"), (str(duration), "7")]:
        invalid = args.copy()
        invalid[invalid.index(value)] = bad
        assert main(invalid) == 2
        assert not capsys.readouterr().out
    assert audit.read_bytes() == before
    blocked = replace(case, calculation=CalculationStatus.BLOCKED, depths=())
    with pytest.raises(ValueError, match="complete applicable"):
        select(replace(run, result=replace(run.result, cases=(blocked,))))
    for key, value in (("geometry_sha256", "a" * 64), ("area_km2", 2)):
        modified = json.loads(before)
        modified["run"]["catchment"][key] = value
        with pytest.raises(ValueError, match="polygon"):
            select(json.dumps(modified).encode())
    modified = json.loads(before)
    row = next(c for c in modified["run"]["result"]["cases"] if c["case_id"] == case.case_id)
    row["depths"][0]["preliminary_rounded_mm"] = mm * 2
    with pytest.raises(ValueError, match="trace"):
        select(json.dumps(modified).encode())
    with pytest.raises(ValueError):
        generate_design_storm(replace(request, pattern_id="missing"), registries, event_id="A")

    modified = json.loads(before)
    modified["run"]["result"]["cases"][0]["resources"].pop()
    with pytest.raises(ValueError, match="resource identity"):
        select(json.dumps(modified).encode())
    modified = json.loads(before)
    modified["run"]["decisions"].clear()
    with pytest.raises(ValueError, match="applicability decision"):
        select(json.dumps(modified).encode())
    modified = json.loads(before)
    modified["run"]["candidates"] *= 2
    with pytest.raises(ValueError, match="ambiguous"):
        select(json.dumps(modified).encode())
    area = run.catchment.area_km2
    partial = SubareaGrossDepth("a", "a" * 64, area / 2, area * mm / 2)
    with pytest.raises(ValueError):
        generate_design_storm(request, registries, event_id="A", subareas=(partial,))
    scaled = SubareaGrossDepth("a", "a" * 64, area, area * mm / 1.2, climate_factor=1.2)
    with pytest.raises(ValueError, match="climate"):
        generate_design_storm(request, registries, event_id="A", subareas=(scaled,))
