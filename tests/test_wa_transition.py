"""Preserve separate WA tropical and inland transition decisions."""

# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false, reportUnknownVariableType=false
# pyright: reportUnknownArgumentType=false
import json
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from shutil import copytree
from zipfile import is_zipfile

import numpy as np
import pytest
import rasterio
import shapely
from pyogrio.raw import write
from rasterio.transform import Affine
from shapely.geometry import box

from pmp_toolkit.cli import main
from pmp_toolkit.core.codec import request_to_json, result_from_json, result_to_json
from pmp_toolkit.core.models import (
    Applicability,
    AssessmentRequest,
    Availability,
    CalculationStatus,
    Method,
    Season,
    SeasonKind,
)
from pmp_toolkit.data.contract import IncompatibleResource, file_digest, json_bytes, parse_manifest
from pmp_toolkit.data.registry import RegistrySet
from pmp_toolkit.gis.bom_rules import (
    WINTER,
    ZONE_ID,
    assess_wa_transition,
)
from pmp_toolkit.gis.catchments import resolve_catchment
from pmp_toolkit.methods import gsam
from pmp_toolkit.workflow import CandidateOptions, FactorRoute
from scripts.synthetic_pack import stage_synthetic
from tests.bom_fixtures import install_profile, native_project, qualification_document, site_polygon


@pytest.fixture(scope="module")
def wa_contexts(
    tmp_path_factory: pytest.TempPathFactory,
) -> tuple[RegistrySet, RegistrySet, bytes, bytes, Path, Path]:
    """Invented transition and two immutable selections, not WA scientific evidence."""
    root = tmp_path_factory.mktemp("wa-transition")
    public_dir = root / "public"
    public_config, tropical = native_project(public_dir, grid_left=143.045, grid_top=-30.965)
    local_dir = root / "local"
    local_dir.mkdir()
    vectors = local_dir / "vectors"
    vectors.mkdir()
    staged = vectors / "staged"
    copytree(public_dir / "base" / "vectors" / "staged", staged)
    version = "0.1.0-synthetic.2"
    manifest_path = staged / "manifest.json"
    manifest = parse_manifest(manifest_path.read_bytes())
    manifest["pack_version"] = version
    manifest_path.write_bytes(json_bytes(manifest))
    vector_registry, vector_index = install_profile(staged, local_dir / "installed")

    numeric = local_dir / "gsam"
    numeric.mkdir()
    staged = numeric / "staged"
    stage_synthetic(staged, version, profile="gsam")
    manifest_path = staged / "manifest.json"
    manifest = parse_manifest(manifest_path.read_bytes())
    template = manifest["resources"].pop()
    (staged / template["path"]).unlink()
    del manifest["files"][template["path"]]
    path = "resources/inland.json"
    item = template.copy()
    item.update(id="gsam.depth-area.inland", schema=gsam.TABLE_SCHEMA, path=path, units="mm")
    manifest["resources"].append(item)
    area = resolve_catchment(site_polygon(143.05, -31)).area_km2
    (staged / path).write_bytes(
        json_bytes(
            {
                "zone": "inland",
                "policy_evidence": "invented",
                "nodes": [
                    {
                        "season": season,
                        "duration_s": 86400,
                        "area_km2": area,
                        "depth_mm": depth,
                        "source_locator": "invented",
                        "missing_reason": None,
                    }
                    for season, depth in (("summer", 400), ("autumn", 500))
                ],
            }
        )
    )
    manifest["files"][path] = file_digest(staged / path)
    for identifier, units, value in (
        (gsam.ANNUAL_EPW_ID, "mm", 104.5),
        (gsam.AUTUMN_EPW_ID, "mm", 35.5),
        (gsam.TAF_ID, "dimensionless", 1.5),
    ):
        path = f"resources/{identifier}.tif"
        item = template.copy()
        item.update(id=identifier, path=path, units=units, schema=gsam.GRID_SCHEMA, format="geotiff", crs="EPSG:4283")
        manifest["resources"].append(item)
        with rasterio.open(
            staged / path,
            "w",
            driver="GTiff",
            width=8,
            height=8,
            count=1,
            dtype="float64",
            crs="EPSG:4283",
            transform=Affine(0.005, 0, 143.045, 0, -0.005, -30.965),
            nodata=-9999,
        ) as dataset:
            dataset.write(np.full((8, 8), value), 1)
        manifest["files"][path] = file_digest(staged / path)
    manifest_path.write_bytes(json_bytes(manifest))
    gsam_registry, numeric_index = install_profile(staged, local_dir / "installed")
    southeast = RegistrySet((vector_registry, gsam_registry))
    local_config = local_dir / "project.json"
    local_config.write_bytes(
        json_bytes(
            {
                "schema_version": 1,
                "data_root": "installed",
                "indices": [
                    {"path": str(index.path.relative_to(local_dir)), "sha256": index.sha256}
                    for index in (vector_index, numeric_index)
                ],
            }
        )
    )
    public_vector = tropical.resolve(ZONE_ID).reference(ZONE_ID)
    local_vector = vector_registry.reference(ZONE_ID)
    assert public_vector.sha256 == local_vector.sha256
    public_doc = qualification_document(public_vector.pack.manifest_sha256, public_vector.sha256)
    public_doc["wa_tropical_zone"] = "coastal"
    local_doc = qualification_document(local_vector.pack.manifest_sha256, local_vector.sha256)
    local_doc["wa_tropical_zone"] = "coastal"
    local_doc["external_domains"] = [
        {
            "role": "wa-transition",
            "season": "annual",
            "durations_s": [86_400],
            "min_area_km2": 1,
            "max_area_km2": 100,
            "evidence": "invented WA duration and area bounds; not a BoM qualification",
        }
    ]
    return tropical, southeast, json_bytes(public_doc), json_bytes(local_doc), public_config, local_config


