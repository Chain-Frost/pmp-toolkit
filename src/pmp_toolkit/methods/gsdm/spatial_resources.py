"""Prepared Figure 6 and Table 2 resource decoders; no source values bundled."""

# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false, reportUnknownArgumentType=false
# pyright: reportUnknownVariableType=false
from dataclasses import dataclass, replace
from typing import cast

from shapely.geometry import Polygon

from pmp_toolkit.core.models import RawDepth, ResourceReference
from pmp_toolkit.data.contract import PackError
from pmp_toolkit.data.registry import Registry

from .dda import DURATIONS_MIN, GsdmError, finite_number, positive_number, validate_duration
from .spatial import (
    PARAMETRIC_SCHEMA_ID,
    TABLE2_RESOURCE_ID,
    TABLE2_SCHEMA_ID,
    TEMPLATE_RESOURCE_ID,
    TEMPLATE_SCHEMA_ID,
    EllipseParameters,
    SpatialTemplate,
    Table2Depths,
    Table2Row,
    TemplateEllipse,
)


def _object(value: object, keys: set[str]) -> dict[str, object]:
    if not isinstance(value, dict):
        raise PackError("Expected spatial resource object")
    fields = cast(dict[object, object], value)
    if fields.keys() != keys:
        raise PackError("Unexpected or missing spatial resource fields")
    return cast(dict[str, object], fields)


def _array(value: object, minimum: int, maximum: int) -> list[object]:
    if not isinstance(value, list):
        raise PackError("Expected spatial resource array")
    items = cast(list[object], value)
    if not minimum <= len(items) <= maximum:
        raise PackError("Invalid spatial resource array length")
    return items


def _text(value: object) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > 4096:
        raise PackError("Spatial resource text must be nonblank and bounded")
    return value


def _coordinate(value: object) -> tuple[float, float]:
    x, y = _array(value, 2, 2)
    return finite_number(x, "local x"), finite_number(y, "local y")


def decode_template(value: object) -> SpatialTemplate:
    """Decode digitised GSDM contour polygons.

    Parameters
    ----------
    value : object
        Parsed JSON-compatible resource payload.

    Returns
    -------
    SpatialTemplate
        Closed nested contours in local metres relative to the template anchor.
    """
    fields = _object(value, {"schema", "coordinate_units", "anchor_evidence", "contours"})
    if fields["schema"] != TEMPLATE_SCHEMA_ID or fields["coordinate_units"] != "m":
        raise PackError("Incorrect template schema or coordinate units")
    contours: list[TemplateEllipse] = []
    try:
        for item in _array(fields["contours"], 1, 64):
            row = _object(item, {"ellipse_id", "nominal_area_km2", "coordinates"})
            coords = tuple(_coordinate(point) for point in _array(row["coordinates"], 4, 10001))
            if coords[0] != coords[-1]:
                raise PackError("Template coordinates must explicitly close")
            nominal = row["nominal_area_km2"]
            contours.append(
                TemplateEllipse(
                    _text(row["ellipse_id"]),
                    Polygon(coords),
                    None if nominal is None else positive_number(nominal, "nominal area"),
                )
            )
        nominal_areas = tuple(item.nominal_area_km2 for item in contours)
        areas = tuple(area for area in nominal_areas if area is not None)
        if any(left >= right for left, right in zip(areas, areas[1:])):
            raise PackError("Template nominal areas must strictly increase")
        return SpatialTemplate(tuple(contours), _text(fields["anchor_evidence"]))
    except ValueError as exc:
        raise PackError(f"Invalid spatial template: {exc}") from exc


def decode_parametric_template(value: object) -> SpatialTemplate:
    """Decode fitted GSDM ellipse parameters.

    Parameters
    ----------
    value : object
        Parsed JSON-compatible resource payload.

    Returns
    -------
    SpatialTemplate
        Nested contours preserving fitted axis proportions. Contours with a
        nominal area are scaled to that area. Others retain their fitted axes.
    """
    fields = _object(value, {"schema", "coordinate_units", "anchor_evidence", "contours"})
    if fields["schema"] != PARAMETRIC_SCHEMA_ID or fields["coordinate_units"] != "m":
        raise PackError("Incorrect parametric template schema or coordinate units")
    contours: list[TemplateEllipse] = []
    try:
        for item in _array(fields["contours"], 1, 64):
            row = _object(
                item,
                {
                    "ellipse_id",
                    "nominal_area_km2",
                    "center_x_m",
                    "center_y_m",
                    "fitted_semi_major_m",
                    "fitted_semi_minor_m",
                    "major_axis_deg",
                },
            )
            parameters = EllipseParameters(
                finite_number(row["center_x_m"], "centre x"),
                finite_number(row["center_y_m"], "centre y"),
                positive_number(row["fitted_semi_major_m"], "fitted semi-major"),
                positive_number(row["fitted_semi_minor_m"], "fitted semi-minor"),
                finite_number(row["major_axis_deg"], "major axis angle"),
            )
            nominal = row["nominal_area_km2"]
            contours.append(
                TemplateEllipse.from_parameters(
                    _text(row["ellipse_id"]),
                    parameters,
                    None if nominal is None else positive_number(nominal, "nominal area"),
                )
            )
        areas = tuple(item.target_area_km2 for item in contours)
        known = tuple(area for area in areas if area is not None)
        if any(left >= right for left, right in zip(known, known[1:])):
            raise PackError("Calibrated ellipse areas must strictly increase")
        return SpatialTemplate(tuple(contours), _text(fields["anchor_evidence"]))
    except ValueError as exc:
        raise PackError(f"Invalid parametric spatial template: {exc}") from exc


