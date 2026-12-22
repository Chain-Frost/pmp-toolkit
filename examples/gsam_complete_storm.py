"""Offline GSAM demonstration with installed resources and hypothetical depths."""

from argparse import ArgumentParser
from pathlib import Path

from pmp_toolkit.core.models import Method, SeasonKind
from pmp_toolkit.data.contract import TrustedIndex
from pmp_toolkit.data.registry import Registry, RegistrySet
from pmp_toolkit.rainfall.design import generate_design_storm
from pmp_toolkit.rainfall.model_exports import ParentGrossTarget, render_rorb_stm, render_tuflow_csv
from pmp_toolkit.workflow import DepthKind, StormRequest


def installed(root: str, index: str, digest: str) -> RegistrySet:
    return RegistrySet((Registry(Path(root), TrustedIndex(Path(index), digest)),))


def main() -> None:
    parser = ArgumentParser(description=__doc__)
    for name in ("burst", "preburst"):
        parser.add_argument(f"--{name}", nargs=3, required=True, metavar=("ROOT", "INDEX", "SHA256"))
    args = parser.parse_args()
    hour = 3600
    request = StormRequest(
        method=Method.GSAM,
        season=SeasonKind.ANNUAL,
        area_km2=100,
        duration_s=24 * hour,
        timestep_s=3 * hour,
        gross_depth_mm=600,
        pattern_id="avm",
        depth_kind=DepthKind.HISTORICAL,
        depth_reference="Hypothetical 24 h burst",
        eligibility_reference="Assumed ordinary Coastal site for testing",
        zone="coastal",
    )
    result = generate_design_storm(
        request,
        installed(*args.burst),
        event_id="A",
        mode="complete_storm",
        preburst_registries=installed(*args.preburst),
        spatial_basis="uniform",
        limits=tuple(
            ParentGrossTarget("A", "historical", f"Hypothetical {h} h limit", h * hour, 100, mm)
            for h, mm in ((36, 650), (48, 680))
        ),
        basis_reference="Synthetic same-area comparison for software testing only",
    )
    assessment = result.consistency
    assert assessment is not None
    for name, component in (
        ("Pre-burst", assessment.storm.preburst),
        ("Burst", result.burst),
        ("Complete", assessment.storm.gross_storm),
    ):
        print(name, component.mean_depth_mm, "mm", component.total_volume_m3, "m³")
    for check in assessment.checks:
        print(check.duration_seconds / hour, "h", check.peak.depth_mm, "mm", check.status)
    gross = result.for_export()
    print(
        render_rorb_stm(
            gross, ("A",), len(gross.time_edges_seconds) - 1, title="Synthetic GSAM example"
        ).payload.decode("ascii")
    )
    print(render_tuflow_csv(gross, (("A", "Rain_A"),)).to_csv())


if __name__ == "__main__":
    main()
