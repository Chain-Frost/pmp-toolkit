"""Check distribution contents and exercise a wheel in a fresh environment."""

import argparse
import os
import subprocess
import sys
import tarfile
import tempfile
import venv
from pathlib import Path
from textwrap import dedent
from zipfile import ZipFile

PACKAGE_FILES = {
    "__init__.py",
    "cli.py",
    "_arguments.py",
    "session.py",
    "_publication.py",
    "capabilities.json",
    "core/validation.py",
    "py.typed",
    "methods/__init__.py",
    "methods/gsdm/__init__.py",
    "methods/gsdm/dda.py",
    "methods/gsdm/engine.py",
    "methods/gsdm/grid.py",
    "methods/gsdm/spatial_resources.py",
    "methods/gsdm/spatial.py",
    "methods/gsdm/placement.py",
    "methods/gsdm/sensitivity.py",
    "methods/gtsmr.py",
    "methods/gsam.py",
    "rainfall/__init__.py",
    "rainfall/assessment.py",
    "rainfall/envelope.py",
    "rainfall/model_exports.py",
    "rainfall/netcdf.py",
    "rainfall/complete_storm.py",
    "rainfall/consistency.py",
    "rainfall/design.py",
    "rainfall/gsam_preburst.py",
    "rainfall/_gross.py",
    "rainfall/temporal.py",
    "rainfall/storm.py",
    "rainfall/climate.py",
    "rainfall/seasonal.py",
    "rainfall/rare.py",
    "rainfall/scenario_data.py",
    "rainfall/scenario_comparison.py",
    "rainfall/gtsmr_spatial.py",
    "rainfall/spatial.py",
    "workflow.py",
    "_candidates.py",
    "core/__init__.py",
    "core/models.py",
    "core/units.py",
    "core/codec.py",
    "reporting.py",
    "_word.py",
    "historical.py",
    "climate_reporting.py",
    "climate_comparison_reporting.py",
    "model_reporting.py",
    "plotting.py",
    "spatial_reporting.py",
    "spatial_plotting.py",
    "gsdm_reporting.py",
    "gsdm_plotting.py",
    "gis/__init__.py",
    "gis/catchments.py",
    "gis/vector.py",
    "gis/batch.py",
    "gis/applicability.py",
    "gis/bom_rules.py",
    "gis/qualification.py",
    "gis/regions.py",
    "gis/screening.py",
    "data/__init__.py",
    "data/contract.py",
    "data/installer.py",
    "data/registry.py",
    "data/config.py",
    "data/vector.py",
    "data/raster.py",
    "data/schemas/index-v2.json",
    "data/schemas/manifest-v2.json",
}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dist", type=Path, help="directory with one wheel and one source distribution")
    parser.add_argument("--wheelhouse", type=Path, required=True, help="offline runtime dependency wheels")
    args = parser.parse_args()
    dist: Path = args.dist
    wheelhouse: Path = args.wheelhouse.resolve()
    (wheel,) = dist.resolve().glob("*.whl")
    (sdist,) = dist.resolve().glob("*.tar.gz")

    with tarfile.open(sdist) as archive:
        members = {member.name.split("/", 1)[1] for member in archive.getmembers() if member.isfile()}
    expected = {".github/scripts/build_version.py", ".gitignore", "LICENSE", "PKG-INFO", "README.md", "pyproject.toml"}
    expected.update(f"src/pmp_toolkit/{name}" for name in PACKAGE_FILES)
    if members != expected:
        raise RuntimeError(f"Unexpected source distribution contents: {members ^ expected}")

    with ZipFile(wheel) as archive:
        members = set(archive.namelist())
    metadata = wheel.name.split("-", 2)[0:2]
    info = f"{'-'.join(metadata)}.dist-info"
    expected = {f"pmp_toolkit/{name}" for name in PACKAGE_FILES}
    expected.update(
        f"{info}/{name}" for name in ("METADATA", "WHEEL", "RECORD", "entry_points.txt", "licenses/LICENSE")
    )
    if members != expected:
        raise RuntimeError(f"Unexpected wheel contents: {members ^ expected}")

    with tempfile.TemporaryDirectory(prefix="pmp-wheel-") as directory:
        workdir = Path(directory)
        environment = workdir / "venv"
        venv.create(environment, with_pip=True)
        scripts = environment / ("Scripts" if os.name == "nt" else "bin")
        python = scripts / ("python.exe" if os.name == "nt" else "python")
        cli = scripts / ("pmp-toolkit.exe" if os.name == "nt" else "pmp-toolkit")
        subprocess.run(
            [python, "-I", "-m", "pip", "--isolated", "install", "--no-index", "--find-links", wheelhouse, wheel],
            cwd=workdir,
            check=True,
        )
        installed_version = subprocess.check_output(
            [
                python,
                "-I",
                "-c",
                "import pmp_toolkit, sysconfig; from pmp_toolkit import AssessmentSession; "
                "from importlib.metadata import version; from pathlib import Path; "
                "site_packages = Path(sysconfig.get_path('purelib')).resolve(); "
                "assert Path(pmp_toolkit.__file__).resolve().is_relative_to(site_packages); "
                "from pmp_toolkit.core.models import AssessmentRequest, AssessmentResult, ManualCatchment; "
                "from pmp_toolkit.core.codec import request_from_json, request_to_json, "
                "result_from_json, result_to_json; "
                "request = AssessmentRequest(ManualCatchment(1.0)); "
                "from pmp_toolkit.core.units import Quantity; "
                "assert ManualCatchment.from_quantity(Quantity(100, 'ha')) == request.catchment; "
                "assert Quantity(0.5, 'h').seconds() == 1800; "
                "assert request_from_json(request_to_json(request)) == request; "
                "installed_version = version('pmp-toolkit'); "
                "result = AssessmentResult(request, (), installed_version); "
                "assert result_from_json(result_to_json(result)) == result; "
                "from pmp_toolkit.historical import HISTORY_HEADER; assert HISTORY_HEADER[0] == 'schema'; "
                "from pmp_toolkit.reporting import assessment_report_data, candidate_report_data; "
                "assert callable(candidate_report_data); "
                "from pmp_toolkit.plotting import depth_duration_figure; "
                "assert callable(depth_duration_figure); "
                "report = assessment_report_data(result); "
                "assert not report.depth_rows; "
                "from pmp_toolkit.spatial_reporting import gtsmr_spatial_report_data; "
                "assert callable(gtsmr_spatial_report_data); "
                "from pmp_toolkit.spatial_plotting import gtsmr_spatial_figure; "
                "assert callable(gtsmr_spatial_figure); "
                "from pmp_toolkit.gsdm_reporting import gsdm_spatial_report_data, gsdm_grid_report_data; "
                "from pmp_toolkit.gsdm_plotting import gsdm_spatial_figure; "
                "assert all(callable(item) for item in "
                "(gsdm_spatial_report_data, gsdm_grid_report_data, gsdm_spatial_figure)); "
                "from pmp_toolkit.data.contract import SCHEMAS, read_json; "
                "from pmp_toolkit.data.registry import RegistrySet; "
                "assert read_json((SCHEMAS / 'index-v2.json').read_bytes()); "
                "assert read_json((SCHEMAS / 'manifest-v2.json').read_bytes()); "
                "from pmp_toolkit.methods.gsdm.engine import Elevation; "
                "assert Elevation.from_mean(1500, 'synthetic').raw_factor == 1; "
                "from pmp_toolkit.methods.gtsmr import round_preliminary, TableKind, standard_durations; "
                "assert round_preliminary(75.0) == 80.0; "
                "assert standard_durations(TableKind.SWWA_WINTER)[-1] == 345600; "
                "from pmp_toolkit.methods.gsam import CatchmentFactors as GSAMFactors, "
                "calculate_preliminary as gsam_preliminary; "
                "gsam = gsam_preliminary(86400, 400, 500, "
                "GSAMFactors(60.6, 35.5, 1.5, 'synthetic', 'synthetic', 'synthetic'), "
                "raw_depth_evidence='synthetic'); "
                "assert abs(gsam.depth.adjusted_mm - 450) < 1e-10; "
                "from pmp_toolkit.core.models import DepthEstimate; "
                "from pmp_toolkit.rainfall.model_exports import GrossStorm, SubareaRainfall, prepare_rorb_inputs; "
                "storm = GrossStorm('synthetic', 'historical', 'receipt', (0, 300), "
                "(SubareaRainfall('A', 2.0, 3.0, (3.0,)),)); "
                "assert storm.total_volume_m3 == 6000; "
                "from dataclasses import replace; "
                "from pmp_toolkit.rainfall.complete_storm import compose_complete_storm; "
                "from pmp_toolkit.rainfall.model_exports import ParentGrossTarget; "
                "target = ParentGrossTarget('synthetic', 'historical', 'receipt', 300, 2, 3); "
                "burst = replace(storm, parent_target=target); "
                "pre = replace(burst, depth_reference='pre', parent_target=replace(target, depth_reference='pre')); "
                "complete = compose_complete_storm(preburst=pre, burst=burst, dry_gap_seconds=300, "
                "applicability_reference='synthetic'); "
                "assert complete.gross_storm.total_volume_m3 == 12000 and complete.burst_start_seconds == 600; "
                "from pmp_toolkit.rainfall.design import generate_design_storm; "
                "from pmp_toolkit.rainfall.consistency import check_storm_consistency; "
                "limit = replace(target, duration_seconds=900, gross_depth_mm=7); "
                "checked = check_storm_consistency(complete, limits=(limit,), required_durations_seconds=(900,), "
                "basis_reference='synthetic'); assert checked.require_pass() == complete.gross_storm; "
                "from pmp_toolkit.model_reporting import model_export_report_data; "
                "model_report = model_export_report_data(storm); "
                "assert model_report.storm is storm and model_report.intervals_csv == storm.to_csv(); "
                "assert prepare_rorb_inputs(storm, ('A',), 200).pattern_basis == 'direct_depth_mm'; "
                "from importlib.util import find_spec; assert find_spec('pyrorb') is None; "
                "assert find_spec('runoff_routing') is None; "
                "from pmp_toolkit.rainfall.envelope import fit_duration_envelope; "
                "envelope = fit_duration_envelope((), (DepthEstimate(86400, preliminary_rounded_mm=100),), "
                "case_reference='smoke', eligibility_reference='synthetic'); "
                "assert envelope.depths[0].candidate_mm == 100; "
                "from pmp_toolkit.rainfall.gtsmr_spatial import SelectedGrossDepth, TAFSubarea, distribute_taf; "
                "spatial = distribute_taf(SelectedGrossDepth(86400, 100, 'synthetic'), 3, 1.25, "
                "(TAFSubarea('a', 1, 1), TAFSubarea('b', 2, 1.5)), normalization_reference='synthetic'); "
                "assert spatial.target_volume_m3 == 300000 and spatial.normalized_volume_m3 == 300000; "
                "from pmp_toolkit.rainfall.spatial import SubareaGrossDepth; "
                "assert SubareaGrossDepth('a', 'synthetic', 2, 100).gross_depth_mm == 50; "
                "from pmp_toolkit.core.models import Method; "
                "from pmp_toolkit.rainfall.model_exports import ParentGrossTarget, design_storm_from_spatial_depths; "
                "from pmp_toolkit.rainfall.temporal import SelectedPattern, TemporalPattern; "
                "pattern = TemporalPattern('p', 'gsdm', None, None, 'synthetic', (0., 1.), (0., 1.)); "
                "target = ParentGrossTarget('synthetic', 'historical', 'receipt', 300, 2., 3.); "
                "checked = design_storm_from_spatial_depths(parent=target, "
                "subareas=(SubareaGrossDepth('A', 'synthetic', 2., 6.),), "
                "selection=SelectedPattern(Method.GSDM, None, None, 300, 2., pattern), timestep_seconds=300); "
                "assert checked.parent_target_verified and checked.total_volume_m3 == 6000; "
                "assert model_export_report_data(checked).appendix.evidence['use'] == 'design_candidate'; "
                "from pmp_toolkit.rainfall.climate import RATE_NODES_S; "
                "from pmp_toolkit.rainfall.rare import AnnualRainfall, DurationAnchors, estimate_rainfall; "
                "basis = AnnualRainfall('CRCCH 98/9', 360, 'historical', 1/2778000, 'section 4.4'); "
                "rows = (DurationAnchors(24, 207.1, 228.8, 810, 'Table 4.1', 'Table 4.1'),); "
                "first, last = estimate_rainfall(basis, rows, (1e-5, basis.pmp_aep)); "
                "assert abs(first.depth_mm - 428.66390094010245) <= 1e-9 and last.depth_mm == 810; "
                "from pmp_toolkit.rainfall.seasonal import gsdm_monthly_depth; "
                "assert 9000 not in RATE_NODES_S and callable(gsdm_monthly_depth); "
                "from pmp_toolkit.climate_reporting import "
                "scenario_report_data, monthly_report_data, scenario_temporal_report_data; "
                "assert callable(scenario_report_data) and callable(monthly_report_data); "
                "assert callable(scenario_temporal_report_data); "
                "from pmp_toolkit.rainfall.scenario_data import load_rates; "
                "assert callable(load_rates); "
                "print(installed_version)",
            ],
            cwd=workdir,
            text=True,
        ).strip()
        subprocess.run(
            [python, "-I", Path(__file__).with_name("synthetic_pack.py").resolve()],
            cwd=workdir,
            check=True,
        )
        env = {key: value for key, value in os.environ.items() if not key.upper().startswith("PYTHON")}
        version_output = subprocess.check_output([cli, "--version"], cwd=workdir, env=env, text=True).strip()
        help_output = subprocess.check_output([cli, "--help"], cwd=workdir, env=env, text=True)
        if version_output != f"pmp-toolkit {installed_version}" or "usage: pmp-toolkit" not in help_output:
            raise RuntimeError("Installed console script returned unexpected output")
        subprocess.run(
            [
                python,
                "-I",
                "-m",
                "pip",
                "--isolated",
                "install",
                "--no-index",
                "--find-links",
                wheelhouse,
                f"{wheel}[gis,models]",
            ],
            cwd=workdir,
            check=True,
        )
        subprocess.run(
            [
                python,
                "-I",
                "-c",
                "import pyrorb, sysconfig; "
                "from importlib.metadata import version; from pathlib import Path; from decimal import Decimal; "
                "assert Path(pyrorb.__file__).resolve().is_relative_to("
                "Path(sysconfig.get_path('purelib')).resolve()); "
                "from importlib.util import find_spec; assert find_spec('runoff_routing') is None; "
                "from pyrorb.rorb_codec import parse_direct_design_stm, parse_design_stm; "
                "from pmp_toolkit.rainfall.model_exports import "
                "GrossStorm, SubareaRainfall, render_rorb_stm, render_tuflow_csv; "
                "direct = GrossStorm('smoke', 'historical', 'receipt', (0, 450), "
                "(SubareaRainfall('A', 1.0, 3.0, (3.0,)),)); "
                "exported = render_rorb_stm(direct, ('A',), 200, title='Smoke direct'); "
                "assert parse_direct_design_stm(exported.payload).model.interval_depths_mm == (Decimal(3),); "
                "weighted = GrossStorm('smoke', 'scenario', 'receipt', (0, 450), "
                "(SubareaRainfall('A', 1.0, 3.0, (3.0,)), SubareaRainfall('B', 2.0, 6.0, (6.0,)))); "
                "exported = render_rorb_stm(weighted, ('B', 'A'), 200, title='Smoke weighted'); "
                "assert parse_design_stm(exported.payload).model.depths_mm == (Decimal(6), Decimal(3)); "
                "boundary = render_tuflow_csv(weighted, (('A', 'rain_a'), ('B', 'rain_b'))); "
                "assert boundary.boundary.totals_mm == (Decimal(3), Decimal(6)); "
                "assert boundary.boundary.time_edges_seconds == (0, 450); "
                "from pmp_toolkit.model_reporting import model_export_report_data; "
                "receipt = model_export_report_data(weighted, rorb=exported, tuflow=boundary); "
                "assert receipt.rorb is exported and receipt.tuflow is boundary; "
                "assert boundary.to_csv() == 'Time_hours,rain_a,rain_b\\n0,0,0\\n0.125,3.0,6.0\\n0.25,0,0\\n'; "
                "assert exported.pyrorb_version == boundary.pyrorb_version == version('pyrorb'); "
                "print('Installed optional PyRORB codec:', version('pyrorb')); ",
            ],
            cwd=workdir,
            check=True,
        )
        subprocess.run(
            [
                python,
                "-I",
                "-c",
                dedent("""\
                    import json
                    from importlib import import_module
                    from importlib.resources import files

                    manifest = files('pmp_toolkit').joinpath('capabilities.json')
                    capabilities = json.loads(manifest.read_text(encoding='utf-8'))
                    assert capabilities
                    for capability in capabilities:
                        evidence = capability['qualification']
                        assert capability['native'] is False and 'native_comparison' not in evidence
                        for axis in ('source_reference', 'numerical_regression'):
                            claim = evidence[axis]
                            assert claim['status'] == 'supported' and claim['scope'].strip() and claim['references']
                        print(capability['id'], flush=True)
                        module = import_module(capability['module'])
                        assert callable(getattr(module, capability['function']))
                        exec(compile(capability['example'], capability['id'], 'exec'), {})
                    """),
            ],
            cwd=workdir,
            check=True,
        )
        # The base wheel above must remain usable without document or plotting libraries.
        subprocess.run(
            [
                python,
                "-I",
                "-m",
                "pip",
                "--isolated",
                "install",
                "--no-index",
                "--find-links",
                wheelhouse,
                f"{wheel}[reports]",
            ],
            cwd=workdir,
            check=True,
        )
        subprocess.run(
            [
                python,
                "-I",
                "-c",
                "from io import BytesIO; from docx import Document; "
                "from pmp_toolkit.core.models import AssessmentRequest, AssessmentResult, ManualCatchment; "
                "from pmp_toolkit.reporting import assessment_report_data, render_docx; "
                "result = AssessmentResult(AssessmentRequest(ManualCatchment(1.0)), (), 'synthetic'); "
                "document = Document(BytesIO(render_docx(assessment_report_data(result)))); "
                "assert any('No method cases recorded' in p.text for p in document.paragraphs); ",
            ],
            cwd=workdir,
            check=True,
        )
        print(f"Verified {wheel.name} with Python {sys.version.split()[0]}")


if __name__ == "__main__":
    main()
