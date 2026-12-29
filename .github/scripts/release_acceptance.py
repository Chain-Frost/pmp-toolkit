"""Release-only public-data transport regression; never publish a release."""

from __future__ import annotations

import hashlib
import json
import math
import os
import platform
import re
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path
from typing import Any

from published_storm_replay import PROFILE_PINS, storm_checks

REPO = "Chain-Frost/pmp-toolkit"
DATAPACK = "Chain-Frost/hydrology-datapack"
BUNDLE_VERSION = "1.4.0"
PACK = "1.2.0"
PROFILES = {"complete"}
RESOURCE_COUNT = 27
DATAPACK_DOWNLOAD = "hydrology-datapack-1.4.0-complete.zip"
DATAPACK_SHA256 = "50e548e05dac3fa0b1c72978044bd1331f30fdd2c020758aba6034768999d86f"
HERE = Path(__file__).resolve()


def require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, data: object) -> None:
    path.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def identity(path: Path) -> dict[str, Any]:
    return {"filename": path.name, "bytes": path.stat().st_size, "sha256": digest(path)}


def api(endpoint: str) -> Any:
    return json.loads(subprocess.check_output(["gh", "api", "--method", "GET", endpoint]))


def exact_tag(tag: str) -> dict[str, Any] | None:
    refs = api(f"repos/{REPO}/git/matching-refs/tags/{tag}")
    matching = [ref for ref in refs if ref["ref"] == f"refs/tags/{tag}"]
    require(len(matching) <= 1, "Duplicate tag reference")
    return matching[0]["object"] if matching else None


def verify_file(path: Path, size: int, sha: str) -> None:
    require(path.stat().st_size == size and digest(path) == sha, f"Identity mismatch: {path.name}")


def artifact(run_id: str, name: str, target: Path, expected: str = "") -> dict[str, Any]:
    records = api(f"repos/{REPO}/actions/runs/{run_id}/artifacts?per_page=100")["artifacts"]
    (item,) = [record for record in records if record["name"] == name and not record["expired"]]
    sha = item["digest"]
    require(bool(re.fullmatch(r"sha256:[0-9a-f]{64}", sha)), "Missing artifact digest")
    require(not expected or sha == f"sha256:{expected}", "Artifact does not match reviewed digest")
    with target.open("xb") as stream:
        subprocess.run(
            ["gh", "api", f"repos/{REPO}/actions/artifacts/{item['id']}/zip"],
            stdout=stream,
            check=True,
        )
    verify_file(target, item["size_in_bytes"], sha[7:])
    return item


def stage_software(root: Path, source: dict[str, Any], item: dict[str, Any]) -> None:
    stage = root / "stage"
    stage.mkdir()
    with zipfile.ZipFile(root / "software.zip") as archive:
        receipt = json.loads(archive.read("build-receipt.json"))
        require(
            receipt["schema_version"] == 1
            and receipt["source_commit"] == source["head_sha"]
            and receipt["source_tree"] == api(f"repos/{REPO}/git/commits/{source['head_sha']}")["tree"]["sha"]
            and str(receipt["workflow_run_id"]) == str(source["id"])
            and str(receipt["workflow_run_attempt"]) == str(source["run_attempt"])
            and receipt["event"] == "push",
            "Build receipt does not identify the selected main-push build",
        )
        names = {"build-receipt.json"}
        for record in receipt["distributions"]:
            name = record["filename"]
            require(
                bool(re.fullmatch(r"pmp_toolkit-[0-9a-z.]+(?:-py3-none-any\.whl|\.tar\.gz)", name)),
                f"Unexpected distribution name: {name}",
            )
            require(name not in names, "Duplicate distribution")
            names.add(name)
        require(len(names) == 3 and sorted(archive.namelist()) == sorted(names), "Unexpected archive members")
        for name in names:
            (stage / name).write_bytes(archive.read(name))
    (wheel,) = stage.glob("*.whl")
    (sdist,) = stage.glob("*.tar.gz")
    version = wheel.name.removeprefix("pmp_toolkit-").removesuffix("-py3-none-any.whl")
    require(receipt.get("build_version", version) == version, "Build version differs from receipt")
    require(sdist.name == f"pmp_toolkit-{version}.tar.gz", "Distribution versions disagree")
    for record in receipt["distributions"]:
        verify_file(stage / record["filename"], record["bytes"], record["sha256"])
    write_checksums(stage)
    write_json(
        root / "receipts" / "build.json",
        {
            "source_commit": source["head_sha"],
            "source_tree": receipt["source_tree"],
            "build_run_id": source["id"],
            "build_run_attempt": source["run_attempt"],
            "artifact_id": item["id"],
            "artifact_sha256": item["digest"][7:],
            "version": version,
            "release_files": [identity(path) for path in ordered_files(stage)],
        },
    )