def _wa_request() -> AssessmentRequest:
    return AssessmentRequest(site_polygon(143.05, -31), durations_s=(43_200, 86_400, 432_000))


def test_wa_transition_separate_pinned_native_alternatives(
    wa_contexts: tuple[RegistrySet, RegistrySet, bytes, bytes, Path, Path],
) -> None:
    tropical, southeast, public_data, local_data, _, _ = wa_contexts
    request = _wa_request()
    run = assess_wa_transition(
        request,
        tropical,
        southeast,
        qualification_bytes=public_data,
        expected_sha256=sha256(public_data).hexdigest(),
        gsam_qualification_bytes=local_data,
        gsam_expected_sha256=sha256(local_data).hexdigest(),
        default_options=CandidateOptions(FactorRoute.NATIVE, "invented area"),
    )
    assert set(run.result.request.packs) == {*tropical.packs, *southeast.packs}
    assert result_from_json(result_to_json(run.result)) == run.result
    coastal, inland = run.result.cases
    assert (coastal.method, coastal.zone_id) == (Method.GTSMR, "coastal")
    assert (inland.method, inland.zone_id) == (Method.GSAM, "inland")
    assert coastal.calculation is CalculationStatus.PARTIAL
    assert inland.calculation is CalculationStatus.PARTIAL
    assert [depth.duration_s for depth in coastal.depths] == [86_400, 432_000]
    assert [depth.duration_s for depth in inland.depths] == [86_400]
    assert all(depth.adopted_mm is None for case in run.result.cases for depth in case.depths)
    assert all(resource.pack in tropical.packs for resource in coastal.resources)
    assert all(resource.pack in southeast.packs for resource in inland.resources)
    gt, gs = (candidate for _, candidate in run.candidates)
    assert gt.packs == tropical.packs and gs.packs == southeast.packs
    assert gt.gtsmr is not None
    # Independent invented-grid check: 36 centres, 18 per TAF half.
    assert [mean.centre_count for mean in gt.gtsmr.grid_means] == [36, 36, 36]
    raw = 200 - 100 * (run.catchment.area_km2 - 1) / 99
    expected = raw * (104.5 / 120) * 0.8 * 1.25
    assert coastal.depths[0].adjusted_mm == pytest.approx(expected, rel=1e-12)
    gs_expected = 400 * (104.5 / 80.8) * 1.5
    assert inland.depths[0].adjusted_mm == pytest.approx(gs_expected, rel=1e-12)
    assert inland.depths[0].preliminary_rounded_mm == 780
    assert gs.gsam[0].preliminary.autumn_adjusted_mm == pytest.approx(375, rel=1e-12)
    assert len({pack.pack_version for pack in run.result.request.packs}) == 2
    with pytest.raises(IncompatibleResource, match="Mixed"):
        RegistrySet((tropical.resolve(ZONE_ID), southeast.resolve(ZONE_ID)))


