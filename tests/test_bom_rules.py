"""Invented national-zone and duration-line fixtures; not BoM source verification."""

# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false, reportUnknownVariableType=false
# pyright: reportUnknownArgumentType=false
import csv
import json
from collections.abc import Iterator
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
from math import inf, nextafter
from pathlib import Path
from shutil import copytree
from unittest.mock import patch
from zipfile import is_zipfile

import numpy as np
import pytest
import rasterio
import shapely
from pyogrio.raw import write
from rasterio.transform import Affine
from shapely.geometry import LineString, Polygon, box

from pmp_toolkit.cli import main
from pmp_toolkit.core.codec import request_to_json, result_from_json, result_to_json
from pmp_toolkit.core.models import (
    Applicability,
    AssessmentRequest,
    Availability,
    CalculationStatus,
    GeometryCatchment,
    ManualOverride,
    Method,
    ParameterValue,
    PointAreaCatchment,
    Season,
    SeasonKind,
)
from pmp_toolkit.data.config import read_project_config
from pmp_toolkit.data.contract import IncompatibleResource, TrustedIndex, file_digest, json_bytes, parse_manifest
from pmp_toolkit.data.installer import install_pack
from pmp_toolkit.data.registry import Registry, RegistrySet
from pmp_toolkit.gis.applicability import evaluate_applicability
from pmp_toolkit.gis.bom_rules import (
    ANNUAL,
    DISTANCE_POLICY,
    LIMIT_ID,
    LIMIT_SCHEMA,
    RULE_ID,
    RULE_SCHEMA,
    WINTER,
    ZONE_ID,
    ZONE_SCHEMA,
    AustralianRules,
    GsdmDurationConstraint,
    IntermediateFace,
    ZoneRole,
    _method_rules,  # pyright: ignore[reportPrivateUsage]
    _qualification,  # pyright: ignore[reportPrivateUsage]
    _wa_transition_rules,  # pyright: ignore[reportPrivateUsage]
    assess_australian,
    assess_wa_transition,
    load_australian_rules,
)
from pmp_toolkit.gis.catchments import Polygonal, resolve_catchment, to_area_polygon
from pmp_toolkit.methods import gsam
from pmp_toolkit.methods.gtsmr import (
    ANNUAL_EPW_ID,
    DAF_ID,
    GRID_SCHEMA,
    TABLE_SCHEMA,
    TAF_ID,
    AreaInterpolation,
    TableKind,
    resource_id,
    standard_durations,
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
from scripts.synthetic_pack import make_pack, stage_scenario, stage_synthetic, stage_synthetic_gsdm

ROLES = (
    ZoneRole.COASTAL,
    ZoneRole.INLAND,
    ZoneRole.GSAM_COASTAL,
    ZoneRole.GSAM_INLAND,
    ZoneRole.SWWA,
    ZoneRole.COASTAL_TRANSITION,
    ZoneRole.WA_TRANSITION,
    ZoneRole.WCTAS,
)
LABELS = ("invented A", "invented B", "invented C", "invented D", "invented E", "invented F", "invented G", "")
AREAS = (1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, -999.0)
VERSION = "0.1.0-synthetic.1"


def _install(staged: Path, root: Path) -> tuple[Registry, TrustedIndex]:
    index, archive = make_pack(staged, staged.parent)
    trusted = TrustedIndex(index, file_digest(index)["sha256"])
    install_pack(trusted, archive, root)
    return Registry(root, trusted, allow_synthetic=True), trusted


def _vectors(staged: Path, *, bundled_rules: bool = False, sloping_boundary: bool = False) -> None:
    stage_synthetic(staged, VERSION, profile="vectors")
    manifest_path = staged / "manifest.json"
    manifest = parse_manifest(manifest_path.read_bytes())
    item = manifest["resources"][0]
    old = item["path"]
    (staged / old).unlink()
    del manifest["files"][old]
    item["id"] = ZONE_ID
    item["schema"] = ZONE_SCHEMA
    item["path"] = "resources/pmp_boundaries.gpkg"
    item["format"] = "gpkg"
    item["layer"] = "pmp_zones"
    item["crs"] = "EPSG:4283"
    gpkg = staged / item["path"]
    polygons = (
        box(140, -32, 141, -28),
        box(141, -32, 142, -28),
        box(142, -32, 143, -28),
        box(143, -32, 144, -28),
        box(140.1, -31.5, 140.9, -30.5),
        box(141.8, -29.8, 142.2, -29.2),
        box(142.8, -31.5, 143.2, -30.5),
        box(142.9, -29.5, 143.8, -29.0),
    )
    if sloping_boundary:
        # One exterior defines coverage; the remaining invented zones are
        # strictly inside it. The vertical limits cut its oblique south edge.
        polygons = (
            Polygon([(140, -32), (144, -31.75), (144, -28), (140, -28)]),
            box(141.1, -31, 141.9, -29),
            box(142.1, -31, 142.9, -29),
            box(143.1, -31, 143.9, -29),
            *polygons[4:],
        )
    write(
        gpkg,
        shapely.to_wkb(polygons),
        [np.array(LABELS, dtype=object), np.array(AREAS, dtype=np.float64)],
        ["PMP_ZONE", "Area"],
        layer="pmp_zones",
        driver="GPKG",
        geometry_type="Polygon",
        crs="EPSG:4283",
    )
    lines = (
        LineString([(141, -32), (141, -28)]),
        LineString([(142, -32), (142, -28)]),
        LineString([(140, -30), (144, -30)]),
    )
    write(
        gpkg,
        shapely.to_wkb(lines),
        [np.array(["3 hour Limit Line", "6 hour Limit Line", "30° South Limit Line"], dtype=object)],
        ["GSDM_Limit"],
        layer="gsdm_limits",
        driver="GPKG",
        geometry_type="LineString",
        crs="EPSG:4283",
    )
    other = item.copy()
    other["id"] = LIMIT_ID
    other["schema"] = LIMIT_SCHEMA
    other["layer"] = "gsdm_limits"
    manifest["resources"].append(other)
    manifest["files"][item["path"]] = file_digest(gpkg)
    if bundled_rules:
        qualification = _qualification_document(None, file_digest(gpkg)["sha256"])
        rule_path = "resources/applicability.json"
        (staged / rule_path).write_bytes(json_bytes(qualification))
        rule = item.copy()
        del rule["crs"]
        del rule["layer"]
        rule.update(id=RULE_ID, schema=RULE_SCHEMA, path=rule_path, format="json")
        manifest["resources"].append(rule)
        manifest["files"][rule_path] = file_digest(staged / rule_path)
    manifest_path.write_bytes(json_bytes(manifest))


def _qualification_document(manifest_sha256: str | None, geopackage_sha256: str) -> dict[str, object]:
    return {
        "schema_version": 1,
        "review": "invented test qualification",
        "vector_manifest_sha256": manifest_sha256,
        "geopackage_sha256": geopackage_sha256,
        "features": [
            {"fid": i + 1, "label": label, "area": area, "role": role.value}
            for i, (label, area, role) in enumerate(zip(LABELS, AREAS, ROLES, strict=True))
        ],
        "zone_uncertainty_m": 10,
        "duration_uncertainty_m": 10,
        "wa_tropical_zone": "inland",
        "inland_precedence": False,
        "gsdm_controls": [
            {"longitude": 140.5, "latitude": -31, "band": "three"},
            {"longitude": 141.5, "latitude": -31, "band": "intermediate"},
            {"longitude": 143.5, "latitude": -31, "band": "six"},
        ],
        "gsdm_distance_policy": DISTANCE_POLICY,
        "external_domains": [
            {
                "role": role.value,
                "season": "annual",
                "durations_s": [86_400, 172_800, 259_200],
                "min_area_km2": 5,
                "max_area_km2": 1000,
                "evidence": "invented domain, not a published threshold",
            }
            for role in (ZoneRole.GSAM_COASTAL, ZoneRole.GSAM_INLAND, ZoneRole.WCTAS)
        ],
    }


def _prepare(
    tmp_path: Path, *, bundled_rules: bool = False
) -> tuple[RegistrySet, tuple[TrustedIndex, ...], dict[str, object]]:
    tmp_path.mkdir(parents=True, exist_ok=True)
    root = tmp_path / "installed"
    (tmp_path / "vectors").mkdir()
    (tmp_path / "gsdm").mkdir()
    staged = tmp_path / "vectors" / "staged"
    _vectors(staged, bundled_rules=bundled_rules)
    vectors, vector_index = _install(staged, root)
    staged = tmp_path / "gsdm" / "staged"
    stage_synthetic_gsdm(staged, VERSION)
    gsdm, gsdm_index = _install(staged, root)
    ref = vectors.reference(ZONE_ID)
    return (
        RegistrySet((vectors, gsdm)),
        (vector_index, gsdm_index),
        _qualification_document(ref.pack.manifest_sha256, ref.sha256),
    )


@pytest.fixture(scope="module")
def shared_prepared(
    tmp_path_factory: pytest.TempPathFactory,
) -> Iterator[tuple[RegistrySet, tuple[TrustedIndex, ...], dict[str, object]]]:
    # Read-only installed profiles; extra-profile installation tests use _prepare directly.
    result = _prepare(tmp_path_factory.mktemp("bom-rules"))
    yield result
    for identifier in (ZONE_ID, "gsdm.dda"):
        result[0].resolve(identifier).verify()


@pytest.fixture
def prepared(
    shared_prepared: tuple[RegistrySet, tuple[TrustedIndex, ...], dict[str, object]],
) -> tuple[RegistrySet, tuple[TrustedIndex, ...], dict[str, object]]:
    registries, indices, document = shared_prepared
    return registries, indices, deepcopy(document)


def _site(x: float, y: float, width: float = 0.03) -> GeometryCatchment:
    return GeometryCatchment(box(x, y, x + width, y + width).wkt, "EPSG:4283")


def _load(registries: RegistrySet, document: dict[str, object]) -> AustralianRules:
    data = json_bytes(document)
    return load_australian_rules(registries, data, expected_sha256=sha256(data).hexdigest())


@pytest.fixture(scope="module")
def default_rules(
    shared_prepared: tuple[RegistrySet, tuple[TrustedIndex, ...], dict[str, object]],
) -> AustralianRules:
    registries, _, document = shared_prepared
    return _load(registries, document)


def _status(
    rules: AustralianRules, x: float, y: float, duration: int, method: Method, season: Season = ANNUAL
) -> dict[str | None, Applicability]:
    resolved = resolve_catchment(_site(x, y))
    return {
        decision.zone_id: decision.applicability
        for decision in evaluate_applicability(resolved, method, season, duration, rules.rules)
    }


def test_national_regions_and_transitions(
    prepared: tuple[RegistrySet, tuple[TrustedIndex, ...], dict[str, object]],
    default_rules: AustralianRules,
) -> None:
    registries, _, document = prepared
    rules = default_rules
    assert _status(rules, 140.2, -29, 86_400, Method.GTSMR)["coastal"] is Applicability.APPLICABLE
    assert _status(rules, 141.2, -29, 86_400, Method.GTSMR)["inland"] is Applicability.APPLICABLE
    assert _status(rules, 140.4, -31, 86_400, Method.GTSMR, WINTER)["swwa"] is Applicability.APPLICABLE
    assert _status(rules, 140.2, -29, 86_400, Method.GTSMR, WINTER)["swwa"] is Applicability.UNCERTAIN
    assert _status(rules, 141.2, -29, 86_400, Method.GTSMR, WINTER)["swwa"] is Applicability.NOT_APPLICABLE
    assert _status(rules, 142.1, -29.5, 86_400, Method.GTSMR)["coastal"] is Applicability.APPLICABLE
    assert _status(rules, 142.1, -29.5, 86_400, Method.GSAM)["coastal"] is Applicability.APPLICABLE
    assert _status(rules, 143.05, -31, 86_400, Method.GTSMR)["inland"] is Applicability.APPLICABLE
    assert _status(rules, 143.05, -31, 86_400, Method.GSAM)["inland"] is Applicability.UNCERTAIN
    assert _status(rules, 143.3, -29.3, 86_400, Method.WCTAS)["wctas"] is Applicability.APPLICABLE
    unresolved = _load(registries, {**document, "wa_tropical_zone": None})
    assert _status(unresolved, 143.05, -31, 86_400, Method.GTSMR)["inland"] is Applicability.UNCERTAIN
    assert _status(unresolved, 143.05, -31, 86_400, Method.GSAM)["inland"] is Applicability.UNCERTAIN
    corrected_guide = _load(registries, {**document, "wa_tropical_zone": "coastal"})
    assert _status(corrected_guide, 143.05, -31, 86_400, Method.GTSMR)["coastal"] is Applicability.APPLICABLE
    assert _status(corrected_guide, 143.05, -31, 86_400, Method.GSAM)["inland"] is Applicability.UNCERTAIN


def test_national_wa_gsam_ordinary_domains_do_not_qualify_transition(
    prepared: tuple[RegistrySet, tuple[TrustedIndex, ...], dict[str, object]],
) -> None:
    registries, _, document = prepared
    document = {**document, "wa_tropical_zone": "coastal"}
    rules = _load(registries, document)
    data = json_bytes(document)
    digest = sha256(data).hexdigest()
    # Interior coastal/inland feature overlaps, then partial WA overlaps on both sides.
    for x in (142.9, 143.05, 143.19, 142.79):
        site = _site(x, -31)
        decisions = evaluate_applicability(resolve_catchment(site), Method.GSAM, ANNUAL, 86_400, rules.rules)
        assert {decision.zone_id for decision in decisions} == {"coastal", "inland"}
        assert all(decision.applicability is Applicability.UNCERTAIN for decision in decisions)
        assert all(decision.reason == "incomplete_source_coverage" for decision in decisions)
        run = assess_australian(
            AssessmentRequest(site, methods=(Method.GSAM,), seasons=(ANNUAL,), durations_s=(86_400,)),
            registries,
            data,
            expected_sha256=digest,
            default_options=CandidateOptions(FactorRoute.MANUAL, "invented", gsam_eligibility_reference="invented"),
        )
        assert not run.candidates
        assert len(run.result.cases) == 2
        assert all(case.calculation is CalculationStatus.BLOCKED for case in run.result.cases)
        assert all(case.applicability is Applicability.UNCERTAIN for case in run.result.cases)
        assert all(not case.depths for case in run.result.cases)

    assert _status(rules, 142.4, -31, 86_400, Method.GSAM)["coastal"] is Applicability.APPLICABLE
    assert _status(rules, 143.4, -31, 86_400, Method.GSAM)["inland"] is Applicability.APPLICABLE
    assert _status(rules, 140.4, -31, 86_400, Method.GTSMR, WINTER)["swwa"] is Applicability.APPLICABLE
    assert _status(rules, 143.05, -31, 86_400, Method.GTSMR)["coastal"] is Applicability.APPLICABLE


def test_partial_external_qualification(
    prepared: tuple[RegistrySet, tuple[TrustedIndex, ...], dict[str, object]],
) -> None:
    registries, _, document = prepared
    coastal = {
        "role": "gsam-coastal",
        "season": "annual",
        "durations_s": [86_400],
        "min_area_km2": 1,
        "max_area_km2": 40_000,
        "evidence": "invented ordinary domain",
    }
    narrower = {**coastal, "durations_s": [259_200], "max_area_km2": 1000}
    rules = _load(registries, {**document, "external_domains": [coastal, narrower]})
    assert _status(rules, 142.4, -29.5, 86_400, Method.GSAM)["coastal"] is Applicability.APPLICABLE
    assert _status(rules, 143.4, -31, 86_400, Method.GSAM)["coastal"] is Applicability.UNCERTAIN
    assert _status(rules, 142.4, -29.5, 259_200, Method.GSAM)["coastal"] is Applicability.APPLICABLE
    inland = resolve_catchment(_site(143.3, -31.3, 0.5))
    assert inland.area_km2 > 1000
    (unknown,) = evaluate_applicability(inland, Method.GSAM, ANNUAL, 259_200, rules.rules)
    assert unknown.applicability is Applicability.UNCERTAIN
    assert unknown.reason == "incomplete_source_coverage"
    # Keep this ordinary-area exclusion control clear of the WA boundary at 142.8 E.
    coastal_site = resolve_catchment(_site(142.25, -31.3, 0.5))
    assert coastal_site.area_km2 > 1000
    (excluded,) = evaluate_applicability(coastal_site, Method.GSAM, ANNUAL, 259_200, rules.rules)
    assert excluded.applicability is Applicability.NOT_APPLICABLE
    assert excluded.reason == "outside_qualified_area_range"
    with pytest.raises(ValueError, match="Overlapping external"):
        _load(registries, {**document, "external_domains": [coastal, coastal]})
    with pytest.raises(ValueError, match="ordinary 2005 guidebook"):
        _load(registries, {**document, "external_domains": [{**coastal, "max_area_km2": 100_000}]})


def test_tasmania_envelope_leaves_gsam_coastal_outside_wctas(
    prepared: tuple[RegistrySet, tuple[TrustedIndex, ...], dict[str, object]],
) -> None:
    registries, _, document = prepared
    roles = (*ROLES[:-1], ZoneRole.TASMANIA_ENVELOPE)
    rules = _load(
        registries,
        {
            **document,
            "features": [
                {"fid": i + 1, "label": label, "area": area, "role": role.value}
                for i, (label, area, role) in enumerate(zip(LABELS, AREAS, roles, strict=True))
            ],
        },
    )
    assert _status(rules, 142.95, -29.3, 86_400, Method.WCTAS)["wctas"] is Applicability.NOT_APPLICABLE
    assert _status(rules, 143.3, -29.3, 86_400, Method.WCTAS)["wctas"] is Applicability.APPLICABLE


def test_duration_season_and_coverage(default_rules: AustralianRules) -> None:
    rules = default_rules
    assert _status(rules, 140.5, -31, 10_800, Method.GSDM)["short-duration"] is Applicability.APPLICABLE
    assert _status(rules, 140.5, -31, 21_600, Method.GSDM)["short-duration"] is Applicability.NOT_APPLICABLE
    assert _status(rules, 143.5, -31, 21_600, Method.GSDM)["short-duration"] is Applicability.APPLICABLE
    assert _status(rules, 143.5, -29, 10_800, Method.GSDM, WINTER)["short-duration"] is Applicability.NOT_APPLICABLE
    assert _status(rules, 143.5, -31, 10_800, Method.GSDM, WINTER)["short-duration"] is Applicability.APPLICABLE
    assert _status(rules, 139.99, -31, 3600, Method.GSDM)["short-duration"] is Applicability.UNCERTAIN
    assert _status(rules, 141, -31, 21_600, Method.GSDM)["short-duration"] is Applicability.UNCERTAIN
    assert _status(rules, 143.5, -31, 3600, Method.GTSMR)["coastal"] is Applicability.NOT_ASSESSED
    assert _status(rules, 143.5, -31, 3600, Method.GSDM, Season(SeasonKind.MONTHLY, 1)) == {
        None: Applicability.NOT_ASSESSED
    }


def test_fixed_duration_bands_without_interpolation(
    prepared: tuple[RegistrySet, tuple[TrustedIndex, ...], dict[str, object]],
) -> None:
    registries, _, document = prepared
    rules = _load(registries, {**document, "gsdm_distance_policy": None})
    assert "GSDM intermediate policy=unqualified" in rules.qualification_reference
    # Independent fixed-band semantics on the invented rectangular partition.
    for duration in (14_400, 18_000, 21_600):
        assert _status(rules, 143.5, -31, duration, Method.GSDM)["short-duration"] is Applicability.APPLICABLE
        assert _status(rules, 140.5, -31, duration, Method.GSDM)["short-duration"] is Applicability.NOT_APPLICABLE
        assert _status(rules, 141.5, -31, duration, Method.GSDM)["short-duration"] is Applicability.UNCERTAIN
    assert _status(rules, 141.5, -31, 10_800, Method.GSDM)["short-duration"] is Applicability.APPLICABLE
    # Crossing either duration boundary must not qualify a longer event.
    assert _status(rules, 140.99, -31, 14_400, Method.GSDM)["short-duration"] is Applicability.UNCERTAIN
    assert _status(rules, 141.99, -31, 21_600, Method.GSDM)["short-duration"] is Applicability.UNCERTAIN
    assert _status(rules, 139.99, -31, 21_600, Method.GSDM)["short-duration"] is Applicability.UNCERTAIN
    assert _status(rules, 143.5, -31, 21_600, Method.GSDM, WINTER)["short-duration"] is Applicability.APPLICABLE
    assert _status(rules, 143.5, -29, 21_600, Method.GSDM, WINTER)["short-duration"] is Applicability.NOT_APPLICABLE


def test_sloping_coverage_clips_projected_duration_faces(tmp_path: Path) -> None:
    staged = tmp_path / "staged"
    _vectors(staged, bundled_rules=True, sloping_boundary=True)
    registry, _ = _install(staged, tmp_path / "installed")
    rules = load_australian_rules(RegistrySet((registry,)))
    annual = tuple(rule for rule in rules.rules if rule.method is Method.GSDM and rule.season == ANNUAL)
    assert len(annual) == 2
    short = next(rule for rule in annual if 3600 in rule.durations_s)
    long = next(rule for rule in annual if 21_600 in rule.durations_s)
    expected = to_area_polygon(Polygon([(140, -32), (144, -31.75), (144, -28), (140, -28)]), "EPSG:4283")
    assert short.coverage.equals(expected)
    assert long.coverage.equals(expected)
    # Allow only the existing GEOS overlay roundoff; no added source coverage.
    assert long.region.difference(expected).area < 0.01
    assert _status(rules, 143.5, -31, 21_600, Method.GSDM)["short-duration"] is Applicability.APPLICABLE
    assert _status(rules, 140.5, -31, 21_600, Method.GSDM)["short-duration"] is Applicability.NOT_APPLICABLE
    assert _status(rules, 143.5, -31, 21_600, Method.GSDM, WINTER)["short-duration"] is Applicability.APPLICABLE
    assert _status(rules, 140.4, -31, 86_400, Method.GTSMR, WINTER)["swwa"] is Applicability.APPLICABLE


def test_tropical_region_is_clipped_to_independently_derived_coverage(
    prepared: tuple[RegistrySet, tuple[TrustedIndex, ...], dict[str, object]],
) -> None:
    registries, _, document = prepared
    qualification = replace(_qualification(document), external_domains=())
    resource = registries.resolve(ZONE_ID).reference(ZONE_ID)
    coverage = box(0, -3_000_000, 10_000, -2_990_000)
    coastal = Polygon([(0, -3_000_000), (10_000, -3_000_000), (10_000, -2_989_999.6), (0, -2_990_000)])
    interior = box(2_000, -2_998_000, 4_000, -2_996_000)
    regions: dict[ZoneRole, Polygonal] = dict.fromkeys(ROLES, interior)
    regions[ZoneRole.COASTAL] = coastal
    assert coastal.difference(coverage).area > 0

    rules = _method_rules(regions, coverage, qualification, resource)
    tropical = next(rule for rule in rules if rule.zone_id == "coastal" and rule.season == ANNUAL)
    assert tropical.coverage is coverage
    assert tropical.region.equals(coverage)
    assert tropical.region.covers(interior)
    assert tropical.region.difference(coverage).is_empty


def test_wa_transition_preserves_coverage_hole_and_clips_overhang(
    prepared: tuple[RegistrySet, tuple[TrustedIndex, ...], dict[str, object]],
) -> None:
    registries, _, document = prepared
    qualification = _qualification({**document, "wa_tropical_zone": "coastal"})
    resource = registries.resolve(ZONE_ID).reference(ZONE_ID)
    outer = box(0, -3_000_000, 10_000, -2_990_000)
    hole = box(5_000, -2_995_000, 7_000, -2_993_000)
    coverage = Polygon(outer.exterior, [hole.exterior])
    wa = box(1_000, -2_999_000, 10_000.1, -2_991_000)
    regions: dict[ZoneRole, Polygonal] = {ZoneRole.WA_TRANSITION: wa}
    rules = _wa_transition_rules(regions, coverage, qualification, resource)
    assert len(rules) == 2
    for rule in rules:
        assert rule.method is Method.GTSMR and rule.zone_id == "coastal"
        assert rule.coverage is coverage
        assert rule.region.equals(wa.intersection(coverage))
        assert rule.region.difference(wa).is_empty
        assert not rule.region.covers(hole.centroid)
        assert rule.region.difference(coverage).is_empty
    with pytest.raises(IncompatibleResource, match="No qualified polygon coverage"):
        _wa_transition_rules({ZoneRole.WA_TRANSITION: hole}, coverage, qualification, resource)


@pytest.mark.parametrize("role", [ZoneRole.COASTAL, ZoneRole.INLAND])
def test_shared_edge_roundoff_preserves_the_projected_union(
    prepared: tuple[RegistrySet, tuple[TrustedIndex, ...], dict[str, object]], role: ZoneRole
) -> None:
    registries, _, document = prepared
    qualification = replace(_qualification(document), external_domains=())
    resource = registries.resolve(ZONE_ID).reference(ZONE_ID)
    top = -2_990_000.0
    coverage = box(0, -3_000_000, 10_000, top)
    # One projected vertex differs by one representable step. Another
    # intersection would move it and can introduce slivers on shared edges.
    zone = Polygon([(0, -3_000_000), (10_000, -3_000_000), (10_000, nextafter(top, inf)), (0, top)])
    regions: dict[ZoneRole, Polygonal] = dict.fromkeys(ROLES, box(2_000, -2_998_000, 4_000, -2_996_000))
    regions[role] = zone
    rules = _method_rules(regions, coverage, qualification, resource)
    name = "coastal" if role is ZoneRole.COASTAL else "inland"
    rule = next(rule for rule in rules if rule.zone_id == name and rule.season == ANNUAL)
    assert rule.coverage is coverage
    assert rule.region.bounds == zone.bounds
    assert rule.region.equals(zone)
    assert not coverage.covers(rule.region)


def test_tropical_coverage_hole_remains_excluded(
    prepared: tuple[RegistrySet, tuple[TrustedIndex, ...], dict[str, object]],
) -> None:
    registries, _, document = prepared
    qualification = replace(_qualification(document), external_domains=())
    resource = registries.resolve(ZONE_ID).reference(ZONE_ID)
    outer = box(0, -3_000_000, 10_000, -2_990_000)
    hole = box(5_000, -2_995_000, 7_000, -2_993_000)
    coverage = Polygon(outer.exterior, [hole.exterior])
    regions: dict[ZoneRole, Polygonal] = dict.fromkeys(ROLES, box(500, -2_999_500, 1_500, -2_998_500))
    regions[ZoneRole.COASTAL] = outer
    rules = _method_rules(regions, coverage, qualification, resource)
    rule = next(rule for rule in rules if rule.zone_id == "coastal" and rule.season == ANNUAL)
    assert rule.coverage is coverage
    assert rule.region.equals(coverage)
    assert not rule.region.covers(hole.centroid)
    with pytest.raises(ValueError, match="contained in its declared source coverage"):
        replace(rule, region=outer)


def test_conservative_intermediate_bounds() -> None:
    region = box(0, 0, 100, 100)
    face = IntermediateFace(region, LineString([(0, 0), (0, 100)]), LineString([(100, 0), (100, 100)]))
    constraint = GsdmDurationConstraint(box(100, 0, 200, 100), (face,), True)
    polygon = box(49, 49, 51, 51)
    assert constraint.evaluate(polygon, 14_400, 0)[0] is Applicability.APPLICABLE
    assert constraint.evaluate(polygon, 18_000, 0)[0] is Applicability.NOT_APPLICABLE
    assert constraint.evaluate(polygon, 16_200, 0)[0] is Applicability.UNCERTAIN
    assert replace(constraint, interpolate=False).evaluate(polygon, 14_400, 0)[0] is Applicability.UNCERTAIN


def test_unqualified_and_incompatible(
    prepared: tuple[RegistrySet, tuple[TrustedIndex, ...], dict[str, object]],
) -> None:
    registries, _, document = prepared
    request = AssessmentRequest(_site(140.5, -31), durations_s=(3600,))
    data = json_bytes(document)
    for payload, digest, availability in (
        (None, None, Availability.NOT_ADMITTED),
        (data, "0" * 64, Availability.NOT_ADMITTED),
    ):
        run = assess_australian(request, registries, payload, expected_sha256=digest)
        assert {case.method for case in run.result.cases} == set(Method)
        assert all(case.availability is availability and not case.depths for case in run.result.cases)
    with pytest.raises(IncompatibleResource, match="inventory"):
        _load(
            registries,
            {
                **document,
                "features": [
                    {"fid": i + 10, "label": label, "area": area, "role": role.value}
                    for i, (label, area, role) in enumerate(zip(LABELS, AREAS, ROLES, strict=True))
                ],
            },
        )
    no_vectors = RegistrySet((registries.resolve("gsdm.dda"),))
    missing = assess_australian(request, no_vectors, data, expected_sha256=sha256(data).hexdigest())
    assert all(case.availability is Availability.MISSING for case in missing.result.cases)
    no_controls = _load(registries, {**document, "gsdm_controls": [], "gsdm_distance_policy": None})
    assert _status(no_controls, 143.5, -31, 21_600, Method.GSDM)["short-duration"] is Applicability.NOT_ASSESSED
    assert _status(no_controls, 143.5, -31, 10_800, Method.GSDM)["short-duration"] is Applicability.APPLICABLE
    assert "GSDM duration controls=three-hour floor only" in no_controls.qualification_reference

    # An incomplete claimed partition is not a qualified fixed-band resource.
    incomplete = _load(
        registries,
        {
            **document,
            "gsdm_controls": [{"longitude": 143.5, "latitude": -31, "band": "six"}],
            "gsdm_distance_policy": None,
        },
    )
    assert "GSDM duration controls=blocked:" in incomplete.qualification_reference
    assert _status(incomplete, 143.5, -31, 21_600, Method.GSDM) == {None: Applicability.NOT_ASSESSED}
    assert _status(incomplete, 140.2, -29, 86_400, Method.GTSMR)["coastal"] is Applicability.APPLICABLE


def test_installed_qualification_without_sidecar(tmp_path: Path) -> None:
    staged = tmp_path / "staged"
    _vectors(staged, bundled_rules=True)
    registry, _ = _install(staged, tmp_path / "installed")
    registries = RegistrySet((registry,))
    request = AssessmentRequest(_site(140.2, -29), methods=(Method.GTSMR,), seasons=(ANNUAL,), durations_s=(86_400,))
    run = assess_australian(request, registries)
    coastal = next(case for case in run.result.cases if case.zone_id == "coastal")
    assert coastal.applicability is Applicability.APPLICABLE
    assert registry.reference(RULE_ID) in coastal.resources
    assert registry.pack.manifest_sha256 in run.qualification_reference
    # A detached record must not omit the exact vector manifest pin.
    data = json_bytes(_qualification_document(None, registry.reference(ZONE_ID).sha256))
    blocked = assess_australian(request, registries, data, expected_sha256=sha256(data).hexdigest())
    assert all(case.availability is Availability.NOT_ADMITTED for case in blocked.result.cases)


def _stage_coastal_table(staged: Path) -> None:
    stage_synthetic(staged, VERSION, profile="gtsmr")
    manifest_path = staged / "manifest.json"
    manifest = parse_manifest(manifest_path.read_bytes())
    item = manifest["resources"][0]
    kind = TableKind.COASTAL_ANNUAL
    item["id"] = resource_id(kind)
    item["schema"] = TABLE_SCHEMA
    item["units"] = "mm"
    item["interpolation"] = AreaInterpolation.LINEAR_AREA.value
    payload = {
        "table_kind": kind.value,
        "interpolation": AreaInterpolation.LINEAR_AREA.value,
        "policy_evidence": "invented test policy",
        "curves": [
            {
                "duration_s": duration,
                "samples": [
                    {"area_km2": 1, "depth_mm": 200, "missing_reason": None},
                    {"area_km2": 100, "depth_mm": 100, "missing_reason": None},
                ],
            }
            for duration in standard_durations(kind)
        ],
    }
    (staged / item["path"]).write_bytes(json_bytes(payload))
    manifest["files"][item["path"]] = file_digest(staged / item["path"])
    manifest_path.write_bytes(json_bytes(manifest))


def test_long_duration_transition_dispatch(tmp_path: Path) -> None:
    # This test installs an extra profile, so do not modify the shared data root.
    registries, _, document = _prepare(tmp_path / "base")
    root = registries.resolve(ZONE_ID).root
    directory = tmp_path / "gtsmr"
    directory.mkdir()
    staged = directory / "staged"
    _stage_coastal_table(staged)
    numeric, _ = _install(staged, root)
    selected = RegistrySet((registries.resolve(ZONE_ID), numeric))
    request = AssessmentRequest(
        _site(142.1, -29.5),
        methods=(Method.GTSMR, Method.GSAM),
        seasons=(ANNUAL,),
        durations_s=(86_400,),
        overrides=tuple(
            ManualOverride(ParameterValue(name, value, unit, "invented"), "invented", Method.GTSMR)
            for name, value, unit in (("epw_mm", 120, "mm"), ("daf", 1, "dimensionless"), ("taf", 1, "dimensionless"))
        ),
    )
    data = json_bytes(document)
    run = assess_australian(
        request,
        selected,
        data,
        expected_sha256=sha256(data).hexdigest(),
        default_options=CandidateOptions(FactorRoute.MANUAL, "invented", gsam_eligibility_reference="invented"),
    )
    coastal = {case.method: case for case in run.result.cases if case.zone_id == "coastal"}
    assert coastal[Method.GTSMR].calculation is CalculationStatus.COMPUTED
    assert coastal[Method.GTSMR].depths[0].adopted_mm is None
    assert coastal[Method.GSAM].applicability is Applicability.APPLICABLE
    assert coastal[Method.GSAM].calculation is CalculationStatus.BLOCKED
    assert not coastal[Method.GSAM].depths
    assert any(diagnostic.code == "external_method" for diagnostic in coastal[Method.GSAM].diagnostics)
    assert len(run.candidates) == 1


def test_dispatch_and_cli(
    tmp_path: Path,
    prepared: tuple[RegistrySet, tuple[TrustedIndex, ...], dict[str, object]],
    capsys: pytest.CaptureFixture[str],
) -> None:
    registries, indices, document = prepared
    data = json_bytes(document)
    digest = sha256(data).hexdigest()
    request = AssessmentRequest(
        _site(140.5, -31, 0.005),
        methods=(Method.GSDM,),
        seasons=(ANNUAL,),
        durations_s=(3600,),
        overrides=tuple(
            ManualOverride(ParameterValue(name, 1, "dimensionless", "invented"), "invented", Method.GSDM)
            for name in ("maf", "eaf")
        ),
    )
    options = CandidateOptions(FactorRoute.MANUAL, "invented")
    run = assess_australian(request, registries, data, expected_sha256=digest, default_options=options)
    (case,) = run.result.cases
    assert case.calculation is CalculationStatus.COMPUTED
    assert case.depths[0].adopted_mm is None
    assert {r.resource_id for r in case.resources} >= {ZONE_ID, LIMIT_ID, "gsdm.dda"}
    assert result_from_json(result_to_json(run.result)) == run.result
    screened = replace(request, catchment=PointAreaCatchment(140.5, -31, "EPSG:4283", 1))
    blocked = assess_australian(screened, registries, data, expected_sha256=digest, default_options=options)
    assert blocked.result.cases[0].applicability is Applicability.UNCERTAIN
    assert not blocked.candidates
    request_path, qualification_path = tmp_path / "request.json", tmp_path / "qualification.json"
    request_path.write_text(request_to_json(request), encoding="utf-8")
    qualification_path.write_bytes(data)
    args = [
        "assess",
        str(request_path),
        "--data-root",
        str(registries.resolve(ZONE_ID).root),
        "--allow-synthetic",
        "--qualification",
        str(qualification_path),
        "--qualification-sha256",
        digest,
        "--route",
        "manual",
        "--area-evidence",
        "invented",
    ]
    for index in indices:
        args.extend(["--index", str(index.path), index.sha256])
    assert main(args) == 0
    output = json.loads(capsys.readouterr().out)
    assert output["kind"] == "australian_rule_assessment"
    assert output["run"]["result"]["cases"][0]["calculation"] == "computed"


def _native_project(tmp_path: Path, *, grid_left: float = 140.49, grid_top: float = -30.97) -> tuple[Path, RegistrySet]:
    """Small invented native inputs; exercise the actual installed-rule and factor path."""
    registries, indices, _ = _prepare(tmp_path / "base", bundled_rules=True)
    root = registries.resolve(ZONE_ID).root
    staged = tmp_path / "spatial" / "staged"
    staged.parent.mkdir()
    stage_synthetic(staged, VERSION, profile="spatial")
    manifest_path = staged / "manifest.json"
    manifest = parse_manifest(manifest_path.read_bytes())
    template = manifest["resources"].pop()
    (staged / template["path"]).unlink()
    del manifest["files"][template["path"]]
    taf = np.ones((8, 8), dtype=np.float64)
    taf[4:] = 1.5
    for identifier, units, grid in (
        (ANNUAL_EPW_ID, "mm", np.full((8, 8), 104.5)),
        (DAF_ID, "dimensionless", np.full((8, 8), 0.8)),
        (TAF_ID, "dimensionless", taf),
    ):
        path = f"resources/{identifier}.tif"
        item = template.copy()
        item.update(id=identifier, path=path, units=units, schema=GRID_SCHEMA, format="geotiff", crs="EPSG:4283")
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
            transform=Affine(0.005, 0, grid_left, 0, -0.005, grid_top),
            nodata=-9999,
        ) as dataset:
            dataset.write(grid, 1)
        manifest["files"][path] = file_digest(staged / path)
    manifest_path.write_bytes(json_bytes(manifest))
    _, spatial_index = _install(staged, root)

    staged = tmp_path / "gtsmr" / "staged"
    staged.parent.mkdir()
    _stage_coastal_table(staged)
    manifest_path = staged / "manifest.json"
    manifest = parse_manifest(manifest_path.read_bytes())
    item = manifest["resources"][0].copy()
    path = "resources/temporal.json"
    item.update(id="gtsmr.temporal.coastal", schema="pmp.temporal-v1", path=path, units="dimensionless")
    manifest["resources"].append(item)
    (staged / path).write_bytes(
        json_bytes(
            {
                "method": "gtsmr",
                "zone": "coastal",
                "groups": [
                    {
                        "season": "annual",
                        "duration_seconds": 86400,
                        "standard_areas_km2": [10],
                        "patterns": [
                            {
                                "pattern_id": "fixture",
                                "kind": "individual",
                                "standard_area_km2": 10,
                                "source_duration_seconds": 86400,
                                "source_locator": "invented",
                                "time_fractions": [0, 0.25, 0.5, 0.75, 1],
                                "cumulative_fractions": [0, 0.25, 0.25, 0.75, 1],
                            }
                        ],
                    }
                ],
            }
        )
    )
    manifest["files"][path] = file_digest(staged / path)
    manifest_path.write_bytes(json_bytes(manifest))
    _, tropical_index = _install(staged, root)

    staged = tmp_path / "scenario" / "staged"
    staged.parent.mkdir()
    stage_scenario(staged, VERSION)
    _, scenario_index = _install(staged, root)
    config = tmp_path / "project.json"
    config.write_bytes(
        json_bytes(
            {
                "schema_version": 1,
                "data_root": str(root.relative_to(tmp_path)),
                "indices": [
                    {"path": str(index.path.relative_to(tmp_path)), "sha256": index.sha256}
                    for index in (*indices, spatial_index, tropical_index, scenario_index)
                ],
            }
        )
    )
    return config, read_project_config(config).open_registries(allow_synthetic=True)


