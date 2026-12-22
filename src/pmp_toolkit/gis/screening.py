"""Named-site screening only. See docs/APPLICABILITY.md for interpretation."""

# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false, reportUnknownArgumentType=false
# pyright: reportUnknownVariableType=false
import csv
import json
import tempfile
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass, fields
from pathlib import Path

import numpy as np
from pyogrio.raw import write

from pmp_toolkit.core.models import Footprint, ManualCatchment, Method, PointAreaCatchment, Season
from pmp_toolkit.data.registry import RegistrySet
from pmp_toolkit.gis.applicability import ApplicabilityDecision, evaluate_candidates
from pmp_toolkit.gis.batch import spreadsheet_text
from pmp_toolkit.gis.bom_rules import load_australian_rules
from pmp_toolkit.gis.catchments import AREA_CRS, resolve_catchment, resolve_point_area

# The categories describe the screening observation, never final eligibility.
_LEGEND = {
    "screening_point_inside_zone": ("Inside zone · uncertain", "0,122,125,255"),
    "screening_point_outside_zone": ("Outside zone · uncertain", "125,139,158,255"),
    "screening_point_near_boundary": ("Near boundary · uncertain", "223,132,19,255"),
    "screening_point_outside_source_coverage": ("Outside coverage · uncertain", "167,50,112,255"),
    "outside_qualified_area_range": ("Excluded by area", "148,63,38,255"),
    "approximate_footprint": ("Approximate footprint · inspect fractions", "45,108,181,255"),
    "duration_not_qualified": ("Duration unqualified", "128,89,165,255"),
    "no_qualified_zone_rule": ("No qualified rule", "91,75,112,255"),
    "unsampled": ("Unsampled", "235,235,235,255"),
}


@dataclass(frozen=True, slots=True)
class ScreeningSite:
    """Named representative coordinate, in x/y order in the declared CRS."""

    site_id: str
    x: float
    y: float
    sampled: bool = True

    def __post_init__(self) -> None:
        name = self.site_id
        if type(name) is not str or not name or name.strip() != name or not name.isprintable():
            raise ValueError("Site ID must be printable, nonblank and trimmed")
        if type(self.sampled) is not bool:
            raise ValueError("Explicit sampled flag must be boolean")


@dataclass(frozen=True, slots=True)
class ScreeningRow:
    """One site and method-zone combination on a single scenario."""

    site_id: str
    scenario_id: str
    method: str
    zone: str
    season: str
    duration_s: int
    area_km2: float
    footprint: str
    applicability: str
    availability: str
    reason: str
    overlap_fraction: float | None
    coverage_fraction: float | None
    purpose: str = "screening_only"


