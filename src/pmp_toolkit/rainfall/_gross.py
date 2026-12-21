"""Shared gross rainfall validation and volume arithmetic."""

from math import fsum, isclose, isfinite


def require_tuple(value: object) -> None:
    if not isinstance(value, tuple):
        raise ValueError("Expected an immutable tuple")


def require_identity(value: object) -> None:
    if not isinstance(value, str) or not value.strip() or value != value.strip() or any(c in value for c in "\r\n\0"):
        raise ValueError("Expected a nonblank, single-line identity without surrounding whitespace")


def nonnegative(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("Expected a finite nonnegative number")
    try:
        result = float(value)
    except OverflowError as exc:
        raise ValueError("Expected a finite nonnegative number") from exc
    if not isfinite(result) or result < 0:
        raise ValueError("Expected a finite nonnegative number")
    return result


def rainfall_sum(values: tuple[float, ...]) -> float:
    try:
        return nonnegative(fsum(values))
    except OverflowError as exc:
        raise ValueError("Rainfall total is not representable") from exc


def volume_m3(area_km2: float, depth_mm: float) -> float:
    # 1 km² × 1 mm = 1,000 m³.
    result = nonnegative(area_km2 * depth_mm * 1000)
    if area_km2 > 0 and depth_mm > 0 and result == 0:
        raise ValueError("Rainfall volume underflow")
    return result


def closes(actual: float, expected: float) -> bool:
    return isclose(actual, expected, rel_tol=1e-12, abs_tol=0)
