"""Compare complete gross rainfall with independent longer-duration PMP limits (BoM HRS6 §4.6)."""

from bisect import bisect_left, bisect_right
from dataclasses import dataclass, field
from heapq import merge
from itertools import pairwise
from math import fsum
from typing import Literal

from pmp_toolkit.methods.gsam import WORKSHEET_DURATIONS_S
from pmp_toolkit.rainfall._gross import closes, nonnegative, require_identity, require_tuple
from pmp_toolkit.rainfall.complete_storm import CompleteStorm
from pmp_toolkit.rainfall.model_exports import GrossStorm, ParentGrossTarget


@dataclass(frozen=True, slots=True)
class RainfallWindow:
    """Observed areal gross rainfall on the original storm clock."""

    start_seconds: int
    end_seconds: int
    depth_mm: float


@dataclass(frozen=True, slots=True)
class DurationCheck:
    """The burst-ending window and the most severe rolling window on the supplied record."""

    duration_seconds: int
    limit: ParentGrossTarget | None
    ending: RainfallWindow
    peak: RainfallWindow
    status: Literal["below_limit", "exceeded", "at_limit", "missing_limit", "incomplete_window"]

    @property
    def fully_observed(self) -> bool:
        """Return whether both check windows are fully covered by the supplied record."""
        return self.peak.end_seconds - self.peak.start_seconds == self.duration_seconds

    @property
    def margin_mm(self) -> float | None:
        """Positive headroom for the observed peak. A partial window gives only an upper bound."""
        return None if self.limit is None else self.limit.gross_depth_mm - self.peak.depth_mm


class _Windows:
    """Integrate uniform intensity within each original interval, without changing the storm."""

    def __init__(self, gross: GrossStorm) -> None:
        self.edges = gross.time_edges_seconds
        self.area = gross.total_area_km2
        # Pairwise range sums avoid subtracting two large cumulative totals
        # for a small late window. Each query visits O(log n) disjoint spans.
        volumes = gross.interval_volumes_m3
        self.n = len(volumes)
        self.tree = [0.0] * self.n + list(volumes)
        for i in range(self.n - 1, 0, -1):
            self.tree[i] = self.tree[2 * i] + self.tree[2 * i + 1]

    def _partial(self, index: int, seconds: int) -> float:
        volume = self.tree[self.n + index]
        result = volume * (seconds / (self.edges[index + 1] - self.edges[index]))
        if volume > 0 and result == 0:
            raise ValueError("Partial window volume underflow")
        return result

    def _window(self, start: int, end: int) -> RainfallWindow:
        i = bisect_right(self.edges, start) - 1
        j = bisect_left(self.edges, end) - 1
        if i == j:
            volume = self._partial(i, end - start)
        else:
            parts = [self._partial(i, self.edges[i + 1] - start), self._partial(j, end - self.edges[j])]
            left, right = self.n + i + 1, self.n + j
            while left < right:
                if left % 2:
                    parts.append(self.tree[left])
                    left += 1
                if right % 2:
                    right -= 1
                    parts.append(self.tree[right])
                left //= 2
                right //= 2
            volume = fsum(parts)
        depth = nonnegative(volume / 1000 / self.area)
        if volume > 0 and depth == 0:
            raise ValueError("Window depth underflow")
        return RainfallWindow(start, end, depth)

    def check(self, duration: int, limit: ParentGrossTarget | None) -> DurationCheck:
        total = self.edges[-1]
        ending = self._window(max(0, total - duration), total)
        peak = ending
        if duration < total:
            # A sliding integral is linear until either endpoint crosses a source edge.
            # Include both sets of breakpoints and keep the earliest maximum on ties.
            starts = merge(self.edges, (edge - duration for edge in self.edges))
            for start in starts:
                if start < 0:
                    continue
                if start >= total - duration:
                    break
                window = self._window(start, start + duration)
                if window.depth_mm > peak.depth_mm or (window.depth_mm == peak.depth_mm and start < peak.start_seconds):
                    peak = window
        if limit is None:
            return DurationCheck(duration, None, ending, peak, "missing_limit")
        if peak.depth_mm > limit.gross_depth_mm:
            return DurationCheck(duration, limit, ending, peak, "exceeded")
        if closes(peak.depth_mm, limit.gross_depth_mm):
            return DurationCheck(duration, limit, ending, peak, "at_limit")
        if duration > total:
            return DurationCheck(duration, limit, ending, peak, "incomplete_window")
        return DurationCheck(duration, limit, ending, peak, "below_limit")


