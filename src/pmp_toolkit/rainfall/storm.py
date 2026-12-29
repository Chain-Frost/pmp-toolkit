"""Select one installed temporal pattern and distribute an explicitly chosen depth."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from importlib.metadata import version
from typing import Self

from pmp_toolkit.core.models import (
    Method,
    PackReference,
    ReviewStatus,
    SeasonKind,
)
from pmp_toolkit.core.units import Quantity
from pmp_toolkit.core.validation import require_instance, require_text
from pmp_toolkit.data.registry import RegistrySet
from pmp_toolkit.rainfall import temporal


class DepthKind(StrEnum):
    """Identify the upstream gross depth basis selected for storm generation."""

    HISTORICAL = "historical"
    SCENARIO = "scenario"


@dataclass(frozen=True, slots=True)
class StormRequest:
    """An explicitly chosen gross depth; no climate or adoption inference."""

    method: Method
    season: SeasonKind
    area_km2: float
    duration_s: int
    timestep_s: int
    gross_depth_mm: float
    pattern_id: str
    depth_kind: DepthKind
    depth_reference: str
    eligibility_reference: str
    zone: str | None = None
    standard_area_km2: float | None = None

    @classmethod
    def from_quantities(
        cls,
        *,
        method: Method,
        season: SeasonKind,
        area: Quantity,
        duration: Quantity,
        timestep: Quantity,
        gross_depth: Quantity,
        pattern_id: str,
        depth_kind: DepthKind,
        depth_reference: str,
        eligibility_reference: str,
        zone: str | None = None,
        standard_area: Quantity | None = None,
    ) -> Self:
        """Create a request with explicit units for each physical input."""
        require_instance(area, Quantity, "area")
        require_instance(duration, Quantity, "duration")
        require_instance(timestep, Quantity, "timestep")
        require_instance(gross_depth, Quantity, "gross_depth")
        if standard_area is not None:
            require_instance(standard_area, Quantity, "standard_area")
        return cls(
            method=method,
            season=season,
            area_km2=area.as_value("km2", kind="area"),
            duration_s=duration.seconds(),
            timestep_s=timestep.seconds(),
            gross_depth_mm=gross_depth.as_value("mm", kind="rainfall_depth"),
            pattern_id=pattern_id,
            depth_kind=depth_kind,
            depth_reference=depth_reference,
            eligibility_reference=eligibility_reference,
            zone=zone,
            standard_area_km2=None if standard_area is None else standard_area.as_value("km2", kind="area"),
        )

    def __post_init__(self) -> None:
        if type(self.method) is not Method or type(self.season) is not SeasonKind:
            raise ValueError("Explicit method and season required")
        if type(self.depth_kind) is not DepthKind:
            raise ValueError("Explicit historical or scenario depth kind required")
        require_text(self.depth_reference, "Gross-depth reference")
        require_text(self.eligibility_reference, "Eligibility reference")


@dataclass(frozen=True, slots=True)
class StormRun:
    """Retain the explicit storm request and its generated gross rainfall series."""

    request: StormRequest
    packs: tuple[PackReference, ...]
    toolkit_version: str
    series: temporal.RainfallSeries
    review: ReviewStatus = ReviewStatus.REVIEW_REQUIRED


def generate_storm(request: StormRequest, registries: RegistrySet) -> StormRun:
    """Load an exact installed pattern and distribute the supplied gross depth once."""
    if request.method is Method.GSDM:
        if request.zone is not None or request.season is not SeasonKind.ANNUAL:
            raise ValueError("Initial GSDM storm replay supports annual cases without a zone")
    elif request.method is Method.GTSMR:
        if request.zone is None:
            raise ValueError("GTSMR requires an explicit zone")
    elif request.method is Method.GSAM:
        if (
            request.zone is None
            or request.season is not SeasonKind.ANNUAL
            or request.depth_kind is not DepthKind.HISTORICAL
        ):
            raise ValueError("GSAM design storms require an explicit zone and historical annual depth")
    else:
        raise ValueError("No temporal workflow for this method")
    # The gross depth is supplied independently of the preliminary depth tables.
    # Only the selected temporal catalogue determines available GTSMR seasons.
    resource_id = next(
        (identifier for identifier, case in temporal.RESOURCE_IDS.items() if case == (request.method, request.zone)),
        None,
    )
    if resource_id is None:
        raise ValueError("Unsupported temporal method/zone")
    selection = temporal.load_pattern(
        registries.resolve(resource_id),
        resource_id,
        duration_seconds=request.duration_s,
        catchment_area_km2=request.area_km2,
        pattern_id=request.pattern_id,
        season=request.season,
        standard_area_km2=request.standard_area_km2,
    )
    series = temporal.rainfall_series(selection, request.gross_depth_mm, request.timestep_s)
    return StormRun(request, registries.packs, version("pmp-toolkit"), series)
