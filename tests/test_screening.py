"""Screening is an exact projection of the existing decision stream, including refusals."""

# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false, reportUnknownArgumentType=false
# pyright: reportUnknownVariableType=false
import csv
import json
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
from pyogrio.raw import read

from pmp_toolkit.core.models import Footprint, Method, PointAreaCatchment
from pmp_toolkit.gis.applicability import evaluate_applicability
from pmp_toolkit.gis.bom_rules import ANNUAL, WINTER, load_australian_rules
from pmp_toolkit.gis.catchments import resolve_point_area
from pmp_toolkit.gis.screening import ScreeningSite, write_screening_map
from tests.test_bom_rules import _prepare  # pyright: ignore[reportPrivateUsage]

SITES = (
    ScreeningSite("west", 140.4, -31),
    ScreeningSite("transition", 143.05, -31),
    ScreeningSite("near", 141, -29),
    ScreeningSite("overlap", 142.1, -29.5),
    ScreeningSite("ocean", 146, -29),
    ScreeningSite("held", 140.6, -31, sampled=False),
)


def test_named_screening_reopens_and_agrees_with_individual_decisions(tmp_path: Path) -> None:
    registries, _, _ = _prepare(tmp_path, bundled_rules=True)
    rules = load_australian_rules(registries, durations_s=(86400,))

    def screen(name: str, sites: tuple[ScreeningSite, ...]):
        return write_screening_map(
            tmp_path / name,
            registries,
            sites,
            crs="EPSG:4283",
            area_km2=100,
            footprint=Footprint.POINT_SAMPLE,
            season=ANNUAL,
            durations_s=(86400,),
        )

    labels = ("=1+2", "+site", "-west", "@east", "'=literal", "001")
    labelled = screen("labels", tuple(ScreeningSite(label, 140.4, -31) for label in labels))
    folder = tmp_path / "labels"
    with (folder / "screening.csv").open(encoding="utf-8", newline="") as stream:
        assert {row["site_id"] for row in csv.DictReader(stream)} == {
            "'=1+2",
            "'+site",
            "'-west",
            "'@east",
            "''=literal",
            "001",
        }
    metadata, _, _, attributes = read(folder / "screening.gpkg")
    assert set(dict(zip(metadata["fields"], attributes, strict=True))["site_id"]) == set(labels)
    provenance = json.loads((folder / "screening.json").read_text(encoding="utf-8"))
    assert {site["site_id"] for site in provenance["sites"]} == {r.site_id for r in labelled} == set(labels)

    rows = screen("all", SITES)
    tiles = screen("first", SITES[:3]) + screen("second", SITES[3:-1]) + screen("held", SITES[-1:])
    assert tuple(sorted(tiles, key=lambda row: (row.site_id, row.scenario_id))) == rows
    for site in SITES:
        if not site.sampled:
            assert {r.reason for r in rows if r.site_id == site.site_id} == {"unsampled"}
            continue
        point = resolve_point_area(PointAreaCatchment(site.x, site.y, "EPSG:4283", 100))
        expected = {
            (d.method.value, d.zone_id or "", d.applicability.value, d.zone_availability.value, d.reason)
            for method in Method
            for d in evaluate_applicability(point, method, ANNUAL, 86400, rules.rules)
        }
        assert {
            (r.method, r.zone, r.applicability, r.availability, r.reason) for r in rows if r.site_id == site.site_id
        } == expected
    assert {r.reason for r in rows if r.site_id == "transition" and r.method == "gsam"} == {
        "screening_point_outside_source_coverage"
    }
    assert any(r.site_id == "near" and r.reason == "screening_point_near_boundary" for r in rows)
    assert {r.method for r in rows if r.site_id == "overlap" and r.reason == "screening_point_inside_zone"} == {
        "gsam",
        "gtsmr",
    }
    bundle = tmp_path / "all"
    meta, _, geometry, values = read(bundle / "screening.gpkg")
    assert meta["crs"] == "EPSG:9473" and len(geometry) == len(rows)
    cols = dict(zip(meta["fields"], values, strict=True))
    assert list(zip(cols["site_id"], cols["scenario_id"], cols["reason"], strict=True)) == [
        (r.site_id, r.scenario_id, r.reason) for r in rows
    ]
    with (bundle / "screening.csv").open(encoding="utf-8", newline="") as stream:
        csv_rows = list(csv.DictReader(stream))
    assert [r["reason"] for r in csv_rows] == [r.reason for r in rows]
    assert {r["purpose"] for r in csv_rows} == {"screening_only"}
    evidence = json.loads((bundle / "screening.json").read_text(encoding="utf-8"))
    assert evidence["qualification"] == rules.qualification_reference
    assert [r["sha256"] for r in evidence["resources"]] == [resource.sha256 for resource in rules.resources]
    root = ET.parse(bundle / "screening.qgs")
    assert root.findtext("./projectCrs/spatialrefsys/authid") == "EPSG:9473"
    assert root.find("./ProjectViewSettings/DefaultViewExtent") is not None
    layers = root.findall("./projectlayers/maplayer")
    assert len(layers) == len({r.scenario_id for r in rows})
    for layer in layers:
        assert layer.findtext("./srs/spatialrefsys/authid") == "EPSG:9473"
        scenario = str(layer.findtext("layername")).removeprefix("Screening only · ")
        assert str(layer.findtext("datasource")).startswith("./screening.gpkg|")
        assert {c.get("value") for c in layer.findall(".//category")} == {
            r.reason for r in rows if r.scenario_id == scenario
        }
    with pytest.raises(FileExistsError):
        screen("all", SITES)