@dataclass(frozen=True, slots=True)
class PrintedEllipseDepth:
    """Retain the printed smooth and rough mean depths in millimetres for one contour."""

    ellipse_id: str
    smooth_mm: float
    rough_mm: float


@dataclass(frozen=True, slots=True)
class PrintedDuration:
    """Group the printed contour depths for a duration in minutes."""

    duration_minutes: int
    rows: tuple[PrintedEllipseDepth, ...]


@dataclass(frozen=True, slots=True)
class Table2Catalog:
    """Preserve both printed terrain columns, even at short durations."""

    durations: tuple[PrintedDuration, ...]
    resource: ResourceReference | None = None

    def select(self, duration_s: int) -> Table2Depths:
        """Select a native duration in seconds and derive its runtime terrain components."""
        validate_duration(duration_s)
        for duration in self.durations:
            if duration.duration_minutes * 60 != duration_s:
                continue
            rows: list[Table2Row] = []
            for item in duration.rows:
                if duration_s <= 3600:
                    if item.smooth_mm != item.rough_mm:
                        raise GsdmError("Unequal short-duration printed Table 2 terrain depths require review")
                    components = (RawDepth("combined", item.smooth_mm),)
                else:
                    components = (RawDepth("smooth", item.smooth_mm), RawDepth("rough", item.rough_mm))
                rows.append(Table2Row(item.ellipse_id, components))
            return Table2Depths(duration_s, tuple(rows), "Prepared Table 2; exact duration", self.resource)
        raise GsdmError("Table 2 requires a native duration; no interpolation policy is admitted")


def decode_table2(value: object) -> Table2Catalog:
    """Decode native-duration GSDM Table 2 mean depths.

    Parameters
    ----------
    value : object
        Parsed JSON-compatible resource payload.

    Returns
    -------
    Table2Catalog
        Both printed terrain depths in mm for each of eight categories.
    """
    fields = _object(value, {"schema", "durations"})
    if fields["schema"] != TABLE2_SCHEMA_ID:
        raise PackError("Incorrect Table 2 schema")
    durations: list[PrintedDuration] = []
    expected_ids: tuple[str, ...] | None = None
    try:
        for item in _array(fields["durations"], len(DURATIONS_MIN), len(DURATIONS_MIN)):
            group = _object(item, {"duration_minutes", "rows"})
            minutes = group["duration_minutes"]
            if type(minutes) is not int or minutes not in DURATIONS_MIN:
                raise PackError("Unexpected Table 2 duration node")
            rows: list[PrintedEllipseDepth] = []
            for row in _array(group["rows"], 8, 8):
                entry = _object(row, {"ellipse_id", "smooth_mm", "rough_mm"})
                rows.append(
                    PrintedEllipseDepth(
                        _text(entry["ellipse_id"]),
                        positive_number(entry["smooth_mm"], "smooth depth"),
                        positive_number(entry["rough_mm"], "rough depth"),
                    )
                )
            ids = tuple(row.ellipse_id for row in rows)
            if len(set(ids)) != len(ids) or (expected_ids is not None and ids != expected_ids):
                raise PackError("Table 2 ellipse identifiers must be unique and consistently ordered")
            expected_ids = ids
            durations.append(PrintedDuration(minutes, tuple(rows)))
        if tuple(group.duration_minutes for group in durations) != DURATIONS_MIN:
            raise PackError("Table 2 duration axis must exactly match the ordered native durations")
        return Table2Catalog(tuple(durations))
    except ValueError as exc:
        raise PackError(f"Invalid Table 2: {exc}") from exc


@dataclass(frozen=True, slots=True)
class LoadedSpatialResources:
    """Bundle the verified storm contours, Table 2 catalogue and distribution status."""

    template: SpatialTemplate
    table2: Table2Catalog
    distribution: str


def load_spatial_resources(registry: Registry) -> LoadedSpatialResources:
    """Load pinned GSDM Figure 6 and Table 2 resources.

    Parameters
    ----------
    registry : Registry
        Selected registry containing the verified resource.

    Returns
    -------
    LoadedSpatialResources
        Verified template and depth catalogue with matching contour membership.
    """
    if registry.metadata(TEMPLATE_RESOURCE_ID)["units"] != "m":
        raise PackError("Spatial template must declare metre coordinates")
    if registry.metadata(TABLE2_RESOURCE_ID)["units"] != "mm":
        raise PackError("Table 2 must declare mm")
    schema = registry.metadata(TEMPLATE_RESOURCE_ID)["schema"]
    if schema == PARAMETRIC_SCHEMA_ID:
        template = registry.json_lookup(TEMPLATE_RESOURCE_ID, PARAMETRIC_SCHEMA_ID, decode_parametric_template)
    else:
        template = registry.json_lookup(TEMPLATE_RESOURCE_ID, TEMPLATE_SCHEMA_ID, decode_template)
    catalogue = registry.json_lookup(TABLE2_RESOURCE_ID, TABLE2_SCHEMA_ID, decode_table2)
    table_contours = template.ellipses[:8]
    if tuple(row.ellipse_id for row in catalogue.durations[0].rows) != tuple(
        item.identifier for item in table_contours
    ):
        raise PackError("Table 2 categories do not match the first eight ordered template contours")
    if any(item.nominal_area_km2 is None for item in table_contours):
        raise PackError("Contours with Table 2 categories require printed nominal areas")
    return LoadedSpatialResources(
        replace(template, resource=registry.reference(TEMPLATE_RESOURCE_ID)),
        replace(catalogue, resource=registry.reference(TABLE2_RESOURCE_ID)),
        registry.distribution,
    )