def _project(path: Path, rows: tuple[ScreeningRow, ...], bounds: tuple[float, float, float, float]) -> None:
    """Use a relative provider URI and QGIS' native categorized point renderer."""
    project = ET.Element("qgis", version="3.40.0", projectname="PMP screening only")
    ET.SubElement(project, "title").text = "PMP screening only"
    tree = ET.SubElement(project, "layer-tree-group", name="", checked="Qt::Checked")

    def add_crs(parent: ET.Element) -> None:
        crs = ET.SubElement(parent, "spatialrefsys", nativeFormat="Wkt")
        ET.SubElement(crs, "authid").text = "EPSG:9473"
        ET.SubElement(crs, "wkt").text = AREA_CRS.to_wkt()

    add_crs(ET.SubElement(project, "projectCrs"))
    settings = ET.SubElement(project, "ProjectViewSettings")
    extent = {key: str(value) for key, value in zip(("xmin", "ymin", "xmax", "ymax"), bounds, strict=True)}
    add_crs(ET.SubElement(settings, "DefaultViewExtent", extent))
    spatial = ET.SubElement(ET.SubElement(project, "properties"), "SpatialRefSys")
    ET.SubElement(spatial, "ProjectionsEnabled", type="int").text = "1"
    layers = ET.SubElement(project, "projectlayers")
    scenarios: dict[str, set[str]] = {}
    for row in rows:
        scenarios.setdefault(row.scenario_id, set()).add(row.reason)
    # Show an informative screen first when other layers lack qualified durations.
    order = sorted(scenarios, key=lambda key: "screening_point_inside_zone" not in scenarios[key])
    for index, scenario in enumerate(order):
        reasons = scenarios[scenario]
        identifier = f"screening_{index:04d}"
        title = f"Screening only · {scenario}"
        uri = f"""./screening.gpkg|layername=screening|subset="scenario_id" = '{scenario.replace("'", "''")}'"""
        ET.SubElement(
            tree,
            "layer-tree-layer",
            id=identifier,
            name=title,
            source=uri,
            providerKey="ogr",
            checked="Qt::Unchecked" if index else "Qt::Checked",
            expanded="0" if index else "1",
        )
        layer = ET.SubElement(layers, "maplayer", type="vector", geometry="Point")
        add_crs(ET.SubElement(layer, "srs"))
        for key, content in (("id", identifier), ("datasource", uri), ("layername", title), ("provider", "ogr")):
            ET.SubElement(layer, key).text = content
        renderer = ET.SubElement(layer, "renderer-v2", type="categorizedSymbol", attr="reason")
        categories = ET.SubElement(renderer, "categories")
        symbols = ET.SubElement(renderer, "symbols")
        for number, key in enumerate(sorted(reasons)):
            label, color = _LEGEND[key]
            ET.SubElement(categories, "category", value=key, label=label, symbol=str(number), render="true")
            symbol = ET.SubElement(symbols, "symbol", type="marker", name=str(number), alpha="1")
            marker = ET.SubElement(symbol, "layer", {"class": "SimpleMarker", "enabled": "1"})
            options = ET.SubElement(marker, "Option", type="Map")
            for name, value in (
                ("color", color),
                ("name", "circle"),
                ("size", "3.4"),
                ("outline_color", "48,53,58,255"),
            ):
                ET.SubElement(options, "Option", type="QString", name=name, value=value)
    ET.indent(project)
    ET.ElementTree(project).write(path, encoding="utf-8", xml_declaration=True)