def ordered_files(stage: Path) -> list[Path]:
    # Windows Path ordering folds case. Receipts must match Linux byte for byte.
    return sorted(stage.iterdir(), key=lambda path: path.name)


def write_checksums(stage: Path) -> None:
    lines = [f"{digest(path)}  {path.name}\n" for path in ordered_files(stage)]
    (stage / "SHA256SUMS.txt").write_bytes("".join(lines).encode("ascii"))


def trusted_main_ci() -> dict[str, Any]:
    """Accept only a successful main-push CI event from this repository."""
    require(
        os.environ.get("GITHUB_EVENT_NAME") == "workflow_run"
        and os.environ.get("GITHUB_REPOSITORY") == REPO
        and os.environ.get("GITHUB_REF") == "refs/heads/main",
        "Automatic release requires a main workflow_run",
    )
    source = read_json(Path(os.environ["GITHUB_EVENT_PATH"]))["workflow_run"]
    require(
        source["path"] == ".github/workflows/ci.yml"
        and source["event"] == "push"
        and source["head_branch"] == "main"
        and source["head_repository"]["full_name"] == REPO
        and source["status"] == "completed"
        and source["conclusion"] == "success"
        and bool(re.fullmatch(r"[0-9a-f]{40}", source["head_sha"])),
        "Untrusted release trigger",
    )
    return source


def prepare(root: Path) -> None:
    require(os.environ["GITHUB_REPOSITORY"] == REPO, "Wrong repository")
    sha = os.environ["CANDIDATE_SHA"]
    run_id = os.environ.get("BUILD_RUN_ID", "")
    expected = os.environ.get("ARTIFACT_SHA256", "")
    require(bool(re.fullmatch(r"[0-9a-f]{40}", sha)), "Exact candidate SHA required")
    require(
        os.environ["GITHUB_REF"] == "refs/heads/main"
        and bool(re.fullmatch(r"[0-9]+", run_id))
        and bool(re.fullmatch(r"[0-9a-f]{64}", expected)),
        "Release acceptance requires main, a run ID and a reviewed artifact digest",
    )
    if os.environ["GITHUB_EVENT_NAME"] == "workflow_run":
        trigger = trusted_main_ci()
        require(
            trigger["head_sha"] == sha and str(trigger["id"]) == run_id,
            "Automatic acceptance must use the triggering CI build",
        )
    source = api(f"repos/{REPO}/actions/runs/{run_id}")
    require(
        source["path"] == ".github/workflows/ci.yml"
        and source["head_branch"] == "main"
        and source["head_sha"] == sha
        and source["event"] == "push"
        and source["conclusion"] == "success",
        "Not the successful main-push CI build for the selected SHA",
    )
    root.mkdir()
    (root / "receipts").mkdir()
    item = artifact(run_id, f"pmp-software-{sha}-{source['run_attempt']}", root / "software.zip", expected)
    stage_software(root, source, item)

    release = api(f"repos/{DATAPACK}/releases/tags/v{BUNDLE_VERSION}")
    tag = api(f"repos/{DATAPACK}/git/ref/tags/v{BUNDLE_VERSION}")["object"]
    require(
        release["immutable"] is True
        and release["draft"] is False
        and tag["type"] == "commit"
        and bool(re.fullmatch(r"[0-9a-f]{40}", tag["sha"])),
        "Expected the immutable Hydrology Datapack release",
    )
    assets = {asset["name"]: asset for asset in release["assets"]}
    downloads = root / "downloads"
    downloads.mkdir()

    def download(name: str) -> Path:
        asset = assets[name]
        path = downloads / name
        require(asset["state"] == "uploaded", f"Asset is not uploaded: {name}")
        url = f"https://github.com/{DATAPACK}/releases/download/v{BUNDLE_VERSION}/{name}"
        with urllib.request.urlopen(url, timeout=120) as response, path.open("xb") as output:
            shutil.copyfileobj(response, output)
        verify_file(path, asset["size"], asset["digest"].removeprefix("sha256:"))
        return path

    require(assets[DATAPACK_DOWNLOAD]["digest"] == f"sha256:{DATAPACK_SHA256}", "Published Datapack pin differs")
    bundle = download(DATAPACK_DOWNLOAD)
    # Extract only the reviewed immutable archive, once for both offline replays.
    direct = root / "direct"
    extract_distribution(bundle, direct)
    bundle_receipt = identity(bundle)
    bundle.unlink()
    write_json(
        root / "receipts" / "datapack.json",
        {
            "release_id": release["id"],
            "tag_commit": tag["sha"],
            "version": BUNDLE_VERSION,
            "project_config_sha256": digest(direct / "project.json"),
            "bundle": bundle_receipt,
            "preburst_config_sha256": digest(direct / "preburst.json"),
        },
    )


