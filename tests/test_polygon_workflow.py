"""Exercise a polygon assessment through installed synthetic profiles."""

# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false, reportUnknownVariableType=false
# pyright: reportUnknownArgumentType=false
import json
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
    CalculationStatus,
    Method,
    SeasonKind,
)
from pmp_toolkit.data.registry import RegistrySet
from pmp_toolkit.gis.bom_rules import (
    ANNUAL,
    RULE_ID,
    assess_australian,
)
from pmp_toolkit.methods.gtsmr import (
    ANNUAL_EPW_ID,
)
from pmp_toolkit.rainfall.climate import (
    DepthStage,
    Evidence,
    Period,
    RateChoice,
    Warming,
    calculate_assessment_scenario,
)
from pmp_toolkit.rainfall.gtsmr_spatial import SelectedGrossDepth, distribute_from_registry
from pmp_toolkit.rainfall.model_exports import (
    ParentGrossTarget,
    design_storm_from_spatial_depths,
    render_rorb_stm,
    render_tuflow_csv,
)
from pmp_toolkit.rainfall.scenario_data import RATE_ID, load_rates
from pmp_toolkit.spatial_reporting import write_gtsmr_geopackage
from pmp_toolkit.workflow import CandidateOptions, DepthKind, FactorRoute, StormRequest, assess_polygon, generate_storm
from tests.bom_fixtures import native_project

Site = tuple[Path, RegistrySet, Polygon, Path, Path]


@pytest.fixture(scope="module")
def site(tmp_path_factory: pytest.TempPathFactory) -> Site:
    tmp_path = tmp_path_factory.mktemp("polygon-input")
    config, registries = native_project(tmp_path)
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
