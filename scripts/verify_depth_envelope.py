"""Replay installed depth/envelope cases using owner-supplied, digest-pinned fixtures."""

import argparse
import json
import os
import platform
import sys
from dataclasses import asdict, replace
from hashlib import file_digest, sha256
from importlib import import_module
from importlib.metadata import version
from math import isclose, log
from pathlib import Path
from typing import TypedDict, cast

from pmp_toolkit.core.models import DepthEstimate, SeasonKind
from pmp_toolkit.data.contract import TrustedIndex
from pmp_toolkit.data.installer import install_pack
from pmp_toolkit.data.registry import PackReference, RegistrySet
from pmp_toolkit.methods.gsdm.dda import load_dda
from pmp_toolkit.methods.gtsmr import (
    AreaInterpolation,
    CatchmentFactors,
    PreliminaryResult,
    TableKind,
    calculate_from_registry,
    calculate_with_manual_factors,
    load_table,
    lookup_raw,
    round_preliminary,
)
from pmp_toolkit.rainfall.envelope import EnvelopeResult, TwelveHourPolicy, fit_duration_envelope, review_envelope

HOUR = 3600
TWELVE = 12 * HOUR
RTOL = 1e-12
ATOL = 1e-10


class Profile(TypedDict):
    index: str
    index_sha256: str
    archive: str


class Factors(TypedDict):
    epw_mm: float
    displayed_maf: float
    daf: float
    taf: float


class GridControl(TypedDict):
    centre_count: int
    native_mean: float
    tiff_sha256: str


class PublishedRow(TypedDict):
    hours: int
    raw_mm: float
    adjusted_display_mm: float
    preliminary_mm: float
    final_mm: float


class Case(TypedDict):
    name: str
    table: str
    area_km2: float
    wkt: str
    crs: str
    reference: str
    eligibility: str
    grid_controls: dict[str, GridControl]
    factors: Factors
    long_rows: list[PublishedRow]
    gsdm_anchors: list[tuple[int, float]]
    published_12h_mm: float


class FitReferences(TypedDict):
    case_reference: str
    eligibility_reference: str


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def read_pinned(path: Path, expected_sha256: str) -> object:
    data = path.read_bytes()
    if sha256(data).hexdigest() != expected_sha256:
        raise ValueError(f"Input hash mismatch for {path.name}")
    return json.loads(data)


def offline(event: str, _args: tuple[object, ...]) -> None:
    if event.startswith("socket.") and event != "socket.gethostname":
        raise RuntimeError(f"Offline replay refused {event}")


def open_profiles(pins_path: Path, profiles: list[Profile], data_root: Path) -> RegistrySet:
    trusted = tuple(TrustedIndex(pins_path.parent / p["index"], p["index_sha256"]) for p in profiles)
    selection: list[PackReference] = []
    for index, profile in zip(trusted, profiles, strict=True):
        _, info = index.read()
        install_pack(index, pins_path.parent / profile["archive"], data_root)
        selection.append(PackReference(info["pack_version"], info["profile"], info["manifest_sha256"]))
    return RegistrySet.open_selected(data_root, trusted, requested=tuple(selection))


def knots(fit: EnvelopeResult) -> dict[int, tuple[float, float]]:
    result: dict[int, tuple[float, float]] = {}
    for depth, rounded in zip(fit.depths, fit.rounded_candidate_mm, strict=True):
        assert depth.candidate_mm is not None
        result[depth.duration_s] = depth.candidate_mm, rounded
    return result


def estimate_12h(fit: EnvelopeResult, automatic: EnvelopeResult, published: float, has_short: bool) -> object:
    points = list(knots(fit).items())
    if has_short:
        upper = next(i for i, (t, _) in enumerate(points) if t == 24 * HOUR)
        points = points[upper - 1 : upper + 1]
    else:
        points = points[:2]
    (t1, (d1, _)), (t2, (d2, _)) = points
    assert t1 < t2 and 0 < d1 <= d2
    log_weight = log(TWELVE / t1) / log(t2 / t1)
    linear = knots(automatic)[TWELVE][0]
    assert isclose(linear, d1 + (d2 - d1) * (TWELVE - t1) / (t2 - t1), rel_tol=RTOL, abs_tol=ATOL)
    methods = {
        "linear_duration": linear,
        "semilog_duration": d1 + (d2 - d1) * log_weight,
        "local_power_law": d1 * (d2 / d1) ** log_weight,
    }
    return {
        "anchors": ((t1, d1), (t2, d2)),
        "mode": "interpolation" if has_short else "backward extrapolation",
        "published_mm": published,
        "methods": {
            name: {
                "depth_mm": mm,
                "rounded_mm": round_preliminary(mm) if mm >= 0 else None,
                "rounded_residual_mm": round_preliminary(mm) - published if mm >= 0 else None,
                "within_monotone_bounds": (d1 <= mm <= d2) if has_short else (0 <= mm <= d1),
            }
            for name, mm in methods.items()
        },
    }