def extract_distribution(bundle: Path, direct: Path) -> None:
    """Open only the approved distribution and verify its two independent selections."""
    require(digest(bundle) == DATAPACK_SHA256, "Datapack pin differs")
    with zipfile.ZipFile(bundle) as package:
        package.extractall(direct)
    for config, (_, version, profile, pin, _) in zip(("project.json", "preburst.json"), PROFILE_PINS, strict=True):
        index_name = f"hydrology-datapack-{version}-{profile}.index.json"
        require(
            read_json(direct / config)
            == {"schema_version": 1, "data_root": "registry", "indices": [{"path": index_name, "sha256": pin}]}
            and digest(direct / index_name) == pin,
            f"Unexpected distribution selection: {config}",
        )


def run(command: list[str], cwd: Path, output: Path, expected: int = 0) -> str:
    env = os.environ.copy()
    env.pop("PYTHONPATH", None)
    env.pop("GH_TOKEN", None)
    env["PROJ_NETWORK"] = "OFF"
    env["PIP_DISABLE_PIP_VERSION_CHECK"] = "1"
    completed = subprocess.run(command, cwd=cwd, env=env, capture_output=True, text=True, encoding="utf-8")
    output.write_text(completed.stdout, encoding="utf-8")
    output.with_suffix(output.suffix + ".stderr").write_text(completed.stderr, encoding="utf-8")
    require(completed.returncode == expected, f"{command}: exit {completed.returncode}; {completed.stderr}")
    return completed.stdout


def replay(root: Path, minor: str) -> None:
    require(sys.platform == "win32" and platform.python_version().startswith(minor + "."), "Wrong interpreter")
    working = root / f"python-{minor}"
    working.mkdir()
    receipts = root / "receipts" / minor
    receipts.mkdir()
    project = working / "project"
    shutil.copytree(root / "direct", project)
    (wheel,) = (root / "stage").glob("*.whl")
    wheels = working / "wheelhouse"
    wheels.mkdir()
    requirement = str(wheel) + "[gis,models]"
    run(
        [sys.executable, "-m", "pip", "download", "--only-binary=:all:", "--dest", str(wheels), requirement],
        project,
        receipts / "download.log",
    )
    run([sys.executable, "-m", "venv", str(working / "venv")], project, receipts / "venv.log")
    python = str(working / "venv" / "Scripts" / "python.exe")
    run(
        [
            python,
            "-m",
            "pip",
            "install",
            "--no-index",
            "--only-binary=:all:",
            "--find-links",
            str(wheels),
            "--report",
            str(receipts / "pip-install.json"),
            requirement,
        ],
        project,
        receipts / "install.log",
    )
    write_json(receipts / "wheelhouse.json", [identity(path) for path in sorted(wheels.glob("*.whl"))])
    run([python, "-m", "pip", "check"], project, receipts / "pip-check.txt")
    run([python, "-m", "pip", "freeze", "--all"], project, receipts / "pip-freeze.txt")
    run([python, str(HERE), "check", str(root), minor], project, receipts / "check.log")