def _write_outputs(
    folder: Path,
    rows: tuple[ScreeningRow, ...],
    points: dict[str, bytes],
    bounds: tuple[float, float, float, float],
    provenance: dict[str, object],
) -> None:
    names = [field.name for field in fields(ScreeningRow)]
    records = [asdict(row) for row in rows]
    with (folder / "screening.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=names)
        writer.writeheader()
        for record in records:
            writer.writerow({key: spreadsheet_text(value) for key, value in record.items()})
    columns = [
        np.array(
            [record[name] for record in records],
            dtype={
                "duration_s": np.int64,
                "area_km2": np.float64,
                "overlap_fraction": np.float64,
                "coverage_fraction": np.float64,
            }.get(name, object),
        )
        for name in names
    ]
    write(
        folder / "screening.gpkg",
        np.array([points[row.site_id] for row in rows], dtype=object),
        columns,
        names,
        layer="screening",
        driver="GPKG",
        geometry_type="Point",
        crs=AREA_CRS.to_wkt(),
    )
    _project(folder / "screening.qgs", rows, bounds)
    (folder / "screening.json").write_text(json.dumps(provenance, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def write_screening_map(
    destination: Path,
    registries: RegistrySet,
    sites: tuple[ScreeningSite, ...],
    *,
    crs: str,
    area_km2: float,
    footprint: Footprint,
    durations_s: tuple[int, ...],
    season: Season,
    methods: tuple[Method, ...] = tuple(Method),
) -> tuple[ScreeningRow, ...]:
    """Write an offline map bundle to a new directory, using one verified national rule set.

    All coordinates must be valid, including unsampled sites. These are named
    observations, without any inference between points. Same inputs produce
    the same sorted records independent of input order and batch partition.
    """
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(destination)
    if not sites or len({site.site_id for site in sites}) != len(sites):
        raise ValueError("Provide at least one site with unique site IDs")
    if type(season) is not Season or not methods or any(type(method) is not Method for method in methods):
        raise ValueError("Supply explicit season and known methods")
    if not durations_s or any(type(d) is not int or not 0 < d < 2**63 for d in durations_s):
        raise ValueError("Supply positive integer durations in seconds")
    if len(set(methods)) != len(methods) or len(set(durations_s)) != len(durations_s):
        raise ValueError("Duplicate methods or durations")
    if footprint not in (Footprint.POINT_SAMPLE, Footprint.CIRCLE):
        raise ValueError("Screening requires an explicit point sample or circle")
    ordered = sorted(sites, key=lambda site: site.site_id)
    rules = load_australian_rules(registries, durations_s=durations_s)
    points: dict[str, bytes] = {}
    xs: list[float] = []
    ys: list[float] = []
    rows: list[ScreeningRow] = []
    decisions: dict[str, tuple[ApplicabilityDecision, ...]] = {}
    for site in ordered:
        request = PointAreaCatchment(site.x, site.y, crs, area_km2, footprint=footprint)
        catchment = resolve_point_area(request)
        point = catchment.sample_point
        if point is None:
            raise ValueError("Missing screening coordinate")
        points[site.site_id] = point.wkb
        xs.append(point.x)
        ys.append(point.y)
        if site.sampled:
            decisions[site.site_id] = evaluate_candidates(catchment, methods, (season,), durations_s, rules.rules)
    # Reuse the scenario keys alone for unsampled sites. They have no evaluated fields.
    # For a completely unsampled tile get the same keys without any geographic evaluation.
    template = (
        next(iter(decisions.values()))
        if decisions
        else evaluate_candidates(
            resolve_catchment(ManualCatchment(area_km2)), methods, (season,), durations_s, rules.rules
        )
    )
    period = season.kind.value if season.month is None else f"month-{season.month:02d}"
    for site in ordered:
        for decision in decisions.get(site.site_id, template):
            zone = decision.zone_id or ""
            scenario = (
                f"{decision.method.value} {zone or '-'} / {period} / {decision.duration_s}s / "
                f"{float(area_km2)} km2 / {footprint.value}"
            )
            rows.append(
                ScreeningRow(
                    site.site_id,
                    scenario,
                    decision.method.value,
                    zone,
                    period,
                    decision.duration_s,
                    area_km2,
                    footprint.value,
                    decision.applicability.value if site.sampled else "not_assessed",
                    decision.zone_availability.value if site.sampled else "not_assessed",
                    decision.reason if site.sampled else "unsampled",
                    decision.overlap_fraction if site.sampled else None,
                    decision.coverage_fraction if site.sampled else None,
                )
            )
    result = tuple(sorted(rows, key=lambda row: (row.site_id, row.scenario_id)))
    margin = max(1000.0, 0.07 * max(max(xs) - min(xs), max(ys) - min(ys)))
    bounds = min(xs) - margin, min(ys) - margin, max(xs) + margin, max(ys) + margin
    provenance: dict[str, object] = {
        "purpose": "screening_only",
        "input_crs": crs,
        "output_crs": "EPSG:9473",
        "sampling": "named_points_xy",
        "sites": [asdict(site) for site in ordered],
        "area_km2": area_km2,
        "footprint": footprint.value,
        "season": period,
        "durations_s": sorted(durations_s),
        "methods": sorted(methods),
        "qualification": rules.qualification_reference,
        "resources": [asdict(resource) for resource in rules.resources],
    }
    with tempfile.TemporaryDirectory(dir=destination.parent) as temp:
        folder = Path(temp) / "map"
        folder.mkdir()
        _write_outputs(folder, result, points, bounds, provenance)
        folder.rename(destination)
    return result