def replay_route(case: Case, preliminary: PreliminaryResult) -> object:
    reference = case["reference"]
    published = case["long_rows"]
    short = tuple(DepthEstimate(hour * HOUR, preliminary_rounded_mm=mm) for hour, mm in case["gsdm_anchors"])
    final = {hour * HOUR: mm for hour, mm in case["gsdm_anchors"]}
    final.update({row["hours"] * HOUR: row["final_mm"] for row in published})
    final[TWELVE] = case["published_12h_mm"]
    kwargs: FitReferences = {"case_reference": reference, "eligibility_reference": case["eligibility"]}
    long = preliminary.depths
    fit = fit_duration_envelope(short, long, **kwargs)
    supplied = fit_duration_envelope(
        short,
        long,
        **kwargs,
        twelve_hour_policy=TwelveHourPolicy.PROVIDED,
        twelve_hour_reference=reference,
        twelve_hour_depth_mm=final[TWELVE],
    )
    automatic = fit_duration_envelope(
        short,
        long,
        **kwargs,
        twelve_hour_policy=TwelveHourPolicy.INTERPOLATE if short else TwelveHourPolicy.EXTRAPOLATE,
        twelve_hour_reference=f"{reference}. Diagnostic candidate evaluated against the published reading.",
    )
    values = knots(fit)
    supplied_values = knots(supplied)
    auto_values = knots(automatic)
    assert TWELVE not in values and supplied_values.pop(TWELVE)[0] == final[TWELVE]
    auto_values.pop(TWELVE)
    assert values == supplied_values == auto_values
    for row in short:
        assert values[row.duration_s][0] == row.preliminary_rounded_mm
    prior = [row.preliminary_rounded_mm for row in (*short[-1:], long[0])]
    assert all(mm is not None for mm in prior)
    assert values[24 * HOUR][0] == max(mm for mm in prior if mm is not None)
    sequence = [mm for mm, _ in values.values()]
    assert all(a <= b for a, b in zip(sequence, sequence[1:]))
    long_times = [row.duration_s for row in long]
    slopes = [(values[b][0] - values[a][0]) / (b - a) for a, b in zip(long_times, long_times[1:])]
    assert all(b <= a + ATOL for a, b in zip(slopes, slopes[1:]))
    diagnostics = review_envelope(supplied, final)
    factors = preliminary.factors
    rows: list[dict[str, object]] = []
    for chart, lookup, row in zip(published, preliminary.lookups, long, strict=True):
        assert lookup.duration_s == row.duration_s == chart["hours"] * HOUR
        assert lookup.interpolation is AreaInterpolation.LOG_AREA
        low, high = lookup.lower.depth_mm, lookup.upper.depth_mm
        assert low is not None and high is not None
        left, right = lookup.lower.area_km2, lookup.upper.area_km2
        assert left < case["area_km2"] < right
        interpolated = low + (high - low) * log(case["area_km2"] / left) / log(right / left)
        assert isclose(lookup.depth_mm, interpolated, rel_tol=RTOL, abs_tol=ATOL)
        adjusted = interpolated * factors.epw_mm / factors.standard_epw_mm * factors.daf * factors.taf
        assert row.adjusted_mm is not None and isclose(row.adjusted_mm, adjusted, rel_tol=RTOL, abs_tol=ATOL)
        candidate, rounded = values[row.duration_s]
        assert row.preliminary_rounded_mm is not None and candidate >= row.preliminary_rounded_mm
        assert row.preliminary_rounded_mm == round_preliminary(row.adjusted_mm)
        assert rounded == round_preliminary(candidate) or abs(candidate % 10 - 5) < ATOL
        rows.append(
            dict(
                duration_h=chart["hours"],
                published=chart,
                raw_mm=lookup.depth_mm,
                raw_residual_mm=lookup.depth_mm - chart["raw_mm"],
                adjusted_mm=row.adjusted_mm,
                adjusted_residual_vs_display_mm=row.adjusted_mm - chart["adjusted_display_mm"],
                preliminary_mm=row.preliminary_rounded_mm,
                preliminary_residual_mm=row.preliminary_rounded_mm - chart["preliminary_mm"],
                candidate_mm=candidate,
                candidate_rounded_mm=rounded,
                final_residual_mm=rounded - chart["final_mm"],
            )
        )
    return {
        "factors": dict(epw_mm=factors.epw_mm, maf=factors.maf, daf=factors.daf, taf=factors.taf),
        "gsdm_anchors": [
            dict(duration_s=t, published_mm=final[t], candidate_mm=values[t][0])
            for t in (row.duration_s for row in short)
        ],
        "long_rows": rows,
        "review_diagnostics": [asdict(item) for item in diagnostics],
        "fit_diagnostics": [asdict(item) for item in fit.diagnostics],
        "twelve_hour": estimate_12h(fit, automatic, final[TWELVE], bool(short)),
    }