def complete_controls(project: Path) -> dict[str, object]:
    """Use invented unit factors at exact nodes, then exercise the separate complete-storm control."""
    from pmp_toolkit.core.models import SeasonKind
    from pmp_toolkit.data.config import read_project_config
    from pmp_toolkit.methods import gsam, gtsmr

    burst = read_project_config(project / "project.json").open_registries()
    antecedent = read_project_config(project / "preburst.json").open_registries()
    evidence = "Invented release regression"
    tropical = gtsmr.calculate_with_manual_factors(
        burst,
        gtsmr.TableKind.COASTAL_ANNUAL,
        1,
        gtsmr.CatchmentFactors(120, SeasonKind.ANNUAL, 1, 1, evidence, evidence, evidence, evidence),
        durations_s=(86400,),
    ).preliminary.depths[0]
    seasonal = gsam.calculate_with_manual_factors(
        burst,
        "coastal",
        100,
        86400,
        gsam.CatchmentFactors(80.8, 71, 1, evidence, evidence, evidence),
        eligibility_evidence=evidence,
    ).preliminary
    require(tropical.adjusted_mm == 1380 and tropical.adopted_mm is None, "Coastal GTSMR node differs")
    require(
        seasonal.summer_adjusted_mm == 799.237
        and seasonal.autumn_adjusted_mm == 542
        and seasonal.depth.adjusted_mm == 799.237
        and seasonal.depth.adopted_mm is None,
        "GSAM seasonal control differs",
    )
    (project / "evidence").mkdir()
    return {
        "gtsmr_mm": tropical.adjusted_mm,
        "gsam_mm": seasonal.depth.adjusted_mm,
        "complete_storm": storm_checks(project, burst, antecedent),
    }