def test_practical_polygon_workflow(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    config, registries = _native_project(tmp_path)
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
        "--report-docx",
        str(report),
        "--result-json",
        str(canonical),
        "--run-json",
        str(tmp_path / "run.json"),
    ]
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
    result = result_from_json(canonical.read_text(encoding="utf-8"))
    assert result.cases[0].calculation is CalculationStatus.COMPUTED
    assert result.cases[0].depths[0].adopted_mm is None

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


@pytest.fixture(scope="module")
def wa_contexts(
    tmp_path_factory: pytest.TempPathFactory,
) -> tuple[RegistrySet, RegistrySet, bytes, bytes, Path, Path]:
    """Invented transition and two immutable selections, not WA scientific evidence."""
    root = tmp_path_factory.mktemp("wa-transition")
    public_dir = root / "public"
    public_config, tropical = _native_project(public_dir, grid_left=143.045, grid_top=-30.965)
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
    vector_registry, vector_index = _install(staged, local_dir / "installed")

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
    area = resolve_catchment(_site(143.05, -31)).area_km2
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
    gsam_registry, numeric_index = _install(staged, local_dir / "installed")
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
    public_doc = _qualification_document(public_vector.pack.manifest_sha256, public_vector.sha256)
    public_doc["wa_tropical_zone"] = "coastal"
    local_doc = _qualification_document(local_vector.pack.manifest_sha256, local_vector.sha256)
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
    return AssessmentRequest(_site(143.05, -31), durations_s=(43_200, 86_400, 432_000))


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
    local_ordinary = _qualification_document(vector.pack.manifest_sha256, vector.sha256)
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
    request = replace(_wa_request(), catchment=_site(x, y, width), durations_s=(86_400,))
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


