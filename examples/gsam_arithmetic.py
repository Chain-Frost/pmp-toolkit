"""Prepare a constructed GSAM request and optionally evaluate it with installed data."""

from argparse import ArgumentParser
from pathlib import Path

from pmp_toolkit.core.codec import request_to_json
from pmp_toolkit.core.models import (
    AssessmentRequest,
    CalculationStatus,
    ManualCatchment,
    ManualOverride,
    Method,
    ParameterValue,
    Season,
    SeasonKind,
)
from pmp_toolkit.data.config import read_project_config
from pmp_toolkit.methods.gsam import AreaInterpolation
from pmp_toolkit.workflow import CandidateOptions, FactorRoute, calculate_candidate


def main() -> int:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="New assessment request JSON")
    parser.add_argument("--config", type=Path, help="Evaluate the typed candidate with this project config")
    args = parser.parse_args()

    request = AssessmentRequest(
        ManualCatchment(436),
        methods=(Method.GSAM,),
        seasons=(Season(SeasonKind.ANNUAL),),
        durations_s=(86400,),
        overrides=tuple(
            ManualOverride(ParameterValue(name, value, unit, "Constructed unit-factor control"), "Example only")
            for name, value, unit in (
                ("summer_epw_mm", 80.80, "mm"),
                ("autumn_epw_mm", 71.00, "mm"),
                ("taf", 1.0, "dimensionless"),
            )
        ),
    )
    with args.output.open("x", encoding="utf-8") as stream:
        stream.write(request_to_json(request))
    if args.config is None:
        return 0

    registries = read_project_config(args.config).open_registries()
    candidate = calculate_candidate(
        request,
        registries,
        CandidateOptions(
            FactorRoute.MANUAL,
            "Published Test B worksheet area; example only",
            zone="inland",
            gsam_eligibility_reference=(
                "BoM Oct 2006 GSAM guide Table 1.1 and Test B inland Victoria 436 km2 annual 24 h; "
                "area-only arithmetic control, not site eligibility"
            ),
            gsam_interpolation=AreaInterpolation.LOG_AREA,
        ),
    )
    for depth in candidate.depths:
        print(depth.duration_s, depth.adjusted_mm, depth.preliminary_rounded_mm, depth.adopted_mm)
    print(candidate.applicability.value, candidate.calculation.value, candidate.review.value, candidate.diagnostics)
    return 0 if candidate.calculation is CalculationStatus.COMPUTED else 8


if __name__ == "__main__":
    raise SystemExit(main())
