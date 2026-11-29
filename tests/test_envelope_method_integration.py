"""Exercise the merged GTSMR engine's common depth output with the envelope."""

from dataclasses import replace

from pmp_toolkit.core.models import SeasonKind
from pmp_toolkit.methods.gtsmr import (
    AreaInterpolation,
    AreaSample,
    CatchmentFactors,
    DepthAreaCurve,
    DepthAreaTable,
    TableKind,
    calculate_preliminary,
    standard_durations,
)
from pmp_toolkit.rainfall.envelope import TwelveHourPolicy, fit_duration_envelope


def test_gtsmr_preliminary_depths_feed_envelope_without_loss_of_stages() -> None:
    kind = TableKind.COASTAL_ANNUAL
    raw_depths = (400, 440, 600, 640, 680, 700)
    curves = tuple(
        DepthAreaCurve(duration, (AreaSample(1, depth), AreaSample(100, depth / 2)))
        for duration, depth in zip(standard_durations(kind), raw_depths, strict=True)
    )
    table = DepthAreaTable(kind, AreaInterpolation.EXACT_ONLY, "invented", curves)
    factors = CatchmentFactors(60, SeasonKind.ANNUAL, 1, 1, "invented-epw", "invented-daf", "invented-taf", "test")
    preliminary = calculate_preliminary(table, 1, factors)
    envelope = fit_duration_envelope(
        (),
        preliminary.depths,
        case_reference="synthetic GTSMR annual case",
        eligibility_reference="synthetic no-GSDM case",
        twelve_hour_policy=TwelveHourPolicy.PROVIDED,
        twelve_hour_reference="invented curve reading",
        twelve_hour_depth_mm=120,
    )

    assert envelope.rounded_candidate_mm == (120, 200, 250, 300, 320, 340, 350)
    assert tuple(replace(row, candidate_mm=None) for row in envelope.depths[1:]) == preliminary.depths
    assert all(row.adopted_mm is None for row in envelope.depths)