def test_screening_winter_and_approximate_overlap(tmp_path: Path) -> None:
    registries, _, _ = _prepare(tmp_path, bundled_rules=True)
    for footprint in (Footprint.POINT_SAMPLE, Footprint.CIRCLE):
        rows = write_screening_map(
            tmp_path / footprint.value,
            registries,
            (SITES[0],),
            crs="EPSG:4283",
            area_km2=100,
            footprint=footprint,
            season=WINTER,
            durations_s=(86400, 1),
            methods=(Method.GTSMR,),
        )
        assert len(rows) == 2 and all(r.zone == "swwa" for r in rows)
        assert any(r.reason == "duration_not_qualified" for r in rows)
        (row,) = [r for r in rows if r.duration_s == 86400]
        assert row.applicability == "uncertain"
        if footprint is Footprint.POINT_SAMPLE:
            assert row.reason == "screening_point_inside_zone"
        else:
            assert row.reason == "approximate_footprint" and row.overlap_fraction == row.coverage_fraction == 1.0


def test_bad_sites_do_not_publish(tmp_path: Path) -> None:
    registries, _, _ = _prepare(tmp_path, bundled_rules=True)
    for sites in ((), (SITES[0], SITES[0]), (*SITES, ScreeningSite("bad", 0, 0))):
        with pytest.raises(ValueError):
            write_screening_map(
                tmp_path / "failed",
                registries,
                sites,
                crs="EPSG:4283",
                area_km2=100,
                footprint=Footprint.POINT_SAMPLE,
                season=ANNUAL,
                durations_s=(86400,),
            )
        assert not (tmp_path / "failed").exists()


def test_offline_guard_precedes_rule_projection_and_screening(tmp_path: Path) -> None:
    from unittest.mock import patch

    from pmp_toolkit.core.models import AssessmentRequest
    from pmp_toolkit.gis.bom_rules import assess_australian

    registries, _, _ = _prepare(tmp_path, bundled_rules=True)
    point = PointAreaCatchment(140.4, -31, "EPSG:4283", 100)
    destination = tmp_path / "never-published"
    with (
        patch("pyproj.network.is_network_enabled", return_value=True),
        patch("pyproj.Transformer.from_crs", side_effect=AssertionError("projection before offline check")),
    ):
        with pytest.raises(ValueError, match="PROJ network"):
            assess_australian(AssessmentRequest(point, durations_s=(86400,)), registries)
        with pytest.raises(ValueError, match="PROJ network"):
            resolve_point_area(point)
        with pytest.raises(ValueError, match="PROJ network"):
            write_screening_map(
                destination,
                registries,
                SITES,
                crs="EPSG:4283",
                area_km2=100,
                footprint=Footprint.POINT_SAMPLE,
                season=ANNUAL,
                durations_s=(86400,),
            )
    assert not destination.exists()