def test_wa_transition_unqualified_scope_preserves_tropical(
    wa_contexts: tuple[RegistrySet, RegistrySet, bytes, bytes, Path, Path],
) -> None:
    tropical, southeast, public_data, local_data, _, _ = wa_contexts
    request = replace(_wa_request(), durations_s=(86_400,))
    options = CandidateOptions(FactorRoute.NATIVE, "invented area", gsam_eligibility_reference="not qualification")
    vector = southeast.resolve(ZONE_ID).reference(ZONE_ID)
    local_ordinary = qualification_document(vector.pack.manifest_sha256, vector.sha256)
    local_ordinary["wa_tropical_zone"] = "coastal"
    ordinary_sidecar = json_bytes(local_ordinary)
    for sidecar, digest in (
        (None, None),
        (local_data, "0" * 64),
        (public_data, sha256(public_data).hexdigest()),
        (ordinary_sidecar, sha256(ordinary_sidecar).hexdigest()),
    ):
        run = assess_wa_transition(
            request,
            tropical,
            southeast,
            qualification_bytes=public_data,
            expected_sha256=sha256(public_data).hexdigest(),
            gsam_qualification_bytes=sidecar,
            gsam_expected_sha256=digest,
            default_options=options,
        )
        coastal, inland = run.result.cases
        assert coastal.calculation is CalculationStatus.COMPUTED
        assert inland.calculation is CalculationStatus.BLOCKED
        assert not inland.depths
        assert any(diagnostic.code == "wa_transition_unqualified" for diagnostic in inland.diagnostics)

    run = assess_wa_transition(
        request,
        tropical,
        qualification_bytes=public_data,
        expected_sha256=sha256(public_data).hexdigest(),
        default_options=options,
    )
    assert run.result.cases[0].calculation is CalculationStatus.COMPUTED
    assert run.result.cases[1].calculation is CalculationStatus.BLOCKED
    assert run.result.cases[1].availability is Availability.MISSING


@pytest.mark.parametrize(
    ("x", "y", "width"),
    [(143.3, -31, 0.03), (143.19, -31, 0.03), (143.05, -31, 0.0001)],
)
def test_wa_transition_rejects_outside_boundary_and_area(
    wa_contexts: tuple[RegistrySet, RegistrySet, bytes, bytes, Path, Path],
    x: float,
    y: float,
    width: float,
) -> None:
    tropical, southeast, public_data, local_data, _, _ = wa_contexts
    request = replace(_wa_request(), catchment=site_polygon(x, y, width), durations_s=(86_400,))
    run = assess_wa_transition(
        request,
        tropical,
        southeast,
        qualification_bytes=public_data,
        expected_sha256=sha256(public_data).hexdigest(),
        gsam_qualification_bytes=local_data,
        gsam_expected_sha256=sha256(local_data).hexdigest(),
        default_options=CandidateOptions(FactorRoute.NATIVE, "invented area"),
    )
    assert all(case.applicability is not Applicability.APPLICABLE for case in run.result.cases)
    assert not run.candidates


