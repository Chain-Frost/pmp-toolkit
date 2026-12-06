"""Build and replay a fictional pack; no original BoM data or external tools.

Adapted from PMP Datapack (modified), Sustainable Use License 1.0.
"""

import hashlib
import json
import os
import stat
import subprocess
import sys
import tempfile
from importlib.metadata import version
from pathlib import Path
from zipfile import ZipFile, ZipInfo

from pmp_toolkit.core.codec import request_to_json, result_to_json
from pmp_toolkit.core.models import (
    Applicability,
    AssessmentRequest,
    AssessmentResult,
    Availability,
    CalculationStatus,
    DepthEstimate,
    ManualCatchment,
    ManualOverride,
    Method,
    MethodCaseResult,
    ParameterValue,
    Season,
    SeasonKind,
)
from pmp_toolkit.data.contract import (
    NOTICE_INDEX,
    TrustedIndex,
    asset_name,
    file_digest,
    json_bytes,
    parse_manifest,
)
from pmp_toolkit.data.installer import install_pack
from pmp_toolkit.data.registry import Registry
from pmp_toolkit.methods.gsdm.dda import RESOURCE_ID, SCHEMA_ID, load_dda
from pmp_toolkit.methods.gsdm.engine import Elevation, GsdmInput, Moisture, calculate_gsdm
from pmp_toolkit.rainfall.climate import RATE_NODES_S
from pmp_toolkit.rainfall.scenario_data import (
    HORIZONS,
    MONTHLY_ID,
    MONTHLY_SCHEMA,
    PROJECTION_ID,
    PROJECTION_SCHEMA,
    RATE_ID,
    RATE_SCHEMA,
    SSPS,
)
from pmp_toolkit.rainfall.temporal import load_pattern, rainfall_series

TOOLKIT_VERSION = version("pmp-toolkit")
DATASET = "synthetic.signal"


def stage_synthetic(staged: Path, pack_version: str, *, profile: str = "core") -> None:
    source_path = staged.parent / "synthetic-source.csv"
    source_path.write_text("sample,signal\n1,2\n2,4\n3,6\n4,8\n", encoding="utf-8")
    samples = [(1, 2), (2, 4), (3, 6), (4, 8)]
    resource_path = "resources/signal.json"
    notice_path = "notices/synthetic.md"
    evidence_path = "verification/signal.md"
    files = {
        resource_path: json_bytes({"samples": [x for x, _ in samples], "signal": [y for _, y in samples]}),
        notice_path: b"# Fictional test data\n",
        NOTICE_INDEX: b"# Data notices\n\n[Synthetic signal samples](notices/synthetic.md)\n",
        evidence_path: b"# Synthetic validation\n\nThe fixture test compares every value and its axis against the "
        b"four declared fictional sample pairs. The tests also check version pins and byte hashes.\n",
    }
    for name, content in files.items():
        path = staged / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
    manifest = {
        "schema_version": 1,
        "pack_version": pack_version,
        "profile": profile,
        "distribution": "synthetic",
        "toolkit_versions": [TOOLKIT_VERSION],
        "files": {name: file_digest(staged / name) for name in files},
        "sources": {
            "synthetic.samples": {
                "publisher": "PMP Datapack contributors",
                "rightsholder": "PMP Datapack contributors",
                "title": "Synthetic signal samples",
                "edition": "fixture 1",
                "official_url": "https://github.com/Chain-Frost/pmp-datapack",
                "acquisition_id": "synthetic fixture in Git",
                "original_name": source_path.name,
                "sha256": file_digest(source_path)["sha256"],
                "notice": notice_path,
            }
        },
        "resources": [
            {
                "id": DATASET,
                "version": "1.0.0",
                "schema": "synthetic.signal-v1",
                "path": resource_path,
                "format": "json",
                "source_ids": ["synthetic.samples"],
                "locator": "CSV rows 2–5, sample and signal columns",
                "conversion": {
                    "method": "synthetic",
                    "tool": "tools.verification.demo_pack",
                    "version": "1",
                    "operator": "PMP Datapack fixture author",
                },
                "units": "dimensionless",
                "precision": "exact integers",
                "uncertainty": "none for the invented values",
                "coverage": "four invented sample positions",
                "interpolation": "none",
                "rights": {
                    "status": "synthetic",
                    "basis": "Original test values with an explicit permission notice",
                    "reviewer": "PMP Datapack fixture author",
                    "date": "2026-11-28",
                },
                "verification": {
                    "status": "synthetic-test",
                    "reviewer": "Automated contract tests",
                    "evidence": evidence_path,
                    "date": "2026-11-28",
                    "tolerance": "exact fixture values and hashes",
                    "known_limitations": "Fictional data for infrastructure tests only",
                },
            }
        ],
    }
    (staged / "manifest.json").write_bytes(json_bytes(manifest))