@dataclass(frozen=True, slots=True, kw_only=True)
class StormConsistency:
    """Numerical checks only. The caller establishes compatible PMP evidence and duration scope."""

    storm: CompleteStorm
    limits: tuple[ParentGrossTarget, ...]
    required_durations_seconds: tuple[int, ...]
    basis_reference: str
    checks: tuple[DurationCheck, ...] = field(init=False)
    declining_durations_seconds: tuple[int, ...] = field(init=False)
    equal_depth_durations_seconds: tuple[int, ...] = field(init=False)

    def __post_init__(self) -> None:
        require_identity(self.basis_reference)
        require_tuple(self.required_durations_seconds)
        require_tuple(self.limits)
        if type(self.storm) is not CompleteStorm or self.storm.burst.parent_target is None:
            raise ValueError("A complete storm with a verified burst target is required")
        burst = self.storm.burst.parent_target
        required = self.required_durations_seconds
        if burst.gross_depth_mm <= 0:
            raise ValueError("A positive PMP burst is required")
        if any(type(d) is not int or d <= burst.duration_seconds for d in required) or len(set(required)) != len(
            required
        ):
            raise ValueError("Required durations must be unique integer seconds longer than the burst")
        # Derive the mandatory scope from the complete event on every replay,
        # including when the caller reports a StormConsistency directly.
        if self.storm.preburst_method == "hrs6":
            end = self.storm.gross_storm.time_edges_seconds[-1]
            required += tuple(
                d for d in WORKSHEET_DURATIONS_S if burst.duration_seconds < d <= end and d not in required
            )
            required = tuple(sorted(required))
            object.__setattr__(self, "required_durations_seconds", required)
        by_duration: dict[int, ParentGrossTarget] = {}
        for target in self.limits:
            if type(target) is not ParentGrossTarget or target.gross_depth_mm <= 0:
                raise ValueError("A positive, separately evidenced parent PMP is required")
            if (target.event_id, target.depth_kind, target.area_km2) != (
                burst.event_id,
                burst.depth_kind,
                burst.area_km2,
            ):
                raise ValueError("PMP limits must match burst event, depth kind and parent area")
            duration = target.duration_seconds
            if duration <= burst.duration_seconds or duration in by_duration:
                raise ValueError("PMP limits must have unique durations longer than the burst")
            by_duration[duration] = target
        durations = sorted(set(required).union(by_duration))
        profile = (burst, *(by_duration[d] for d in sorted(by_duration)))
        declines = tuple(b.duration_seconds for a, b in pairwise(profile) if b.gross_depth_mm < a.gross_depth_mm)
        ties = tuple(b.duration_seconds for a, b in pairwise(profile) if b.gross_depth_mm == a.gross_depth_mm)
        object.__setattr__(self, "declining_durations_seconds", declines)
        object.__setattr__(self, "equal_depth_durations_seconds", ties)
        windows = _Windows(self.storm.gross_storm)
        object.__setattr__(self, "checks", tuple(windows.check(d, by_duration.get(d)) for d in durations))

    @property
    def passed(self) -> bool:
        """Return whether every applicable check meets the supplied depth limit."""
        return (
            bool(self.checks)
            and not self.declining_durations_seconds
            and not self.equal_depth_durations_seconds
            and all(c.status == "below_limit" for c in self.checks)
        )

    def require_pass(self) -> GrossStorm:
        """Return the unchanged gross rainfall only after all requested and supplied checks pass."""
        if not self.passed:
            reasons = [f"{c.duration_seconds}s {c.status}" for c in self.checks if c.status != "below_limit"]
            reasons.extend(f"{d}s declining PMP" for d in self.declining_durations_seconds)
            reasons.extend(f"{d}s equal PMP" for d in self.equal_depth_durations_seconds)
            detail = ", ".join(reasons) or "no durations checked"
            raise ValueError(f"Longer-duration PMP consistency not established: {detail}")
        return self.storm.gross_storm


def check_storm_consistency(
    storm: CompleteStorm,
    *,
    limits: tuple[ParentGrossTarget, ...],
    required_durations_seconds: tuple[int, ...],
    basis_reference: str,
) -> StormConsistency:
    """Check a complete storm against independent longer-duration PMP depths.

    Parameters
    ----------
    storm : CompleteStorm
        Antecedent rainfall and burst with a common gross rainfall clock.
    limits : tuple of ParentGrossTarget
        Independently selected longer-duration gross depths in millimetres on
        the same physical areal basis as the burst.
    required_durations_seconds : tuple of int
        Unique durations in whole seconds, strictly longer than the burst.
    basis_reference : str
        Evidence that all limits and the storm share the applicable basis.

    Returns
    -------
    StormConsistency
        Duration-specific results including missing limits and incomplete windows.

    Notes
    -----
    Integrate rainfall at uniform intensity within each original interval.
    Compare the burst-ending and peak rolling windows without resampling the storm.
    """
    return StormConsistency(
        storm=storm,
        limits=limits,
        required_durations_seconds=required_durations_seconds,
        basis_reference=basis_reference,
    )