def check(root: Path, minor: str) -> None:
    """Run only inside the fresh installed environment; independent oracle uses published payloads."""
    import numpy as np
    import pyogrio
    import rasterio
    from pyproj import Transformer
    from rasterio.windows import Window

    project = Path.cwd()
    receipts = root / "receipts" / minor
    build = read_json(root / "receipts" / "build.json")
    cli = str(Path(sys.executable).with_name("pmp-toolkit.exe" if sys.platform == "win32" else "pmp-toolkit"))

    def command(args: list[str], filename: str, expected: int = 0) -> str:
        return run([cli, *args], project, receipts / filename, expected)

    version = command(["--version"], "version.txt").strip()
    require(version.split()[-1] == build["version"], "Wrong installed Toolkit version")
    config = read_json(project / "project.json")
    supplement = json.loads(command(["data", "verify", "--config", "preburst.json"], "preburst.json"))
    (profile,) = supplement["profiles"]
    require(
        supplement["status"] == "verified"
        and profile["distribution"] == "public"
        and profile["pack"]["profile"] == "bom-gsam-preburst"
        and profile["pack"]["pack_version"] == "1.3.1"
        and {r["reference"]["resource_id"] for r in profile["resources"]}
        == {
            f"gsam.preburst.{zone}.{h}h"
            for zone, hours in (("coastal", (24, 36, 48, 72, 96)), ("inland", (24, 36, 48, 72)))
            for h in hours
        },
        "Unexpected pre-burst inventory",
    )
    controls = complete_controls(project)
    inventory = {}
    histories = {}
    resources = {}
    for operation in ("verify", "status", "sources"):
        result = json.loads(command(["data", operation, "--config", "project.json"], f"data-{operation}.json"))
        require(result["status"] == "verified", f"Data {operation} did not verify")
        actual = {}
        for profile in result["profiles"]:
            pack = profile["pack"]
            name = pack["profile"]
            require(
                name in PROFILES
                and name not in actual
                and pack["pack_version"] == PACK
                and profile["distribution"] == "public",
                "Wrong installed profile or admission",
            )
            directory = project / config["data_root"] / PACK / name
            manifest_path = directory / "manifest.json"
            require(digest(manifest_path) == pack["manifest_sha256"], "Manifest identity differs")
            manifest = read_json(manifest_path)
            histories[name] = manifest["toolkit_versions"]
            refs = {}
            for resource in profile["resources"]:
                ref = resource["reference"]
                identifier = ref["resource_id"]
                require(identifier not in refs and ref["pack"] == pack, "Resource reference differs")
                refs[identifier] = ref["sha256"]
                if operation == "sources":
                    require(bool(resource["sources"]) and bool(resource["notices"]), "Missing source or notice")
                resources[identifier] = directory / resource["metadata"]["path"]
            actual[name] = {"pack": pack, "resources": refs}
        require(set(actual) == PROFILES, "Wrong installed profile set")
        require(sum(len(p["resources"]) for p in actual.values()) == RESOURCE_COUNT, "Wrong resource count")
        require(len(resources) == RESOURCE_COUNT, "Duplicate or missing resource IDs")
        if inventory:
            require(actual == inventory, "Data commands disagree")
        inventory = actual

    # Invented interior WA polygon; not a real catchment or source scientific fixture.
    # Pre-segment straight GDA94 edges (0.005 degrees or less) for a fixed area convention.
    west, south, east, north = 120.1017, -26.2023, 120.2983, -26.0017
    corners = [(west, south), (east, south), (east, north), (west, north), (west, south)]
    ring = [
        (x1 + (x2 - x1) * i / 50, y1 + (y2 - y1) * i / 50)
        for (x1, y1), (x2, y2) in zip(corners, corners[1:], strict=False)
        for i in range(50)
    ] + [corners[0]]
    polygon = project / "control.geojson"
    write_json(
        polygon,
        {
            "type": "FeatureCollection",
            "crs": {"type": "name", "properties": {"name": "EPSG:4283"}},
            "features": [{"type": "Feature", "properties": {}, "geometry": {"type": "Polygon", "coordinates": [ring]}}],
        },
    )
    require(pyogrio.read_info(polygon)["crs"] == "EPSG:4283", "Control CRS differs")
    x, y = Transformer.from_crs("EPSG:4283", "EPSG:9473", always_xy=True, allow_ballpark=False).transform(
        *zip(*ring, strict=True)
    )
    x = [value - x[0] for value in x]
    y = [value - y[0] for value in y]
    area = abs(math.fsum(x[i] * y[i + 1] - x[i + 1] * y[i] for i in range(len(x) - 1))) / 2e6

    # Independently sample native rectangular cell centres, without Toolkit's GIS/provider code.
    with rasterio.open(resources["bom.epw.annual"]) as grid:
        require(grid.crs.to_epsg() == 4283 and grid.dtypes[0] == "float64", "Unexpected EPW encoding")
        t = grid.transform
        require(t.b == t.d == 0 and t.a > 0 and t.e < 0, "Unexpected EPW grid orientation")
        require(
            grid.bounds.left < west < east < grid.bounds.right and grid.bounds.bottom < south < north < grid.bounds.top,
            "Control outside EPW grid",
        )
        cols = np.arange(grid.width)
        rows = np.arange(grid.height)
        cols = cols[(t.c + (cols + 0.5) * t.a >= west) & (t.c + (cols + 0.5) * t.a <= east)]
        rows = rows[(t.f + (rows + 0.5) * t.e >= south) & (t.f + (rows + 0.5) * t.e <= north)]
        require(len(rows) > 0 and len(cols) > 0, "No EPW control centres")
        values = grid.read(1, window=Window(int(cols[0]), int(rows[0]), len(cols), len(rows)), masked=True)
        require(not np.ma.getmaskarray(values).any() and bool(np.isfinite(values).all()), "Invalid EPW cells")
        epw = math.fsum(float(value) for value in values.flat) / values.size
        count = int(values.size)

    curves = read_json(resources["gsdm.dda"])["curves"]
    (curve,) = [item for item in curves if item["duration_minutes"] == 60 and item["terrain"] == "combined"]
    samples = curve["samples"]
    log_area = math.log10(area)
    require(0 < log_area < 3, "Control outside interior DDA area range")
    right = next(i for i, item in enumerate(samples) if item["log10_area_km2"] >= log_area)
    a, b = samples[right - 1], samples[right]
    raw = float(
        np.interp(
            log_area,
            [a["log10_area_km2"], b["log10_area_km2"]],
            [a["depth_mm"], b["depth_mm"]],
        )
    )
    adjusted = raw * (epw / 104.5)  # Explicit unit EAF; annual GSDM, one hour.
    rounded = math.floor(adjusted / 10 + 0.5) * 10
    args = [
        "assess-polygon",
        str(polygon),
        "--config",
        "project.json",
        "--method",
        "gsdm",
        "--season",
        "annual",
        "--duration-s",
        "3600",
    ]
    area_args = ["--area-evidence", "Invented release regression polygon"]
    result = json.loads(
        command(
            args + area_args + ["--eaf", "1", "--input-evidence", "Invented unit EAF", "--result-json", "result.json"],
            "polygon.json",
        )
    )["run"]
    (case,) = result["result"]["cases"]
    (depth,) = case["depths"]
    require(
        case["applicability"] == "applicable"
        and case["calculation"] == "computed"
        and case["review"] == "review_required"
        and depth["duration_s"] == 3600
        and depth["adopted_mm"] is None,
        "Expected a computed, applicable and unadopted GSDM case",
    )
    (observed_raw,) = depth["raw_depths"]
    require(math.isclose(result["catchment"]["area_km2"], area, rel_tol=1e-10, abs_tol=0), "Area differs")
    require(math.isclose(observed_raw["depth_mm"], raw, rel_tol=0, abs_tol=1e-9), "Raw depth differs")
    require(math.isclose(depth["adjusted_mm"], adjusted, rel_tol=0, abs_tol=1e-9), "Adjusted depth differs")
    require(depth["preliminary_rounded_mm"] == rounded, "Preliminary rounding differs")
    shutil.copy2(project / "result.json", receipts / "result.json")

    blocked = json.loads(command(args + area_args, "missing-input.json", 8))["run"]["result"]["cases"]
    require(
        len(blocked) == 1
        and blocked[0]["applicability"] == "applicable"
        and blocked[0]["calculation"] == "blocked"
        and not blocked[0]["depths"],
        "Missing elevation input did not retain a blocked, depth-free case",
    )
    write_json(
        receipts / "acceptance.json",
        {
            "status": "passed",
            "scope": "Installed public-data regression; not scientific or site adoption",
            "source_commit": build["source_commit"],
            "build_artifact_sha256": build["artifact_sha256"],
            "release_files": build["release_files"],
            "python": platform.python_version(),
            "platform": platform.platform(),
            "inventory": inventory,
            "complete_controls": controls,
            "historical_toolkit_versions": histories,
            "polygon_sha256": digest(polygon),
            "independent_area_km2": area,
            "independent_epw_mm": epw,
            "independent_epw_count": count,
            "independent_raw_mm": raw,
            "independent_adjusted_mm": adjusted,
            "independent_rounded_mm": rounded,
            "actual_depth": depth,
            "missing_input_exit": 8,
            "depth_abs_tolerance_mm": 1e-9,
            "area_rel_tolerance": 1e-10,
        },
    )
    print(f"PASS Windows {platform.python_version()}: two profiles, 36 resources, three methods and blocked case")


