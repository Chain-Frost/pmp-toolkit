"""Immutable assessment contracts; no GIS I/O or scientific calculation."""

from dataclasses import dataclass, field
from enum import StrEnum
from re import fullmatch
from typing import Literal, Self

from pmp_toolkit.core.units import Quantity
from pmp_toolkit.core.validation import require_instance as _instance
from pmp_toolkit.core.validation import require_items as _items
from pmp_toolkit.core.validation import require_number as _number
from pmp_toolkit.core.validation import require_positive_int as _positive_int


class Method(StrEnum):
    """Rainfall estimation method requested for a case."""

    GSDM = "gsdm"
    GTSMR = "gtsmr"
    GSAM = "gsam"
    WCTAS = "wctas"


_OVERRIDE_UNITS: dict[Method, dict[str, str]] = {
    Method.GSDM: {
        "maximum_duration_s": "s",
        "eaf": "dimensionless",
        "mean_elevation_m": "m",
        "smooth_fraction": "dimensionless",
        "rough_fraction": "dimensionless",
        "maf": "dimensionless",
        "epw_mm": "mm",
    },
    Method.GTSMR: {"epw_mm": "mm", "daf": "dimensionless", "taf": "dimensionless"},
    Method.GSAM: {"summer_epw_mm": "mm", "autumn_epw_mm": "mm", "taf": "dimensionless"},
}
_OVERRIDE_KINDS = {
    "mean_elevation_m": "elevation",
    "smooth_fraction": "terrain_fraction",
    "rough_fraction": "terrain_fraction",
    "epw_mm": "epw",
    "summer_epw_mm": "epw",
    "autumn_epw_mm": "epw",
}


def manual_override_units(method: Method) -> dict[str, str]:
    """Return canonical units for all supported overrides of a method."""
    return _OVERRIDE_UNITS.get(method, {}).copy()


class SeasonKind(StrEnum):
    """Temporal scope of a rainfall case."""

    ANNUAL = "annual"
    SUMMER = "summer"
    WINTER = "winter"
    MONTHLY = "monthly"


class Applicability(StrEnum):
    """Outcome of checking the catchment against the method domain."""

    APPLICABLE = "applicable"
    NOT_APPLICABLE = "not_applicable"
    UNCERTAIN = "uncertain"
    NOT_ASSESSED = "not_assessed"


class Availability(StrEnum):
    """Resource status independent of geographical applicability."""

    READY = "ready"
    NOT_REQUIRED = "not_required"
    MISSING = "missing"
    INCOMPATIBLE = "incompatible"
    NOT_ADMITTED = "not_admitted"
    NOT_ASSESSED = "not_assessed"


class CalculationStatus(StrEnum):
    """Computational outcome for a method case."""

    NOT_RUN = "not_run"
    BLOCKED = "blocked"
    COMPUTED = "computed"
    PARTIAL = "partial"
    FAILED = "failed"


class ReviewStatus(StrEnum):
    """Engineering review state recorded separately from calculation success."""

    NOT_REVIEWED = "not_reviewed"
    REVIEW_REQUIRED = "review_required"
    REVIEWED = "reviewed"
    ADOPTED = "adopted"


class Severity(StrEnum):
    """Importance of a diagnostic in the assessment trace."""

    INFO = "info"
    WARNING = "warning"
    ERROR = "error"


class CoordinateRole(StrEnum):
    """Interpretation of the supplied catchment coordinate."""

    REPRESENTATIVE = "representative"
    CENTROID = "centroid"


class Footprint(StrEnum):
    """Geometry used for point-and-area screening."""

    POINT_SAMPLE = "point_sample"
    CIRCLE = "circle"
    ELLIPSE = "ellipse"


