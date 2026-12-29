"""Explicit GSDM placements. No search, ranking, adoption or model response."""

from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from pyproj.exceptions import CRSError

from pmp_toolkit._publication import staged_outputs
from pmp_toolkit.gis.catchments import ResolvedCatchment
from pmp_toolkit.gsdm_reporting import write_gsdm_geopackage
from pmp_toolkit.rainfall.spatial import SubareaGrossDepth
from pmp_toolkit.reporting import report_csv

from .dda import LoadedDda
from .engine import GsdmDepth
from .spatial import (
    GsdmSpatialResult,
    Placement,
    SpatialScaling,
    SpatialTemplate,
    Table2Depths,
    aggregate_subareas,
    calculate_spatial,
)


@dataclass(frozen=True, slots=True)
class StormCentre:
    """Raw placement request, validated independently inside the comparison."""

    identifier: str
    x: float
    y: float
    crs: str
    clockwise_deg: float
    evidence: str


@dataclass(frozen=True, slots=True)
class PlacementResult:
    """Retain a placement calculation or refusal, with subarea depth differences in mm."""

    request: StormCentre
    spatial: GsdmSpatialResult | None
    subareas: tuple[SubareaGrossDepth, ...]
    delta_mm: tuple[float | None, ...]
    refusal: str | None

    @property
    def layer_file(self) -> str | None:
        """Return the published GeoPackage filename for a successful placement."""
        if self.spatial is None:
            return None
        return f"placement-{sha256(self.request.identifier.encode()).hexdigest()}.gpkg"


@dataclass(frozen=True, slots=True)
class PlacementComparison:
    """First row is the reference. A refused reference leaves all deltas undefined."""

    rows: tuple[PlacementResult, ...]

    def csv(self) -> str:
        """Serialize the comparison rows with signed depth differences in millimetres."""
        headers = (
            "id",
            "reference",
            "x",
            "y",
            "crs",
            "clockwise_deg",
            "geopackage",
            "outer_ellipse",
            "area_km2",
            "raw_volume_mm_km2",
            "normalisation_factor",
            "gross_mm",
            "subarea",
            "subarea_mm",
            "delta_mm",
            "refusal",
        )
        records: list[tuple[str | float | None, ...]] = []
        for row in self.rows:
            req, result = row.request, row.spatial
            identity = (
                req.identifier,
                self.rows[0].request.identifier,
                req.x,
                req.y,
                req.crs,
                req.clockwise_deg,
                row.layer_file,
            )
            if result is None:
                records.append((*identity, *([None] * 8), row.refusal))
                continue
            outer = result.fit.outer_index
            if outer is None:
                raise ValueError("Accepted placement requires an enclosing contour")
            for child, delta in zip(row.subareas, row.delta_mm, strict=True):
                records.append(
                    (
                        *identity,
                        result.template.ellipses[outer].identifier,
                        result.area_km2,
                        result.raw_volume_mm_km2,
                        result.normalisation_factor,
                        result.gross_depth_mm,
                        child.identifier,
                        child.gross_depth_mm,
                        delta,
                        None,
                    )
                )
        return report_csv(headers, records)

    def write(self, directory: Path) -> None:
        """Publish one comparison and ID-keyed GeoPackages. IDs never form paths."""
        table = directory / "placements.csv"
        layers = {directory / row.layer_file: row for row in self.rows if row.layer_file is not None}
        with staged_outputs(table, *layers) as paths:
            paths[table].write_text(self.csv(), encoding="utf-8", newline="")
            for path, row in layers.items():
                if row.spatial is not None:
                    write_gsdm_geopackage(row.spatial, paths[path], event_reference=row.request.identifier)


def compare_placements(
    parent: ResolvedCatchment,
    template: SpatialTemplate,
    reference: StormCentre,
    candidates: tuple[StormCentre, ...],
    estimate: GsdmDepth,
    dda: LoadedDda,
    table2: Table2Depths,
    children: tuple[tuple[str, ResolvedCatchment], ...],
    *,
    scaling: SpatialScaling = SpatialScaling(),
) -> PlacementComparison:
    """Compare alternative GSDM placements against a reference.

    Parameters
    ----------
    parent : ResolvedCatchment
        Resolved catchment with its original polygon and CRS.
    template : SpatialTemplate
        Nested GSDM storm contours in local metres.
    reference : StormCentre
        Reference anchor with a unique identifier and explicit CRS.
    candidates : tuple of StormCentre
        Alternative anchors and clockwise rotations in degrees.
    estimate : GsdmDepth
        Bound non-screening estimate for the requested duration.
    dda : LoadedDda
        Verified depth-duration-area table used by the estimate.
    table2 : Table2Depths
        Initial ellipse mean depths in millimetres for the estimate duration.
    children : tuple of (str, ResolvedCatchment)
        Identified subarea polygons forming a complete parent partition.
    scaling : SpatialScaling, optional
        Evidenced normalisation target and climate factor, if supplied.

    Returns
    -------
    PlacementComparison
        Reference and candidate rows, including refused rows and signed subarea depth differences.

    Notes
    -----
    Hold all other inputs fixed. Subarea differences are undefined when
    the reference is refused.
    """
    requests = (reference, *candidates)
    ids = [item.identifier for item in requests]
    if any(type(key) is not str or not key.strip() or key != key.strip() for key in ids) or len(set(ids)) != len(ids):
        raise ValueError("Unique, nonblank placement IDs without surrounding whitespace required")
    if not children:
        raise ValueError("A subarea partition is required")
    baseline: dict[str, float] = {}
    rows: list[PlacementResult] = []
    for req in requests:
        try:
            if type(req.crs) is not str or not req.crs.strip():
                raise ValueError("Explicit placement CRS required")
            location = Placement(req.x, req.y, req.clockwise_deg, req.evidence, req.crs)
            spatial = calculate_spatial(parent, template, location, estimate, dda, table2, scaling=scaling)
            if (
                rows
                and (base := rows[0].spatial) is not None
                and (spatial.fit.frame_crs_wkt != base.fit.frame_crs_wkt or spatial.estimate != base.estimate)
            ):
                raise ValueError("Placement changes the reference calculation frame or depth basis")
            depths = aggregate_subareas(spatial, children)
        except (ValueError, CRSError) as exc:
            rows.append(PlacementResult(req, None, (), (), str(exc)))
            continue
        if req is reference:
            baseline = {item.identifier: item.gross_depth_mm for item in depths}
        changes = tuple(child.gross_depth_mm - baseline[child.identifier] if baseline else None for child in depths)
        rows.append(PlacementResult(req, spatial, depths, changes, None))
    return PlacementComparison(tuple(rows))