def gsdm_payload() -> dict[str, object]:
    """Invented affine log-area series, with two deliberately unavailable edges."""
    curves: list[dict[str, object]] = []
    for minutes in (15, 30, 45, 60, 90, 120, 150, 180, 240, 300, 360):
        for terrain in ("combined",) if minutes <= 60 else ("smooth", "rough"):
            base = minutes * (6 if terrain == "rough" else 4)
            samples: list[dict[str, object]] = [
                {"log10_area_km2": axis, "depth_mm": base * (1 - axis / 6)} for axis in (0, 1, 2.9, 3)
            ]
            if minutes in (150, 360) and terrain == "rough":
                samples[-1]["depth_mm"] = None
                samples[-1]["unavailable_reason"] = "invented missing edge"
            curves.append(
                {
                    "duration_minutes": minutes,
                    "terrain": terrain,
                    "point_depth_mm": base + 12,
                    "samples": samples,
                }
            )
    return {"schema": SCHEMA_ID, "curves": curves}


def stage_synthetic_gsdm(staged: Path, pack_version: str) -> None:
    stage_synthetic(staged, pack_version, profile="gsdm")
    manifest_path = staged / "manifest.json"
    manifest = parse_manifest(manifest_path.read_bytes())
    item = manifest["resources"][0]
    previous = item["path"]
    (staged / previous).unlink()
    del manifest["files"][previous]
    item["id"] = RESOURCE_ID
    item["schema"] = SCHEMA_ID
    item["path"] = "resources/gsdm_dda.json"
    item["units"] = "mm"
    item["locator"] = "invented numerical fixture; not official Figure 4 values"
    item["coverage"] = "invented Figure 4 duration and area grid"
    item["precision"] = "binary64 invented depths"
    item["interpolation"] = "linear against log-area, linear point join, log-depth against duration"
    item["verification"]["tolerance"] = "invented analytical values and exact hashes"
    payload = json_bytes(gsdm_payload())
    source = staged.parent / "synthetic-dda.json"
    source.write_bytes(payload)
    (staged / item["path"]).write_bytes(payload)
    manifest["files"][item["path"]] = file_digest(staged / item["path"])
    metadata = manifest["sources"]["synthetic.samples"]
    metadata["original_name"] = source.name
    metadata["title"] = "Invented GSDM numerical samples"
    metadata["sha256"] = file_digest(source)["sha256"]
    evidence = item["verification"]["evidence"]
    (staged / evidence).write_text("# Invented analytical DDA fixture; no official data.\n", encoding="utf-8")
    manifest["files"][evidence] = file_digest(staged / evidence)
    manifest_path.write_bytes(json_bytes(manifest))