def read_acceptance(
    root: Path,
    run_id: str,
    artifact_name: str,
    candidate_sha: str,
    build_run_id: str,
    artifact_sha256: str,
    acceptance_digest: str,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    root.mkdir()
    archive_path = root / "acceptance.zip"
    expected = acceptance_digest.removeprefix("sha256:")
    require(bool(re.fullmatch(r"[0-9a-f]{64}", expected)), "Missing acceptance digest")
    artifact(run_id, artifact_name, archive_path, expected)
    # Only read known, flat release files and the three acceptance receipts from the same successful job.
    with zipfile.ZipFile(archive_path) as archive:
        build = json.loads(archive.read("receipts/build.json"))
        require(
            build["source_commit"] == candidate_sha
            and str(build["build_run_id"]) == build_run_id
            and build["artifact_sha256"] == artifact_sha256,
            "Acceptance does not match requested release",
        )
        data = json.loads(archive.read("receipts/datapack.json"))
        release = api(f"repos/{DATAPACK}/releases/tags/v{BUNDLE_VERSION}")
        tag = api(f"repos/{DATAPACK}/git/ref/tags/v{BUNDLE_VERSION}")["object"]
        require(
            release["immutable"] is True
            and release["draft"] is False
            and data["version"] == BUNDLE_VERSION
            and data["bundle"]["sha256"] == DATAPACK_SHA256
            and data["release_id"] == release["id"]
            and tag["type"] == "commit"
            and data["tag_commit"] == tag["sha"],
            "Wrong accepted Datapack release",
        )
        accepted = []
        for minor in ("3.11", "3.14"):
            receipt = json.loads(archive.read(f"receipts/{minor}/acceptance.json"))
            require(
                receipt["status"] == "passed"
                and receipt["python"].startswith(minor + ".")
                and receipt["source_commit"] == build["source_commit"]
                and receipt["build_artifact_sha256"] == build["artifact_sha256"]
                and receipt["release_files"] == build["release_files"],
                f"Missing matching Windows {minor} acceptance",
            )
            accepted.append(receipt)
        stage = root / "stage"
        stage.mkdir()
        version = build["version"]
        names = {
            "build-receipt.json",
            "SHA256SUMS.txt",
            f"pmp_toolkit-{version}-py3-none-any.whl",
            f"pmp_toolkit-{version}.tar.gz",
        }
        require(
            len(build["release_files"]) == 4 and {item["filename"] for item in build["release_files"]} == names,
            "Unexpected release inventory",
        )
        for record in build["release_files"]:
            name = record["filename"]
            require(
                name in {"build-receipt.json", "SHA256SUMS.txt"}
                or bool(re.fullmatch(r"pmp_toolkit-[0-9a-z.]+(?:-py3-none-any\.whl|\.tar\.gz)", name)),
                "Unexpected release asset",
            )
            (stage / name).write_bytes(archive.read(f"stage/{name}"))
            verify_file(stage / name, record["bytes"], record["sha256"])
    require(len(list(stage.iterdir())) == 4, "Expected four release files")
    return build, accepted


def draft(root: Path) -> None:
    require(
        os.environ["GITHUB_REPOSITORY"] == REPO and os.environ["GITHUB_REF"] == "refs/heads/main",
        "Draft creation requires main",
    )
    event = os.environ["GITHUB_EVENT_NAME"]
    if event == "workflow_run":
        source = trusted_main_ci()
        require(
            source["head_sha"] == os.environ["CANDIDATE_SHA"] and str(source["id"]) == os.environ["BUILD_RUN_ID"],
            "Draft must use the triggering CI build",
        )
    else:
        require(event == "workflow_dispatch", "Draft requires main dispatch or verified main CI")
    run_id = os.environ["GITHUB_RUN_ID"]
    build, accepted = read_acceptance(
        root,
        run_id,
        os.environ["ACCEPTANCE_ARTIFACT_NAME"],
        os.environ["CANDIDATE_SHA"],
        os.environ["BUILD_RUN_ID"],
        os.environ["ARTIFACT_SHA256"],
        os.environ["ACCEPTANCE_ARTIFACT_SHA256"],
    )
    stage = root / "stage"
    report = [
        f"## Automated release acceptance — {build['version']}",
        "",
        f"Exact candidate: {build['source_commit']}",
        f"Checked build: https://github.com/{REPO}/actions/runs/{build['build_run_id']}",
        f"Acceptance and retained environment/command receipts: https://github.com/{REPO}/actions/runs/{run_id}",
        f"Outer build ZIP SHA-256: {build['artifact_sha256']}",
        "",
        "Both Hydrology Datapack v1.4.0 selections and 36 resources verified on both interpreters.",
        "Independent invented GSDM polygon and blocked missing-input control passed; no engineering adoption.",
        "",
        "| Python | Platform | Adjusted depth (mm) | Preliminary rounded (mm) |",
        "|---|---|---:|---:|",
    ]
    for receipt in accepted:
        depth = receipt["actual_depth"]
        report.append(
            f"| {receipt['python']} | {receipt['platform']} | "
            f"{depth['adjusted_mm']:.12g} | {depth['preliminary_rounded_mm']} |"
        )
    report.extend(["", "Verified release files (SHA-256):"])
    report.extend(f"- {item['filename']}: {item['sha256']}" for item in build["release_files"])
    report.extend(["", "Publication is separate from installed acceptance."])
    # Record the passing acceptance even if the optional draft step later fails.
    comment = json.loads(
        subprocess.check_output(
            ["gh", "api", "--method", "POST", f"repos/{REPO}/issues/1/comments", "-f", "body=" + "\n".join(report)]
        )
    )
    print(f"Acceptance receipt: {comment['html_url']}")
    if os.environ["PREPARE_DRAFT"] != "true":
        return

    tag = f"v{build['version']}"
    require(bool(re.fullmatch(r"v[0-9]+(?:\.[0-9]+){2}\.dev[0-9]+", tag)), "Only development previews are supported")
    require(exact_tag(tag) is None, "Version tag already exists")
    require(
        not any(release["tag_name"] == tag for release in api(f"repos/{REPO}/releases?per_page=100")),
        "A release already exists for this tag; refuse to replace it",
    )
    if event == "workflow_run" and api(f"repos/{REPO}/git/ref/heads/main")["object"]["sha"] != build["source_commit"]:
        print("Superseded main CI; no draft.")
        return
    notes = (
        f"Development preview for exact reviewed commit {build['source_commit']}.\n\n"
        f"Checked build: https://github.com/{REPO}/actions/runs/{build['build_run_id']}\n\n"
        f"Windows 3.11/3.14 installed Hydrology Datapack v2 acceptance: https://github.com/{REPO}/actions/runs/{run_id}\n\n"
        "Compatible with Hydrology Datapack v1.4.0 (36 resources). "
        "Installed regression is not new scientific qualification or site-specific engineering adoption. "
        "Review the release disposition under issue #1 before publication."
    )
    subprocess.run(
        [
            "gh",
            "release",
            "create",
            tag,
            "--repo",
            REPO,
            "--target",
            build["source_commit"],
            "--draft",
            "--prerelease",
            "--title",
            f"PMP Toolkit {tag} — development preview",
            "--notes",
            notes,
            *[str(path) for path in ordered_files(stage)],
        ],
        check=True,
    )
    release = json.loads(
        subprocess.check_output(
            ["gh", "release", "view", tag, "--repo", REPO, "--json", "isDraft,isPrerelease,targetCommitish,tagName,url"]
        )
    )
    require(
        release["isDraft"]
        and release["isPrerelease"]
        and release["tagName"] == tag
        and release["targetCommitish"] == build["source_commit"],
        "Unexpected draft state or target",
    )
    require(exact_tag(tag) is None, "Unexpected version tag creation")
    downloaded = root / "downloaded"
    subprocess.run(
        ["gh", "release", "download", tag, "--repo", REPO, "--pattern", "*", "--dir", str(downloaded)],
        check=True,
    )
    require(
        sorted(path.name for path in downloaded.iterdir()) == sorted(path.name for path in stage.iterdir()),
        "Unexpected draft attachment set",
    )
    for record in build["release_files"]:
        verify_file(downloaded / record["filename"], record["bytes"], record["sha256"])
    print(f"Verified unpublished draft: {release['url']}")
    report.extend(["", f"Verified unpublished draft: {release['url']}"])
    subprocess.run(
        [
            "gh",
            "api",
            "--method",
            "PATCH",
            f"repos/{REPO}/issues/comments/{comment['id']}",
            "-f",
            "body=" + "\n".join(report),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
    )


if __name__ == "__main__":
    phase = sys.argv[1]
    directory = Path(sys.argv[2]).resolve()
    if phase == "prepare":
        prepare(directory)
    elif phase == "replay":
        replay(directory, sys.argv[3])
    elif phase == "check":
        check(directory, sys.argv[3])
    elif phase == "draft":
        draft(directory)
    else:
        raise ValueError(f"Unknown phase: {phase}")