def replay_case(registries: RegistrySet, case: Case) -> object:
    kind = TableKind(case["table"])
    season = SeasonKind.WINTER if kind is TableKind.SWWA_WINTER else SeasonKind.ANNUAL
    table, reference = load_table(registries, kind)
    durations = tuple(row["hours"] * HOUR for row in case["long_rows"])
    try:
        lookup_raw(replace(table, interpolation=AreaInterpolation.EXACT_ONLY), case["area_km2"], durations[0])
    except ValueError:
        pass
    else:
        raise AssertionError("Expected the historical exact-only control to refuse the off-node area")
    p = case["factors"]
    factors = CatchmentFactors(
        p["epw_mm"],
        season,
        p["daf"],
        p["taf"],
        case["reference"],
        case["reference"],
        case["reference"],
        "Published worksheet factors for diagnostic comparison",
    )
    manual = calculate_with_manual_factors(registries, kind, case["area_km2"], factors, durations_s=durations)
    native = calculate_from_registry(
        registries,
        kind,
        case["area_km2"],
        wkt=case["wkt"],
        crs=case["crs"],
        durations_s=durations,
    )
    grids = case["grid_controls"]
    assert {mean.resource.resource_id for mean in native.grid_means} == grids.keys()
    for mean in native.grid_means:
        control = grids[mean.resource.resource_id]
        assert mean.centre_count == control["centre_count"] == mean.valid_count
        assert isclose(mean.mean, control["native_mean"], rel_tol=RTOL, abs_tol=ATOL)
        assert mean.resource.sha256 == control["tiff_sha256"]
    return {
        "table": asdict(reference),
        "historical_off_node_refused": True,
        "worksheet_factors": replay_route(case, manual.preliminary),
        "native_factors": replay_route(case, native.preliminary),
        "published_factors": p,
        "grid_means": [asdict(mean) for mean in native.grid_means],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pins", type=Path, help="JSON object with profiles carrying index, index_sha256 and archive")
    parser.add_argument("pins_sha256")
    parser.add_argument("cases", type=Path, help="Owner-local JSON array with the fields specified by Case")
    parser.add_argument("cases_sha256")
    parser.add_argument("data_root", type=Path, help="Local installation destination")
    parser.add_argument("output", type=Path, help="New owner-local JSON report")
    args = parser.parse_args()
    if not __debug__:
        parser.error("Run without Python optimization to retain verification assertions.")
    os.environ.update(PROJ_NETWORK="OFF", GDAL_PAM_ENABLED="NO")
    sys.addaudithook(offline)
    pins = cast(dict[str, list[Profile]], read_pinned(args.pins, args.pins_sha256))
    cases = cast(list[Case], read_pinned(args.cases, args.cases_sha256))
    if not cases or len({case["name"] for case in cases}) != len(cases):
        parser.error("Supply a nonempty fixture with unique case names.")
    registries = open_profiles(args.pins, pins["profiles"], args.data_root)
    dda = load_dda(registries.resolve("gsdm.dda"))
    report = {
        "python": platform.python_version(),
        "toolkit_version": version("pmp-toolkit"),
        "rasterio": version("rasterio"),
        "gdal": str(getattr(import_module("rasterio"), "__gdal_version__")),
        "cases_sha256": args.cases_sha256,
        "pins_sha256": args.pins_sha256,
        "verifier_sha256": digest(Path(__file__)),
        "packs": [asdict(pack) for pack in registries.packs],
        "dda": asdict(dda.reference),
        "tables": {kind.value: asdict(load_table(registries, kind)[1]) for kind in TableKind},
        "cases": {case["name"]: replay_case(registries, case) for case in cases},
    }
    with args.output.open("x", encoding="utf-8") as output:
        json.dump(report, output, indent=2, allow_nan=False)
        output.write("\n")


if __name__ == "__main__":
    main()