def stage_temporal(staged: Path, pack_version: str) -> None:
    """Adapt the synthetic pack fixture to exercise a prepared rainfall payload."""
    stage_synthetic(staged, pack_version)
    manifest = parse_manifest((staged / "manifest.json").read_bytes())
    resource = manifest["resources"][0]
    resource["id"] = "gsdm.temporal"
    resource["schema"] = "pmp.temporal-v1"
    resource["locator"] = "CSV time and cumulative fraction columns"
    resource["precision"] = "exact invented binary fractions"
    resource["coverage"] = "one fictional duration-normalised temporal pattern"
    resource["interpolation"] = "piecewise-linear cumulative fractions"
    payload = {
        "method": "gsdm",
        "zone": None,
        "groups": [
            {
                "season": None,
                "duration_seconds": None,
                "standard_areas_km2": [],
                "patterns": [
                    {
                        "pattern_id": "fixture",
                        "kind": "gsdm",
                        "standard_area_km2": None,
                        "source_duration_seconds": None,
                        "source_locator": "Fictional cumulative time/rainfall fractions",
                        "time_fractions": [0, 0.25, 0.5, 0.75, 1],
                        "cumulative_fractions": [0, 0.25, 0.25, 0.75, 1],
                    }
                ],
            }
        ],
    }
    path = staged / resource["path"]
    path.write_bytes(json_bytes(payload))
    manifest["files"][resource["path"]] = file_digest(path)
    source_path = staged.parent / "synthetic-source.csv"
    source_path.write_text("time,fraction\n0,0\n0.25,0.25\n0.5,0.25\n0.75,0.75\n1,1\n", encoding="utf-8")
    source = manifest["sources"]["synthetic.samples"]
    source["title"] = "Synthetic temporal pattern"
    source["sha256"] = file_digest(source_path)["sha256"]
    evidence = resource["verification"]["evidence"]
    (staged / evidence).write_text("Fictional cumulative fractions for installed replay.\n", encoding="utf-8")
    manifest["files"][evidence] = file_digest(staged / evidence)
    (staged / "manifest.json").write_bytes(json_bytes(manifest))


def rate_payload() -> dict[str, object]:
    return {"rows": [{"duration_s": d, "lower": 2, "central": 8, "upper": 20} for d in RATE_NODES_S]}


def projection_payload() -> dict[str, object]:
    return {
        "reference_period": {"start_year": 1961, "end_year": 1990},
        "rows": [
            {
                "ssp": ssp,
                "horizon": {"start_year": horizon.start_year, "end_year": horizon.end_year},
                "lower_c": 1,
                "central_c": 2,
                "upper_c": 3,
            }
            for ssp in SSPS
            for horizon in HORIZONS
        ],
    }


def monthly_payload() -> dict[str, object]:
    return {"rows": [{"month": m, "moisture_percent": 50 + m} for m in range(4, 12)]}


def stage_scenario(staged: Path, pack_version: str) -> None:
    stage_synthetic(staged, pack_version, profile="scenario")
    manifest_path = staged / "manifest.json"
    manifest = parse_manifest(manifest_path.read_bytes())
    template = manifest["resources"].pop()
    del manifest["files"][template["path"]]
    (staged / template["path"]).unlink()
    resources = (
        (RATE_ID, RATE_SCHEMA, "%/degC", rate_payload()),
        (PROJECTION_ID, PROJECTION_SCHEMA, "degC", projection_payload()),
        (MONTHLY_ID, MONTHLY_SCHEMA, "%", monthly_payload()),
    )
    for identifier, schema, units, payload in resources:
        path = f"resources/{identifier}.json"
        (staged / path).write_bytes(json_bytes(payload))
        manifest["files"][path] = file_digest(staged / path)
        resource = template.copy()
        resource.update(id=identifier, schema=schema, units=units, path=path)
        manifest["resources"].append(resource)
    source = staged.parent / "invented-scenario-source.json"
    source.write_bytes(json_bytes({identifier: payload for identifier, _, _, payload in resources}))
    metadata = manifest["sources"]["synthetic.samples"]
    metadata["original_name"] = source.name
    metadata["title"] = "Invented scenario resource samples"
    metadata["sha256"] = file_digest(source)["sha256"]
    manifest_path.write_bytes(json_bytes(manifest))