def test_wa_transition_cli(
    wa_contexts: tuple[RegistrySet, RegistrySet, bytes, bytes, Path, Path],
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _, _, public_data, local_data, public_config, local_config = wa_contexts
    request = tmp_path / "request.json"
    request.write_text(request_to_json(replace(_wa_request(), durations_s=(86_400,))), encoding="utf-8")
    public_rule, local_rule = tmp_path / "public.json", tmp_path / "local.json"
    public_rule.write_bytes(public_data)
    local_rule.write_bytes(local_data)
    result_path = tmp_path / "result.json"
    args = [
        "assess",
        str(request),
        "--wa-transition",
        "--config",
        str(public_config),
        "--allow-synthetic",
        "--qualification",
        str(public_rule),
        "--qualification-sha256",
        sha256(public_data).hexdigest(),
        "--route",
        "native",
        "--area-evidence",
        "invented area",
    ]
    assert main(args) == 8
    blocked = json.loads(capsys.readouterr().out)["run"]["result"]["cases"]
    assert [case["calculation"] for case in blocked] == ["computed", "blocked"]
    for invalid in (
        ["--gsam-config", str(tmp_path / "missing-project.json")],
        ["--gsam-config", str(local_config), "--gsam-qualification", str(tmp_path / "missing-sidecar.json")],
    ):
        assert main([*args, *invalid]) == 8
        cases = json.loads(capsys.readouterr().out)["run"]["result"]["cases"]
        assert [case["calculation"] for case in cases] == ["computed", "blocked"]
        assert any(diagnostic["code"] == "wa_gsam_input_unavailable" for diagnostic in cases[1]["diagnostics"])
    args.extend(
        [
            "--gsam-config",
            str(local_config),
            "--gsam-qualification",
            str(local_rule),
            "--gsam-qualification-sha256",
            sha256(local_data).hexdigest(),
            "--result-json",
            str(result_path),
            "--report-docx",
            str(tmp_path / "wa.docx"),
        ]
    )
    assert main(args) == 0
    result = result_from_json(result_path.read_text(encoding="utf-8"))
    assert [case.calculation for case in result.cases] == [CalculationStatus.COMPUTED, CalculationStatus.COMPUTED]
    assert [case.zone_id for case in result.cases] == ["coastal", "inland"]
    assert is_zipfile(tmp_path / "wa.docx")


def test_wa_transition_season_subsets(
    wa_contexts: tuple[RegistrySet, RegistrySet, bytes, bytes, Path, Path],
) -> None:
    tropical, southeast, public_data, local_data, _, _ = wa_contexts
    request = replace(
        _wa_request(),
        durations_s=(86_400,),
        seasons=(Season(SeasonKind.SUMMER), WINTER),
    )
    run = assess_wa_transition(
        request,
        tropical,
        southeast,
        qualification_bytes=public_data,
        expected_sha256=sha256(public_data).hexdigest(),
        gsam_qualification_bytes=local_data,
        gsam_expected_sha256=sha256(local_data).hexdigest(),
        default_options=CandidateOptions(FactorRoute.NATIVE, "invented area"),
    )
    assert [case.calculation for case in run.result.cases] == [
        CalculationStatus.COMPUTED,
        CalculationStatus.BLOCKED,
        CalculationStatus.BLOCKED,
        CalculationStatus.BLOCKED,
    ]
    assert len(run.candidates) == 1


def test_wa_transition_polygon_cli(
    wa_contexts: tuple[RegistrySet, RegistrySet, bytes, bytes, Path, Path],
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _, _, public_data, local_data, public_config, local_config = wa_contexts
    polygon = tmp_path / "catchment.gpkg"
    write(
        polygon,
        shapely.to_wkb([box(143.05, -31, 143.08, -30.97)]),
        [np.array([1])],
        ["id"],
        layer="catchment",
        driver="GPKG",
        geometry_type="Polygon",
        crs="EPSG:4283",
    )
    public_rule, local_rule = tmp_path / "public.json", tmp_path / "local.json"
    public_rule.write_bytes(public_data)
    local_rule.write_bytes(local_data)
    args = [
        "assess-polygon",
        str(polygon),
        "--wa-transition",
        "--config",
        str(public_config),
        "--allow-synthetic",
        "--qualification",
        str(public_rule),
        "--qualification-sha256",
        sha256(public_data).hexdigest(),
        "--duration-s",
        "86400",
        "--gsam-config",
        str(local_config),
        "--gsam-qualification",
        str(local_rule),
        "--gsam-qualification-sha256",
        sha256(local_data).hexdigest(),
    ]
    assert main([*args, "--eligibility-only"]) == 0
    cases = json.loads(capsys.readouterr().out)["run"]["result"]["cases"]
    assert all(case["applicability"] == "applicable" for case in cases)
    assert main([*args, "--area-evidence", "invented area"]) == 0
    cases = json.loads(capsys.readouterr().out)["run"]["result"]["cases"]
    assert [case["calculation"] for case in cases] == ["computed", "computed"]
