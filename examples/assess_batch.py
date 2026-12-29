"""Assess independent polygon features using a pinned project and the supplied synthetic inputs."""

from argparse import ArgumentParser
from pathlib import Path

from pmp_toolkit import AssessmentSession
from pmp_toolkit.core.models import Method, Season, SeasonKind


def main() -> int:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--summary", type=Path, required=True, help="New summary CSV")
    args = parser.parse_args()

    examples = Path(__file__).resolve().parent
    with AssessmentSession.open(args.config) as session:
        batch = session.assess_batch(
            examples / "catchments.geojson",
            parameters=examples / "catchments.csv",
            id_field="site_id",
            methods=(Method.GSDM,),
            seasons=(Season(SeasonKind.ANNUAL),),
            durations_s=(3600, 7200),
            area_evidence="Invented tributaries",
        )
        batch.write_summary(args.summary)
        for row in batch.rows:
            print(row.feature_id, row.exit_code)
            if row.run is None:
                print(row.error)
                continue
            for case in row.run.result.cases:
                print(case.case_id, case.applicability.value, case.calculation.value, case.diagnostics)
    return batch.exit_code


if __name__ == "__main__":
    raise SystemExit(main())
