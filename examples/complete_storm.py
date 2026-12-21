"""Run an offline synthetic gross rainfall example with pmp-toolkit[models]."""

from pmp_toolkit.rainfall.complete_storm import compose_complete_storm
from pmp_toolkit.rainfall.model_exports import (
    GrossStorm,
    ParentGrossTarget,
    SubareaRainfall,
    render_rorb_stm,
    render_tuflow_csv,
)


def main() -> None:
    """Join two independently specified 30-minute components over 2 km²."""
    preburst = GrossStorm(
        "demo",
        "historical",
        "synthetic-antecedent",
        (0, 900, 1800),
        (SubareaRainfall("A", 2.0, 5.0, (2.0, 3.0)),),
        parent_target=ParentGrossTarget("demo", "historical", "synthetic-antecedent", 1800, 2.0, 5.0),
    )
    burst = GrossStorm(
        "demo",
        "historical",
        "synthetic-burst",
        (0, 900, 1800),
        (SubareaRainfall("A", 2.0, 40.0, (30.0, 10.0)),),
        parent_target=ParentGrossTarget("demo", "historical", "synthetic-burst", 1800, 2.0, 40.0),
    )
    event = compose_complete_storm(
        preburst=preburst,
        burst=burst,
        dry_gap_seconds=900,
        applicability_reference="Synthetic software control only",
    )
    storm = event.gross_storm
    print(f"Burst starts at {event.burst_start_seconds} s")
    print(f"Complete storm: {storm.mean_depth_mm:g} mm, {storm.total_volume_m3:g} m³")
    print(storm.to_csv())
    # Both writers use the same five gross rainfall intervals. No model is run.
    stm = render_rorb_stm(storm, ("A",), 5, title="Synthetic complete storm")
    boundary = render_tuflow_csv(storm, (("A", "Rain_A"),))
    print(stm.payload.decode("ascii"))
    print(boundary.to_csv())


if __name__ == "__main__":
    main()
