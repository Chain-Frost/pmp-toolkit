"""Select verified historical GSAM pre-burst increments for a declared gross burst."""

from __future__ import annotations

import json
import re
from dataclasses import asdict
from typing import TYPE_CHECKING, Literal, cast

from pmp_toolkit.core.models import Method, SeasonKind
from pmp_toolkit.data.contract import IncompatibleResource
from pmp_toolkit.data.registry import RegistrySet
from pmp_toolkit.rainfall._gross import nonnegative
from pmp_toolkit.rainfall.complete_storm import HRS6_START_HOURS, CompleteStorm, compose_hrs6_storm
from pmp_toolkit.rainfall.model_exports import GrossStorm
from pmp_toolkit.rainfall.temporal import gsam_standard_area

if TYPE_CHECKING:
    from pmp_toolkit.rainfall.storm import StormRequest

_SCHEMA = "gsam.preburst-v1"
_PROFILE = "bom-gsam-preburst"
_IDS = {f"gsam.preburst.{zone}.{hours}h" for zone, durations in HRS6_START_HOURS.items() for hours in durations}


def _record(value: object, keys: str) -> dict[str, object]:
    if not isinstance(value, dict) or value.keys() != set(keys.split()):
        raise IncompatibleResource("Unexpected GSAM pre-burst fields")
    return cast(dict[str, object], value)


def _hundredths(value: object) -> int:
    if not isinstance(value, str) or not re.fullmatch(r"(0|[1-9][0-9]?)\.[0-9]{2}", value):
        raise IncompatibleResource("Expected fixed-point percentage points with two decimals")
    return int(value.replace(".", ""))


def _decode(
    value: object, zone: str, hours: int, workbook_sha256: str, locator: str
) -> tuple[tuple[tuple[int, float], ...], float, list[int]]:
    data = _record(value, "zone burst_duration_s workbook_sha256 sheet intervals")
    raw = data["intervals"]
    start = HRS6_START_HOURS[zone][hours]
    region = re.fullmatch(r"Sheet1!A([1-9][0-9]{0,6}):C([1-9][0-9]{0,6})", locator)
    if (
        data["zone"] != zone
        or type(data["burst_duration_s"]) is not int
        or data["burst_duration_s"] != hours * 3600
        or data["workbook_sha256"] != workbook_sha256
        or data["sheet"] != "Sheet1"
        or region is None
        or int(region[2]) - int(region[1]) != start // 3
        or not isinstance(raw, list)
        or len(cast(list[object], raw)) != start // 3
    ):
        raise IncompatibleResource("GSAM pre-burst identity, locator or interval count mismatch")

    increments: list[tuple[int, float]] = []
    residuals: list[int] = []
    lower = upper = previous = total = 0
    for index, entry in enumerate(cast(list[object], raw)):
        row = _record(entry, "start_s width_s increment_pct cumulative_pct hours_cell increment_cell cumulative_cell")
        prior = start - 3 * index
        # The first row in the locator is the zero origin, not a rainfall interval.
        number = int(region[1]) + 1 + index
        if (
            type(row["start_s"]) is not int
            or row["start_s"] != -prior * 3600
            or type(row["width_s"]) is not int
            or row["width_s"] != 10800
            or row["hours_cell"] != f"A{number}"
            or row["increment_cell"] != f"B{number}"
            or row["cumulative_cell"] != f"C{number}"
        ):
            raise IncompatibleResource("GSAM pre-burst clock or source cell mismatch")
        inc = _hundredths(row["increment_pct"])
        stated = _hundredths(row["cumulative_pct"])
        # Feasible cumulative bounds in half-hundredths of a percentage point.
        # Intersect each running interval with the separately rounded column.
        lower = max(lower + max(0, 2 * inc - 1), 2 * stated - 1)
        upper = min(upper + 2 * inc + 1, 2 * stated + 1)
        if lower > upper or stated < previous:
            raise IncompatibleResource("Inconsistent GSAM pre-burst cumulative percentages")
        previous = stated
        total += inc
        residuals.append(total - stated)
        increments.append((prior, inc / 100))
    return tuple(increments), total / 100, residuals