def test_independent_features_csv(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    from pmp_toolkit.gis import bom_rules, vector

    config, _ = _native_project(tmp_path)
    gpkg = tmp_path / "sites.gpkg"
    write(
        gpkg,
        shapely.to_wkb((box(140.50, -31, 140.52, -30.98), box(140.50, -31, 140.51, -30.99))),
        [np.array(["001", "B"], dtype=object)],
        ["site_id"],
        driver="GPKG",
        layer="catchments",
        geometry_type="Polygon",
        crs="EPSG:4283",
    )
    features = tmp_path / "sites.csv"
    args = [
        "assess-polygon",
        str(gpkg),
        "--config",
        str(config),
        "--allow-synthetic",
        "--layer",
        "catchments",
        "--id-field",
        "site_id",
        "--method",
        "gsdm",
        "--season",
        "annual",
        "--duration-s",
        "3600",
        "--duration-s",
        "7200",
    ]
    table = ["--features-csv", str(features)]
    area = ["--area-evidence", "invented source"]
    features.write_text(
        "feature_id,mean_elevation_m,eaf,smooth_fraction,rough_fraction,input_evidence\n"
        '001,1200,,0.6,0.4,"worksheet, A"\n'
        "absent,,,,,\n"
        "invalid,2000,1,,,conflict\n"
        "nonnumeric,,NaN,,,invalid\n"
        "no-evidence,,1,,,\n"
        "B,,0.9,0.5,0.5,worksheet B\n",
        encoding="utf-8-sig",
    )
    with (
        patch.object(bom_rules, "load_australian_rules", wraps=load_australian_rules) as load,
        patch.object(vector, "read", wraps=vector.read) as read_layer,
        patch.object(vector, "file_digest", wraps=vector.file_digest) as digest,
    ):
        assert main([*args, *table, *area]) == 8
        load.assert_called_once()
        read_layer.assert_called_once()
        assert digest.call_count == 2  # One GeoPackage hash before resolution, one before acceptance.
    output = json.loads(capsys.readouterr().out)
    assert output["kind"] == "australian_rule_assessment_batch"
    rows = output["rows"]
    assert [r["line"] for r in rows] == list(range(2, 8))
    assert [r["exit_code"] for r in rows] == [0, 2, 2, 2, 2, 0]
    assert "do not exist" in rows[1]["message"]
    assert "Explicit evidence" in rows[4]["message"]
    for index, identifier, inputs in [
        (
            0,
            "001",
            [
                "--mean-elevation-m",
                "1200",
                "--smooth-fraction",
                "0.6",
                "--rough-fraction",
                "0.4",
                "--input-evidence",
                "worksheet, A",
            ],
        ),
        (
            5,
            "B",
            ["--eaf", "0.9", "--smooth-fraction", "0.5", "--rough-fraction", "0.5", "--input-evidence", "worksheet B"],
        ),
    ]:
        assert main([*args, *area, "--feature-id", identifier, *inputs]) == 0
        assert rows[index]["feature_id"] == identifier
        assert rows[index]["run"] == json.loads(capsys.readouterr().out)["run"]

    # One out-of-range row must stay blocked without losing its valid neighbour.
    features.write_text("feature_id,eaf,input_evidence\n001,1,line 1\nB,0.8,line 2\n", encoding="utf-8")
    assert main([*args[:-2], *table, *area]) == 8
    rows = json.loads(capsys.readouterr().out)["rows"]
    assert [row["exit_code"] for row in rows] == [0, 8]
    refused = rows[1]["run"]["result"]["cases"][0]
    assert not refused["depths"] and refused["calculation"] == "blocked"
    assert any("EAF outside the worksheet range" in item["message"] for item in refused["diagnostics"])

    features.write_text("feature_id,eaf,input_evidence\n001,1,line 1\nB,0.9,line 2\n", encoding="utf-8")
    assert main([*args[:-2], *table, *area]) == 0
    rows = json.loads(capsys.readouterr().out)["rows"]
    assert all(row["exit_code"] == 0 for row in rows)

    assert main([*args, "--feature-id", "001", "--eligibility-only", "--input-evidence", "unbound"]) == 2
    assert "explicit GSDM factor" in capsys.readouterr().err
    features.write_text("feature_id,input_evidence\n001,unbound\nB,\n", encoding="utf-8")
    assert main([*args, *table, "--eligibility-only"]) == 8
    rows = json.loads(capsys.readouterr().out)["rows"]
    assert [row["exit_code"] for row in rows] == [2, 0]
    assert "explicit GSDM factor" in rows[0]["message"]

    features.write_text("feature_id\nB\n001\n", encoding="utf-8")
    assert main([*args, *table, "--eligibility-only"]) == 0
    rows = json.loads(capsys.readouterr().out)["rows"]
    assert [row["feature_id"] for row in rows] == ["B", "001"]
    assert all(not row["run"]["candidates"] for row in rows)
    assert main([*args, *table, *area]) == 8
    rows = json.loads(capsys.readouterr().out)["rows"]
    assert all(row["exit_code"] == 8 and not row["run"]["result"]["cases"][0]["depths"] for row in rows)


@pytest.mark.parametrize(
    "text",
    [
        "",
        "feature_id\n",
        "feature_id,feature_id\nA,B",
        "feature_id,extra\nA,B",
        "id\nA",
        "feature_id\nA\nA",
        "feature_id\n  ",
        "feature_id\nA,B",
        'feature_id\n"A',
    ],
)
def test_features_csv_rejects_ambiguous_tables(
    text: str,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    features = tmp_path / "features.csv"
    features.write_text(text, encoding="utf-8")
    assert (
        main(["assess-polygon", "a.gpkg", "--id-field", "id", "--features-csv", str(features), "--eligibility-only"])
        == 2
    )
    captured = capsys.readouterr()
    assert not captured.out and json.loads(captured.err)["status"] == "invalid_input"


def test_features_csv_rejects_conflicting_options(capsys: pytest.CaptureFixture[str]) -> None:
    args = ["assess-polygon", "a.gpkg", "--features-csv", "table.csv", "--eligibility-only"]
    for options in [
        [],
        ["--id-field", "id", "--eaf", "1"],
        ["--id-field", "id", "--wa-transition"],
        ["--id-field", "id", "--result-json", "out.json"],
        ["--id-field", "id", "--run-json", "run.json"],
        ["--id-field", "id", "--report-docx", "out.docx"],
    ]:
        assert main([*args, *options]) == 2
        assert json.loads(capsys.readouterr().err)["status"] == "invalid_input"
    with pytest.raises(SystemExit) as error:
        main([*args, "--feature-id", "A"])
    assert error.value.code == 2


def test_example_feature_summary(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    config, _ = _native_project(tmp_path)
    examples = Path(__file__).resolve().parents[1] / "examples"
    summary = tmp_path / "summary.csv"
    args = [
        "assess-polygon",
        str(examples / "catchments.geojson"),
        "--config",
        str(config),
        "--allow-synthetic",
        "--id-field",
        "site_id",
        "--method",
        "gsdm",
        "--season",
        "annual",
        "--duration-s",
        "3600",
        "--duration-s",
        "7200",
        "--summary-csv",
        str(summary),
    ]
    table = ["--features-csv", str(examples / "catchments.csv")]
    area = ["--area-evidence", "Invented tributaries"]

    def read() -> list[dict[str, str]]:
        with summary.open(encoding="utf-8", newline="") as stream:
            return list(csv.DictReader(stream))

    assert main([*args, *table, *area]) == 0
    runs = json.loads(capsys.readouterr().out)["rows"]
    records = read()
    assert [(r["feature_id"], r["duration_s"]) for r in records] == [
        (i, d) for i in ("002", "001") for d in ("3600", "7200")
    ]
    for record in records:
        run = runs[int(record["line"]) - 2]["run"]
        case = run["result"]["cases"][0]
        depth = next(d for d in case["depths"] if d["duration_s"] == int(record["duration_s"]))
        assert float(record["area_km2"]) == run["catchment"]["area_km2"]
        assert json.loads(record["raw_depths_mm"]) == {d["component"]: d["depth_mm"] for d in depth["raw_depths"]}
        assert float(record["adjusted_mm"]) == depth["adjusted_mm"]
        assert float(record["preliminary_rounded_mm"]) == depth["preliminary_rounded_mm"]
        assert record["review"] == case["review"] and not record["adopted_mm"]
    assert main([*args, *table, *area]) == 7
    assert read() == records
    assert not capsys.readouterr().out
    summary.unlink()
    assert main([*args, "--eligibility-only"]) == 2
    assert not summary.exists()
    ids = tmp_path / "ids.csv"
    ids.write_text("feature_id\n002\n001\n", encoding="utf-8")
    assert main([*args, "--features-csv", str(ids), "--eligibility-only"]) == 0
    assert len(read()) == 4 and all(not r["adjusted_mm"] for r in read())
    summary.unlink()
    mixed = tmp_path / "mixed.csv"
    mixed.write_text(
        "feature_id,eaf,smooth_fraction,rough_fraction,input_evidence\n001,0.8,0.6,0.4,blocked\n=1+2,,,,\n002,1,0.6,0.4,valid\n",
        encoding="utf-8",
    )
    assert main([*args, "--features-csv", str(mixed), *area]) == 8
    first, second, error, *valid = read()
    assert first["case_calculation"] == second["case_calculation"] == "blocked"
    assert "EAF" in first["diagnostics"] and not first["adjusted_mm"]
    assert error["feature_id"] == "'=1+2" and error["exit_code"] == "2" and error["reason"]
    assert len(valid) == 2 and all(r["adjusted_mm"] for r in valid)


def test_session_reuse_and_batch_equivalence(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    from pmp_toolkit import AssessmentSession
    from pmp_toolkit.gis import bom_rules
    from pmp_toolkit.reporting import write_assessment

    config, _ = _native_project(tmp_path)
    examples = Path(__file__).resolve().parents[1] / "examples"
    source = examples / "catchments.geojson"
    with AssessmentSession.open(config, allow_synthetic=True) as session:
        with patch.object(bom_rules, "load_australian_rules", wraps=load_australian_rules) as load:
            runs = [
                session.assess_polygon(
                    source,
                    id_field="site_id",
                    feature_ids=(identifier,),
                    methods=(Method.GSDM,),
                    seasons=(ANNUAL,),
                    durations_s=(3600,),
                )
                for identifier in ("002", "001")
            ]
            load.assert_called_once()
        parameters = tmp_path / "ids.csv"
        parameters.write_text("feature_id\n002\nabsent\n001\n", encoding="utf-8")
        batch = session.assess_batch(
            source,
            parameters=parameters,
            id_field="site_id",
            methods=(Method.GSDM,),
            seasons=(ANNUAL,),
            durations_s=(3600,),
        )
        assert [row.feature_id for row in batch.rows] == ["002", "absent", "001"]
        assert batch.rows[1].exit_code == 2 and batch.rows[1].error
        assert [row.run for row in batch.rows if row.run is not None] == runs
        assert all(not case.depths for run in runs for case in run.cases)
        batch.write_summary(tmp_path / "summary.csv")
        cli_summary = tmp_path / "cli.csv"
        args = [
            "assess-polygon",
            str(source),
            "--config",
            str(config),
            "--allow-synthetic",
            "--features-csv",
            str(parameters),
            "--id-field",
            "site_id",
            "--method",
            "gsdm",
            "--season",
            "annual",
            "--duration-s",
            "3600",
            "--eligibility-only",
            "--summary-csv",
            str(cli_summary),
        ]
        assert main(args) == batch.exit_code == 8
        document = json.loads(capsys.readouterr().out)
        assert document == batch.record()
        assert set(document) == {"kind", "schema_version", "rows"}
        assert document["kind"] == "australian_rule_assessment_batch" and document["schema_version"] == 1
        assert set(document["rows"][0]) == {"line", "feature_id", "exit_code", "run"}
        assert set(document["rows"][1]) == {"line", "feature_id", "exit_code", "status", "message"}
        assert cli_summary.read_bytes() == (tmp_path / "summary.csv").read_bytes()
        assert cli_summary.read_text(encoding="utf-8").splitlines()[0] == (
            "line,feature_id,exit_code,status,area_km2,case_id,method,season,zone_id,duration_s,applicability,"
            "case_availability,case_calculation,review,raw_depths_mm,adjusted_mm,preliminary_rounded_mm,"
            "candidate_mm,adopted_mm,reason,diagnostics"
        )
        with pytest.raises(FileExistsError):
            batch.write_summary(tmp_path / "summary.csv")
        runs[0].write_json(tmp_path / "result.json")
        assert result_from_json((tmp_path / "result.json").read_text()) == runs[0].result
        runs[0].write_docx(tmp_path / "report.docx")
        assert is_zipfile(tmp_path / "report.docx")
        record = write_assessment(runs[0], run_json=tmp_path / "audit.json")
        assert json.loads((tmp_path / "audit.json").read_text()) == record