def make_pack(staged: Path, output: Path) -> tuple[Path, Path]:
    manifest_data = (staged / "manifest.json").read_bytes()
    manifest = parse_manifest(manifest_data)
    bundle = output / asset_name(
        manifest["pack_version"], manifest["profile"], schema_version=manifest["schema_version"]
    )
    with ZipFile(bundle, "x") as archive:
        for name in sorted(["manifest.json", *manifest["files"]]):
            info = ZipInfo(name)
            info.create_system = 3
            info.external_attr = (stat.S_IFREG | 0o644) << 16
            archive.writestr(info, (staged / name).read_bytes())
    index = output / "pack.index.json"
    index.write_bytes(
        json_bytes(
            {
                "schema_version": manifest["schema_version"],
                "pack_version": manifest["pack_version"],
                "profile": manifest["profile"],
                "asset": {"name": bundle.name, **file_digest(bundle)},
                "manifest_sha256": hashlib.sha256(manifest_data).hexdigest(),
            }
        )
    )
    return index, bundle


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="pmp-synthetic-") as directory:
        work = Path(directory)
        staged = work / "staged"
        stage_synthetic(staged, "0.1.0-synthetic.1")
        # Exercise an unchanged v1 manifest from an earlier software version.
        manifest_path = staged / "manifest.json"
        manifest = parse_manifest(manifest_path.read_bytes())
        manifest["toolkit_versions"] = ["0.1.0.dev1"]
        assert TOOLKIT_VERSION not in manifest["toolkit_versions"]
        manifest_path.write_bytes(json_bytes(manifest))
        index, bundle = make_pack(staged, work)
        trusted = TrustedIndex(index, file_digest(index)["sha256"])
        root = work / "installed"
        cli = Path(sys.executable).parent / ("pmp-toolkit.exe" if os.name == "nt" else "pmp-toolkit")
        options = ["--data-root", str(root), "--index", str(index), trusted.sha256]
        subprocess.run([cli, "data", "install", bundle, *options], cwd=work, check=True, capture_output=True)
        denied = subprocess.run([cli, "data", "status", *options], cwd=work, capture_output=True)
        assert denied.returncode == 6
        status = subprocess.check_output([cli, "data", "verify", *options, "--allow-synthetic"], cwd=work, text=True)
        assert DATASET in status
        sources = subprocess.check_output(
            [cli, "data", "sources", *options, "--allow-synthetic", "--resource", DATASET], cwd=work, text=True
        )
        assert "Fictional" in sources
        assert install_pack(trusted, bundle, root).is_dir()
        registry = Registry(root, trusted, allow_synthetic=True)
        assert registry.json_lookup(DATASET, "synthetic.signal-v1", lambda value: value) == {
            "samples": [1, 2, 3, 4],
            "signal": [2, 4, 6, 8],
        }
        assert registry.reference(DATASET).pack == registry.pack
        assert "Fictional" in registry.notice("notices/synthetic.md")
        print("Verified synthetic pack with historical Toolkit version metadata in installed wheel")
        gsdm_work = work / "gsdm"
        gsdm_work.mkdir()
        staged = gsdm_work / "staged"
        stage_synthetic_gsdm(staged, "0.1.0-synthetic.1")
        index, bundle = make_pack(staged, gsdm_work)
        trusted = TrustedIndex(index, file_digest(index)["sha256"])
        install_pack(trusted, bundle, root)
        registry = Registry(root, trusted, allow_synthetic=True)
        dda = load_dda(registry)
        inputs = GsdmInput(1, 3600, 10800, "invented", "invented", Moisture(1, "invented"), Elevation(1, "invented"))
        result = calculate_gsdm(inputs, dda)
        assert result.depth.adjusted_mm == 240
        assert result.depth.preliminary_rounded_mm == 240
        assert result.depth.adopted_mm is None
        assert result.resources == (registry.reference(RESOURCE_ID),)
        assert result.dda_distribution == "synthetic"
        request = AssessmentRequest(
            ManualCatchment(1),
            methods=(Method.GSDM,),
            seasons=(Season(SeasonKind.ANNUAL),),
            durations_s=(3600,),
            overrides=tuple(
                ManualOverride(ParameterValue(name, value, unit, "invented"), "invented")
                for name, value, unit in (
                    ("maximum_duration_s", 3600, "s"),
                    ("eaf", 1, "dimensionless"),
                    ("maf", 1, "dimensionless"),
                )
            ),
        )
        request_path = work / "request.json"
        request_path.write_text(request_to_json(request), encoding="utf-8")
        replay = subprocess.check_output(
            [
                cli,
                "calculate",
                request_path,
                "--data-root",
                root,
                "--index",
                index,
                trusted.sha256,
                "--allow-synthetic",
                "--route",
                "manual",
                "--area-evidence",
                "invented",
            ],
            cwd=work,
            text=True,
        )
        assert '"adjusted_mm": 240.0' in replay
        print("Verified GSDM decoder and invented candidate in installed wheel")
        temporal = work / "temporal"
        temporal.mkdir()
        staged = temporal / "staged"
        stage_temporal(staged, "0.1.0-synthetic.2")
        index, bundle = make_pack(staged, temporal)
        trusted = TrustedIndex(index, file_digest(index)["sha256"])
        install_pack(trusted, bundle, root)
        registry = Registry(root, trusted, allow_synthetic=True)
        selection = load_pattern(
            registry, "gsdm.temporal", duration_seconds=1200, catchment_area_km2=10, pattern_id="fixture"
        )
        assert selection.resource == registry.reference("gsdm.temporal")
        series = rainfall_series(selection, 100, 300)
        assert [row.depth_mm for row in series.intervals] == [25, 0, 50, 25]
        print("Verified synthetic temporal pattern in installed wheel")
        storm = subprocess.check_output(
            [
                cli,
                "storm",
                "--data-root",
                root,
                "--index",
                index,
                trusted.sha256,
                "--allow-synthetic",
                "--method",
                "gsdm",
                "--season",
                "annual",
                "--area-km2",
                "10",
                "--duration-s",
                "1200",
                "--timestep-s",
                "300",
                "--gross-depth-mm",
                "100",
                "--pattern-id",
                "fixture",
                "--depth-kind",
                "historical",
                "--depth-reference",
                "invented",
                "--eligibility-reference",
                "invented",
            ],
            cwd=work,
            text=True,
        )
        assert [row["depth_mm"] for row in json.loads(storm)["run"]["series"]["intervals"]] == [25, 0, 50, 25]
        print("Verified gross rainfall CLI in installed wheel")
        scenario_work = work / "scenario"
        scenario_work.mkdir()
        staged = scenario_work / "staged"
        stage_scenario(staged, "0.1.0-synthetic.1")
        index, bundle = make_pack(staged, scenario_work)
        trusted = TrustedIndex(index, file_digest(index)["sha256"])
        install_pack(trusted, bundle, root)
        case = MethodCaseResult(
            "annual",
            Method.GSDM,
            Season(SeasonKind.ANNUAL),
            Applicability.APPLICABLE,
            Availability.NOT_REQUIRED,
            CalculationStatus.COMPUTED,
            depths=(DepthEstimate(3600, adjusted_mm=200),),
        )
        historical = AssessmentResult(AssessmentRequest(ManualCatchment(100)), (case,), "invented")
        historical_path = scenario_work / "historical.json"
        historical_path.write_text(result_to_json(historical), encoding="utf-8")
        scenario_output = subprocess.check_output(
            [
                cli,
                "scenario",
                historical_path,
                "--data-root",
                root,
                "--index",
                index,
                trusted.sha256,
                "--allow-synthetic",
                "--development-only",
                "--case-id",
                "annual",
                "--depth-stage",
                "adjusted_mm",
                "--baseline",
                "1961",
                "1990",
                "--historical-evidence",
                "invented",
                "fixture",
                "--scenario-id",
                "future",
                "--rate-choice",
                "central",
                "--baseline-offset-c",
                "0",
                "--ssp",
                "SSP2-4.5",
                "--horizon",
                "2081",
                "2100",
                "--temperature-choice",
                "central",
            ],
            cwd=work,
            text=True,
        )
        scenario_record = json.loads(scenario_output)
        assert abs(scenario_record["run"]["depths"][0]["depth_mm"] - 233.28) < 1e-10
        assert scenario_record["historical_document_sha256"] == file_digest(historical_path)["sha256"]
        print("Verified explicit climate scenario CLI in installed wheel")


if __name__ == "__main__":
    main()
