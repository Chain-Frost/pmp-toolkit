"""Shared gross spatial-depth receipt for polygonal subareas and clipped grid cells."""

from dataclasses import dataclass
from math import isfinite
from typing import Self

from pmp_toolkit.core.units import Quantity
from pmp_toolkit.core.validation import require_instance


def _finite_number(value: object) -> bool:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        return isfinite(value)
    except OverflowError:
        return False


@dataclass(frozen=True, slots=True)
class SubareaGrossDepth:
    """Physical volume in mm km² before this spatial receipt's optional scaling.

    The method parent supplies the historical or scenario identity. A method
    receiving an already climate-adjusted depth must use climate_factor=1.
    """

    identifier: str
    geometry_sha256: str
    area_km2: float
    raw_volume_mm_km2: float
    normalisation_factor: float = 1.0
    climate_factor: float = 1.0

    @classmethod
    def from_quantities(
        cls,
        *,
        identifier: str,
        geometry_sha256: str,
        area: Quantity,
        raw_volume: Quantity,
        normalisation_factor: float = 1.0,
        climate_factor: float = 1.0,
    ) -> Self:
        """Create a receipt from physical area and volume before spatial scaling."""
        require_instance(area, Quantity, "area")
        require_instance(raw_volume, Quantity, "raw_volume")
        return cls(
            identifier=identifier,
            geometry_sha256=geometry_sha256,
            area_km2=area.as_value("km2", kind="area"),
            raw_volume_mm_km2=raw_volume.as_value("mm km²", kind="volume"),
            normalisation_factor=normalisation_factor,
            climate_factor=climate_factor,
        )

    def __post_init__(self) -> None:
        if not self.identifier.strip() or not self.geometry_sha256:
            raise ValueError("subarea requires an identifier and geometry identity")
        values = (self.area_km2, self.raw_volume_mm_km2, self.normalisation_factor, self.climate_factor)
        if not all(_finite_number(value) for value in values):
            raise ValueError("subarea values must be finite")
        if self.area_km2 <= 0 or self.raw_volume_mm_km2 < 0:
            raise ValueError("subarea requires positive area and nonnegative volume")
        if self.normalisation_factor < 0 or self.climate_factor <= 0:
            raise ValueError("invalid spatial scaling factor")
        if not all(isfinite(value) for value in (self.raw_depth_mm, self.normalised_depth_mm, self.gross_depth_mm)):
            raise ValueError("subarea depths exceed finite range")
        if not isfinite(self.gross_volume_mm_km2) or not isfinite(self.normalised_volume_mm_km2):
            raise ValueError("subarea volumes exceed finite range")

    @property
    def raw_depth_mm(self) -> float:
        """Return raw subarea gross depth in millimetres before optional normalisation."""
        return self.raw_volume_mm_km2 / self.area_km2

    @property
    def normalised_volume_mm_km2(self) -> float:
        """Return the spatially scaled volume in millimetre square kilometres."""
        return self.raw_volume_mm_km2 * self.normalisation_factor

    @property
    def normalised_depth_mm(self) -> float:
        """Return the spatially scaled depth in millimetres."""
        return self.normalised_volume_mm_km2 / self.area_km2

    @property
    def gross_volume_mm_km2(self) -> float:
        """Return the gross volume in millimetre square kilometres after climate scaling."""
        return self.normalised_volume_mm_km2 * self.climate_factor

    @property
    def gross_depth_mm(self) -> float:
        """Return the final gross subarea depth in millimetres."""
        return self.gross_volume_mm_km2 / self.area_km2