def compose_gsam_storm(
    *,
    burst: GrossStorm,
    request: StormRequest,
    registries: RegistrySet,
    spatial_basis: Literal["uniform", "burst"],
) -> CompleteStorm:
    """Prepend the exact installed GSAM series without scaling or resampling the burst.

    Parameters
    ----------
    burst : GrossStorm
        Selected gross burst with its existing clock and subarea identities.
    request : StormRequest
        Event selection and eligibility evidence for the historical annual GSAM burst.
    registries : RegistrySet
        Installed profiles containing the prepared pre-burst series.
    spatial_basis : Literal['uniform', 'burst']
        Use uniform antecedent rainfall or the burst spatial distribution.

    Returns
    -------
    CompleteStorm
        Gross antecedent and burst rainfall with the original burst depths preserved.

    Notes
    -----
    The eligibility reference must cover ordinary GSAM site and regional limits,
    transition exclusion and the supplied AVM burst. A gross series alone cannot
    establish these. Only historical annual depths are supported.
    """
    from pmp_toolkit.rainfall.storm import DepthKind, StormRequest

    if (
        type(request) is not StormRequest
        or request.method is not Method.GSAM
        or request.season is not SeasonKind.ANNUAL
        or request.depth_kind is not DepthKind.HISTORICAL
        or request.zone not in ("coastal", "inland")
        or request.pattern_id != "avm"
    ):
        raise ValueError("An ordinary historical annual GSAM AVM request with an explicit zone is required")
    zone = request.zone
    duration, step = request.duration_s, request.timestep_s
    if type(duration) is not int or type(step) is not int or step <= 0:
        raise ValueError("GSAM duration and timestep must be integer seconds with a positive timestep")
    hours, remainder = divmod(duration, 3600)
    if remainder or hours not in HRS6_START_HOURS[zone]:
        raise ValueError("Unsupported HRS6 zone and GSAM burst duration")
    standard_area = gsam_standard_area(request.area_km2, request.standard_area_km2)
    if type(burst) is not GrossStorm or burst.parent_target is None:
        raise ValueError("GSAM pre-burst requires a checked parent target")
    target = burst.parent_target
    if (
        target.depth_kind != request.depth_kind.value
        or target.depth_reference != request.depth_reference
        or target.gross_depth_mm != nonnegative(request.gross_depth_mm)
        or target.area_km2 != request.area_km2
        or target.duration_seconds != duration
        or burst.time_edges_seconds != (*range(0, duration, step), duration)
    ):
        raise ValueError("GSAM burst parent or clock does not match the request")

    source_id = f"gsam.preburst.{zone}"
    resource_id = f"{source_id}.{hours}h"
    registry = registries.resolve(resource_id)
    resource = registry.metadata(resource_id)
    if (
        registry.pack.profile != _PROFILE
        or set(registry.resource_ids()) != _IDS
        or resource["version"] != "1.0.0"
        or resource["source_ids"] != [source_id]
        or resource["units"] != "percent of burst"
        or resource["interpolation"] != "none"
    ):
        raise IncompatibleResource("Incompatible GSAM pre-burst profile or resource metadata")
    source = registry.source(source_id)
    if source["original_name"] != f"pre_burst_{zone}.xls":
        raise IncompatibleResource("Unexpected GSAM pre-burst source workbook")
    increments, total, residuals = registry.json_lookup(
        resource_id, _SCHEMA, lambda value: _decode(value, zone, hours, source["sha256"], resource["locator"])
    )
    reference = json.dumps(
        {
            "resource": asdict(registry.reference(resource_id)),
            "trusted_index_sha256": registry.trusted_index_sha256,
            "distribution": registry.distribution,
            "workbook_sha256": source["sha256"],
            "locator": resource["locator"],
            "pattern_id": request.pattern_id,
            "standard_area_km2": standard_area,
            "cumulative_residuals_hundredths_pct": residuals,
        },
        separators=(",", ":"),
    )
    return compose_hrs6_storm(
        burst=burst,
        zone=zone,
        increments_percent=increments,
        total_percent=total,
        spatial_basis=spatial_basis,
        source_reference=reference,
        applicability_reference=request.eligibility_reference,
    )