def _text(value: object, name: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a nonblank string")


def _unique_texts(values: tuple[str, ...], name: str) -> None:
    _items(values, str, name)
    for value in values:
        _text(value, name)
    if len(set(values)) != len(values):
        raise ValueError(f"{name} must not contain duplicates")


def _hash(value: str, name: str) -> None:
    _text(value, name)
    if fullmatch(r"[0-9a-f]{64}", value) is None:
        raise ValueError(f"{name} must be a lowercase SHA-256 hexadecimal digest")


@dataclass(frozen=True, slots=True)
class Season:
    """Annual, seasonal or monthly selection with a month for monthly cases."""

    kind: SeasonKind
    month: int | None = None

    def __post_init__(self) -> None:
        _instance(self.kind, SeasonKind, "season")
        if self.kind is SeasonKind.MONTHLY:
            _positive_int(self.month, "month")
            if self.month is None or self.month > 12:
                raise ValueError("month must be in 1..12")
        elif self.month is not None:
            raise ValueError("month is only valid for monthly seasons")


@dataclass(frozen=True, slots=True)
class VectorCatchment:
    """A user-supplied vector source; layer/feature resolution belongs to WP03."""

    path: str
    layer: str | None = None
    id_field: str | None = None
    feature_ids: tuple[str, ...] = ()
    kind: Literal["vector"] = field(default="vector", init=False)

    def __post_init__(self) -> None:
        _text(self.path, "path")
        if self.layer is not None:
            _text(self.layer, "layer")
        if self.id_field is not None:
            _text(self.id_field, "id_field")
        _unique_texts(self.feature_ids, "feature_ids")
        if self.feature_ids and self.id_field is None:
            raise ValueError("feature_ids require an id_field")


@dataclass(frozen=True, slots=True)
class GeometryCatchment:
    """WKT geometry with explicit CRS; topology is validated by WP03."""

    wkt: str
    crs: str
    kind: Literal["geometry"] = field(default="geometry", init=False)

    def __post_init__(self) -> None:
        _text(self.wkt, "wkt")
        _text(self.crs, "crs")


@dataclass(frozen=True, slots=True)
class PointAreaCatchment:
    """Screening input; never represents a surveyed catchment boundary."""

    x: float
    y: float
    crs: str
    area_km2: float
    role: CoordinateRole = CoordinateRole.REPRESENTATIVE
    footprint: Footprint = Footprint.POINT_SAMPLE
    aspect_ratio: float | None = None
    orientation_deg: float | None = None
    kind: Literal["point_area"] = field(default="point_area", init=False)

    @classmethod
    def from_quantity(
        cls,
        x: float,
        y: float,
        crs: str,
        area: Quantity,
        *,
        role: CoordinateRole = CoordinateRole.REPRESENTATIVE,
        footprint: Footprint = Footprint.POINT_SAMPLE,
        aspect_ratio: float | None = None,
        orientation_deg: float | None = None,
    ) -> Self:
        """Construct a screening input from an explicitly unit-tagged area."""
        _instance(area, Quantity, "area")
        return cls(x, y, crs, area.as_value("km2", kind="area"), role, footprint, aspect_ratio, orientation_deg)

    def __post_init__(self) -> None:
        _number(self.x, "x")
        _number(self.y, "y")
        _text(self.crs, "crs")
        _number(self.area_km2, "area_km2", nonnegative=True)
        _instance(self.role, CoordinateRole, "role")
        _instance(self.footprint, Footprint, "footprint")
        if self.area_km2 == 0 and self.footprint is not Footprint.POINT_SAMPLE:
            raise ValueError("a point estimate cannot have a polygon footprint")
        if self.footprint is Footprint.ELLIPSE:
            _number(self.aspect_ratio, "aspect_ratio")
            _number(self.orientation_deg, "orientation_deg")
            if self.aspect_ratio is None or self.aspect_ratio < 1:
                raise ValueError("ellipse aspect_ratio must be at least one")
            if self.orientation_deg is None or not 0 <= self.orientation_deg < 180:
                raise ValueError("ellipse orientation_deg must be in [0, 180)")
        elif self.aspect_ratio is not None or self.orientation_deg is not None:
            raise ValueError("ellipse dimensions require an ellipse footprint")


@dataclass(frozen=True, slots=True)
class ManualCatchment:
    """Catchment specified by its area in square kilometres alone."""

    area_km2: float
    kind: Literal["manual"] = field(default="manual", init=False)

    @classmethod
    def from_quantity(cls, area: Quantity) -> Self:
        """Construct a manual catchment from an explicitly unit-tagged area."""
        _instance(area, Quantity, "area")
        return cls(area.as_value("km2", kind="area"))

    def __post_init__(self) -> None:
        _number(self.area_km2, "area_km2", nonnegative=True)


CatchmentInput = VectorCatchment | GeometryCatchment | PointAreaCatchment | ManualCatchment


def _validate_catchment(value: object) -> None:
    if type(value) not in (VectorCatchment, GeometryCatchment, PointAreaCatchment, ManualCatchment):
        raise ValueError("unsupported catchment input")


@dataclass(frozen=True, slots=True)
class PackReference:
    """Identity only: does not assert installation, rights or scientific admission."""

    pack_version: str
    profile: str
    manifest_sha256: str

    def __post_init__(self) -> None:
        _text(self.pack_version, "pack_version")
        _text(self.profile, "profile")
        _hash(self.manifest_sha256, "manifest_sha256")


@dataclass(frozen=True, slots=True)
class ResourceReference:
    """Identity and provenance of a prepared resource used in a calculation."""

    pack: PackReference
    resource_id: str
    resource_version: str
    resource_schema: str
    sha256: str
    source_ids: tuple[str, ...]
    notice_paths: tuple[str, ...]

    def __post_init__(self) -> None:
        _instance(self.pack, PackReference, "pack")
        _text(self.resource_id, "resource_id")
        _text(self.resource_version, "resource_version")
        _text(self.resource_schema, "resource_schema")
        _hash(self.sha256, "resource sha256")
        _unique_texts(self.source_ids, "source_ids")
        _unique_texts(self.notice_paths, "notice_paths")
        if not self.source_ids or not self.notice_paths:
            raise ValueError("resources require source and notice references")
        object.__setattr__(self, "notice_paths", tuple(sorted(self.notice_paths)))


@dataclass(frozen=True, slots=True)
class ParameterValue:
    """Explicit value/unit and evidence locator; no method-specific inference."""

    parameter_id: str
    value: float
    unit: str
    evidence_id: str

    def __post_init__(self) -> None:
        _text(self.parameter_id, "parameter_id")
        _number(self.value, "parameter value")
        _text(self.unit, "unit")
        _text(self.evidence_id, "evidence_id")


@dataclass(frozen=True, slots=True)
class ManualOverride:
    """Explicit parameter, justification and optional method restriction."""

    parameter: ParameterValue
    reason: str
    method: Method | None = None

    @classmethod
    def from_quantity(
        cls, parameter_id: str, quantity: Quantity, evidence_id: str, reason: str, *, method: Method
    ) -> Self:
        """Normalise a supported method override to its existing parameter unit."""
        _instance(method, Method, "method")
        _text(parameter_id, "parameter_id")
        _instance(quantity, Quantity, "quantity")
        unit = _OVERRIDE_UNITS.get(method, {}).get(parameter_id)
        if unit is None:
            raise ValueError(f"Unsupported override for {method}: {parameter_id}")
        if parameter_id == "maximum_duration_s":
            value = quantity.seconds()
        else:
            value = quantity.as_value(unit, kind=_OVERRIDE_KINDS.get(parameter_id, parameter_id))
        return cls(ParameterValue(parameter_id, value, unit, evidence_id), reason, method)

    def __post_init__(self) -> None:
        _instance(self.parameter, ParameterValue, "parameter")
        _text(self.reason, "override reason")
        if self.method is not None:
            _instance(self.method, Method, "method")


@dataclass(frozen=True, slots=True)
class AssessmentRequest:
    """Catchment, method and season filters, durations in seconds and input evidence."""

    catchment: CatchmentInput
    methods: tuple[Method, ...] | None = None
    seasons: tuple[Season, ...] | None = None
    durations_s: tuple[int, ...] | None = None
    overrides: tuple[ManualOverride, ...] = ()
    packs: tuple[PackReference, ...] = ()

    @classmethod
    def from_quantities(
        cls,
        catchment: CatchmentInput,
        *,
        methods: tuple[Method, ...] | None = None,
        seasons: tuple[Season, ...] | None = None,
        durations: tuple[Quantity, ...] | None = None,
        overrides: tuple[ManualOverride, ...] = (),
        packs: tuple[PackReference, ...] = (),
    ) -> Self:
        """Normalise ordered duration quantities to exact integer seconds."""
        durations_s = None
        if durations is not None:
            _items(durations, Quantity, "durations")
            durations_s = tuple(duration.seconds() for duration in durations)
        return cls(catchment, methods, seasons, durations_s, overrides, packs)

    def __post_init__(self) -> None:
        _validate_catchment(self.catchment)
        if self.methods is not None:
            _items(self.methods, Method, "methods")
            if not self.methods or len(set(self.methods)) != len(self.methods):
                raise ValueError("methods must be nonempty and unique, or None for automatic selection")
        if self.seasons is not None:
            _items(self.seasons, Season, "seasons")
            if not self.seasons or len(set(self.seasons)) != len(self.seasons):
                raise ValueError("seasons must be nonempty and unique, or None for automatic selection")
        if self.durations_s is not None:
            _items(self.durations_s, int, "durations_s")
            for duration in self.durations_s:
                _positive_int(duration, "duration_s")
            if not self.durations_s or len(set(self.durations_s)) != len(self.durations_s):
                raise ValueError("durations_s must be nonempty and unique, or None for native durations")
        _items(self.overrides, ManualOverride, "overrides")
        keys = [(item.method, item.parameter.parameter_id) for item in self.overrides]
        if len(set(keys)) != len(keys):
            raise ValueError("duplicate manual override")
        _items(self.packs, PackReference, "packs")
        if len(set(self.packs)) != len(self.packs):
            raise ValueError("duplicate pack reference")
        if len({(pack.pack_version, pack.profile) for pack in self.packs}) != len(self.packs):
            raise ValueError("conflicting manifest hashes for the same pack version/profile")


@dataclass(frozen=True, slots=True)
class Diagnostic:
    """Classified assessment message retained for review."""

    code: str
    severity: Severity
    message: str

    def __post_init__(self) -> None:
        _text(self.code, "diagnostic code")
        _instance(self.severity, Severity, "severity")
        _text(self.message, "diagnostic message")


@dataclass(frozen=True, slots=True)
class RawDepth:
    """Unadjusted rainfall depth in millimetres for a named component."""

    component: str
    depth_mm: float

    def __post_init__(self) -> None:
        _text(self.component, "raw component")
        _number(self.depth_mm, "raw depth", nonnegative=True)


@dataclass(frozen=True, slots=True)
class DepthEstimate:
    """Depth stages in millimetres for a duration in whole seconds.

    Raw components, adjusted and rounded preliminary depths, candidate
    depth and adopted depth represent separate stages. Optional stage
    fields are None when that stage is unavailable.
    """

    duration_s: int
    raw_depths: tuple[RawDepth, ...] = ()
    adjusted_mm: float | None = None
    preliminary_rounded_mm: float | None = None
    candidate_mm: float | None = None
    adopted_mm: float | None = None

    def __post_init__(self) -> None:
        _positive_int(self.duration_s, "duration_s")
        _items(self.raw_depths, RawDepth, "raw_depths")
        names = [item.component for item in self.raw_depths]
        if len(set(names)) != len(names):
            raise ValueError("duplicate raw depth component")
        stages = (self.adjusted_mm, self.preliminary_rounded_mm, self.candidate_mm)
        if not self.raw_depths and all(value is None for value in stages):
            raise ValueError("depth estimate must contain a calculation stage")
        for value in (*stages, self.adopted_mm):
            if value is not None:
                _number(value, "depth_mm", nonnegative=True)


@dataclass(frozen=True, slots=True)
class MethodCaseResult:
    """One method, zone and season with separate calculation and review statuses."""

    case_id: str
    method: Method
    season: Season
    applicability: Applicability
    availability: Availability
    calculation: CalculationStatus
    review: ReviewStatus = ReviewStatus.NOT_REVIEWED
    zone_id: str | None = None
    parameters: tuple[ParameterValue, ...] = ()
    depths: tuple[DepthEstimate, ...] = ()
    resources: tuple[ResourceReference, ...] = ()
    diagnostics: tuple[Diagnostic, ...] = ()
    adoption_reference: str | None = None

    def __post_init__(self) -> None:
        _text(self.case_id, "case_id")
        _instance(self.method, Method, "method")
        _instance(self.season, Season, "season")
        _instance(self.applicability, Applicability, "applicability")
        _instance(self.availability, Availability, "availability")
        _instance(self.calculation, CalculationStatus, "calculation")
        _instance(self.review, ReviewStatus, "review")
        if self.zone_id is not None:
            _text(self.zone_id, "zone_id")
        _items(self.parameters, ParameterValue, "parameters")
        _items(self.depths, DepthEstimate, "depths")
        _items(self.resources, ResourceReference, "resources")
        _items(self.diagnostics, Diagnostic, "diagnostics")
        if len({value.parameter_id for value in self.parameters}) != len(self.parameters):
            raise ValueError("duplicate case parameter")
        if len({depth.duration_s for depth in self.depths}) != len(self.depths):
            raise ValueError("duplicate depth duration")
        if len(set(self.resources)) != len(self.resources):
            raise ValueError("duplicate resource reference")
        has_depths = self.calculation in (CalculationStatus.COMPUTED, CalculationStatus.PARTIAL)
        if bool(self.depths) != has_depths:
            raise ValueError("only computed or partial cases may contain depth estimates")
        if has_depths and self.applicability is not Applicability.APPLICABLE:
            raise ValueError("depth estimates require an applicable case")
        if self.calculation is CalculationStatus.COMPUTED and self.availability not in (
            Availability.READY,
            Availability.NOT_REQUIRED,
        ):
            raise ValueError("computed cases require ready or unnecessary resources")
        adopted = any(depth.adopted_mm is not None for depth in self.depths)
        if self.review is ReviewStatus.ADOPTED:
            _text(self.adoption_reference, "adoption_reference")
            if self.calculation is not CalculationStatus.COMPUTED or not adopted:
                raise ValueError("adoption requires computed depths and an explicit adopted value")
        elif adopted or self.adoption_reference is not None:
            raise ValueError("adopted values require explicit adoption")


@dataclass(frozen=True, slots=True)
class AssessmentResult:
    """Original request and case outcomes, including cases without a computed depth."""

    request: AssessmentRequest
    cases: tuple[MethodCaseResult, ...]
    toolkit_version: str
    diagnostics: tuple[Diagnostic, ...] = ()

    def __post_init__(self) -> None:
        _instance(self.request, AssessmentRequest, "request")
        _items(self.cases, MethodCaseResult, "cases")
        _text(self.toolkit_version, "toolkit_version")
        _items(self.diagnostics, Diagnostic, "diagnostics")
        if len({case.case_id for case in self.cases}) != len(self.cases):
            raise ValueError("duplicate case_id")
        if len({(case.method, case.zone_id, case.season) for case in self.cases}) != len(self.cases):
            raise ValueError("duplicate method/zone/season case")
        self._validate_selections()
        resolved = {resource.pack for case in self.cases for resource in case.resources}
        if len({(pack.pack_version, pack.profile) for pack in resolved}) != len(resolved):
            raise ValueError("conflicting manifest hashes for the same resolved pack version/profile")
        if self.request.packs and not resolved.issubset(self.request.packs):
            raise ValueError("case resource does not match requested packs")
        resources: dict[tuple[PackReference, str], ResourceReference] = {}
        for case in self.cases:
            for resource in case.resources:
                key = (resource.pack, resource.resource_id)
                if resources.setdefault(key, resource) != resource:
                    raise ValueError("conflicting references to the same manifest resource")

    def _validate_selections(self) -> None:
        methods = self.request.methods
        seasons = self.request.seasons
        if methods is not None and {case.method for case in self.cases} != set(methods):
            raise ValueError("result cases must cover exactly the requested methods")
        if seasons is not None and any(case.season not in seasons for case in self.cases):
            raise ValueError("result contains an unrequested season")
        if methods is not None and seasons is not None:
            requested = {(method, season) for method in methods for season in seasons}
            if {(case.method, case.season) for case in self.cases} != requested:
                raise ValueError("result cases must cover every requested method/season pair")
        if self.request.durations_s is not None:
            requested_durations = set(self.request.durations_s)
            for case in self.cases:
                durations = {depth.duration_s for depth in case.depths}
                if not durations <= requested_durations:
                    raise ValueError("result contains an unrequested depth duration")
                if case.calculation is CalculationStatus.COMPUTED and durations != requested_durations:
                    raise ValueError("computed cases must cover every requested duration")
