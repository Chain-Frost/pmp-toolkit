"""Replay the published Toolkit wheel with the two immutable GSAM profiles."""

from __future__ import annotations

import csv
import hashlib
import json
import math
import os
import platform
import re
import shutil
import subprocess
import sys
import sysconfig
import urllib.request
from importlib import metadata
from pathlib import Path

TOOLKIT = "Chain-Frost/pmp-toolkit"
DATAPACK = "Chain-Frost/hydrology-datapack"
PROFILE_PINS = (
    ("v1.3.0", "1.2.0", "complete", "4a65214dd7181972a2d942f27505428d63e5b3a8e91f9fba21305aeff1bed94a", 27),
    ("v1.3.1", "1.3.1", "bom-gsam-preburst", "2198c6f150a07ee496d4f1a5825b1e8ac8225aca1caea9c02272262a90bf9ab6", 9),
)
PYRORB = "26.12.28.2"
HOUR = 3600


def require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def identity(path: Path) -> dict[str, str | int]:
    with path.open("rb") as stream:
        sha256 = hashlib.file_digest(stream, "sha256").hexdigest()
    return {"name": path.name, "bytes": path.stat().st_size, "sha256": sha256}


def github_json(api_path: str):
    request = urllib.request.Request(
        f"https://api.github.com/repos/{api_path}",
        headers={"Accept": "application/vnd.github+json"},
    )
    with urllib.request.urlopen(request, timeout=60) as stream:
        return json.load(stream)


def release(repo: str, tag: str):
    details = github_json(f"{repo}/releases/tags/{tag}")
    require(
        details["tag_name"] == tag and details["immutable"] is True and not details["draft"],
        f"Expected a published immutable release at {repo}/{tag}",
    )
    return details


def acquire(repo: str, release_record, name: str, root: Path, *, pinned: str | None = None) -> dict[str, str | int]:
    (asset,) = (asset for asset in release_record["assets"] if asset["name"] == name)
    digest = asset["digest"]
    require(bool(re.fullmatch(r"sha256:[0-9a-f]{64}", digest)), f"No GitHub asset digest: {name}")
    sha256 = digest.removeprefix("sha256:")
    require(pinned is None or sha256 == pinned, f"Published asset differs from the reviewed pin: {name}")
    url = f"https://github.com/{repo}/releases/download/{release_record['tag_name']}/{name}"
    path = root / name
    with urllib.request.urlopen(url, timeout=90) as source, path.open("xb") as destination:
        shutil.copyfileobj(source, destination)
    actual = identity(path)
    require(actual == {"name": name, "bytes": asset["size"], "sha256": sha256}, f"Asset bytes differ: {name}")
    return actual


def write_json(path: Path, value: object) -> None:
    path.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def prepare(root: Path, toolkit_tag: str) -> None:
    require(bool(re.fullmatch(r"v[0-9]+(?:\.[0-9]+){2,3}", toolkit_tag)), "Use a stable Toolkit release tag")
    root.mkdir()
    evidence = root / "evidence"
    evidence.mkdir()
    version = toolkit_tag.removeprefix("v")
    published = release(TOOLKIT, toolkit_tag)
    require(not published["prerelease"], "Expected a standard Toolkit release")
    tag = github_json(f"{TOOLKIT}/git/ref/tags/{toolkit_tag}")["object"]
    require(tag["type"] == "commit", "Expected the release tag to point directly at its checked commit")
    wheel = acquire(TOOLKIT, published, f"pmp_toolkit-{version}-py3-none-any.whl", root)
    receipt = acquire(TOOLKIT, published, "build-receipt.json", root)
    build = json.loads((root / "build-receipt.json").read_bytes())
    require(
        build["source_commit"] == tag["sha"]
        and build["build_version"] == version
        and any(
            asset == {"filename": wheel["name"], "bytes": wheel["bytes"], "sha256": wheel["sha256"]}
            for asset in build["distributions"]
        ),
        "Toolkit wheel and commit do not match the published build receipt",
    )
    profiles = []
    for pack_tag, pack_version, profile, index_sha256, count in PROFILE_PINS:
        published = release(DATAPACK, pack_tag)
        stem = f"hydrology-datapack-{pack_version}-{profile}"
        index = acquire(DATAPACK, published, f"{stem}.index.json", root, pinned=index_sha256)
        contents = json.loads((root / f"{stem}.index.json").read_bytes())
        archive = acquire(DATAPACK, published, f"{stem}.zip", root, pinned=contents["asset"]["sha256"])
        require(contents["asset"] == archive, f"Detached index does not identify {stem}.zip")
        profiles.append(
            {
                "release": pack_tag,
                "version": pack_version,
                "profile": profile,
                "index": index,
                "archive": archive,
                "manifest_sha256": contents["manifest_sha256"],
                "resource_count": count,
            }
        )
    write_json(
        evidence / "inputs.json",
        {
            "toolkit_tag": toolkit_tag,
            "toolkit_commit": tag["sha"],
            "toolkit_wheel": wheel,
            "toolkit_build_receipt": receipt,
            "profiles": profiles,
        },
    )

    requirement = str(root / str(wheel["name"])) + "[models]"
    wheelhouse = root / "wheelhouse"
    subprocess.run(
        [
            sys.executable,
            "-m",
            "pip",
            "download",
            "--only-binary=:all:",
            "--dest",
            str(wheelhouse),
            requirement,
            f"pyrorb=={PYRORB}",
        ],
        check=True,
    )
    write_json(evidence / "wheelhouse.json", [identity(path) for path in sorted(wheelhouse.glob("*.whl"))])
    subprocess.run([sys.executable, "-m", "venv", str(root / "venv")], check=True)
    python = root / "venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    pip = [str(python), "-I", "-m", "pip", "--isolated"]
    subprocess.run(
        [
            *pip,
            "install",
            "--no-index",
            "--only-binary=:all:",
            "--find-links",
            str(wheelhouse),
            "--report",
            str(evidence / "pip-install.json"),
            requirement,
            f"pyrorb=={PYRORB}",
        ],
        cwd=root,
        check=True,
    )
    subprocess.run([*pip, "check"], cwd=root, check=True)
    subprocess.run([str(python), "-I", str(Path(__file__).resolve()), "check", str(root)], cwd=root, check=True)


def reject_network(event: str, _: tuple[object, ...]) -> None:
    if event.startswith("socket."):
        raise RuntimeError("Network operation during offline replay")


def pack_checks(root: Path, inputs):
    from pmp_toolkit.data.contract import TrustedIndex
    from pmp_toolkit.data.installer import install_pack
    from pmp_toolkit.data.registry import Registry, RegistrySet

    selections = []
    inventories = []
    seen: set[str] = set()
    for profile in inputs["profiles"]:
        index_record = profile["index"]
        archive_record = profile["archive"]
        index = TrustedIndex(root / index_record["name"], index_record["sha256"])
        archive = root / archive_record["name"]
        data_root = root / profile["profile"]
        install_pack(index, archive, data_root)
        registry = Registry(data_root, index)
        registry.verify()
        identifiers = registry.resource_ids()
        require(
            registry.pack.pack_version == profile["version"]
            and registry.pack.profile == profile["profile"]
            and registry.pack.manifest_sha256 == profile["manifest_sha256"]
            and registry.distribution == "public"
            and len(identifiers) == profile["resource_count"]
            and seen.isdisjoint(identifiers),
            f"Unexpected installed profile: {profile['profile']}",
        )
        seen.update(identifiers)
        resources = {name: registry.reference(name).sha256 for name in identifiers}
        sources, notices = registry.source_records(identifiers)
        require(bool(sources) and all(text.strip() for text in notices.values()), "Missing source notice")
        selections.append(RegistrySet((registry,)))
        inventories.append({"profile": profile["profile"], "resources": resources, "source_ids": sorted(sources)})
    require(
        {name for name in seen if name.startswith("gsam.preburst.")}
        == {
            f"gsam.preburst.{zone}.{duration}h"
            for zone, durations in (("coastal", (24, 36, 48, 72, 96)), ("inland", (24, 36, 48, 72)))
            for duration in durations
        },
        "Unexpected GSAM antecedent inventory",
    )
    burst, antecedent = selections
    return burst, antecedent, inventories


def storm_checks(root: Path, burst, antecedent) -> dict[str, object]:
    from pyrorb.rorb_codec import parse_direct_design_stm

    from pmp_toolkit.core.models import Method, SeasonKind
    from pmp_toolkit.rainfall.design import generate_design_storm
    from pmp_toolkit.rainfall.model_exports import ParentGrossTarget, render_rorb_stm, render_tuflow_csv
    from pmp_toolkit.workflow import DepthKind, StormRequest

    request = StormRequest(
        method=Method.GSAM,
        season=SeasonKind.ANNUAL,
        area_km2=100,
        duration_s=24 * HOUR,
        timestep_s=3 * HOUR,
        gross_depth_mm=600,
        pattern_id="avm",
        depth_kind=DepthKind.HISTORICAL,
        depth_reference="Hypothetical 24 h burst",
        eligibility_reference="Assumed ordinary Coastal site for replay",
        zone="coastal",
    )
    limits = tuple(
        ParentGrossTarget("A", "historical", f"Hypothetical {hours} h limit", hours * HOUR, 100, depth)
        for hours, depth in ((36, 650), (48, 680))
    )

    def storm(selected_limits: tuple[ParentGrossTarget, ...]):
        return generate_design_storm(
            request,
            burst,
            event_id="A",
            mode="complete_storm",
            preburst_registries=antecedent,
            spatial_basis="uniform",
            limits=selected_limits,
            basis_reference="Hypothetical same-area comparison for replay",
        )

    result = storm(limits)
    assessment = result.consistency
    if assessment is None:
        raise RuntimeError("Complete-storm consistency is absent")
    gross = result.for_export()
    edges = tuple(range(0, 58 * HOUR, 3 * HOUR))
    require(gross.time_edges_seconds == edges, "Complete storm clock differs from the 57 h control")
    depths = gross.subareas[0].depths_mm
    require(
        (len(gross.subareas), gross.subareas[0].subarea_id, gross.total_area_km2) == (1, "A", 100),
        "Complete storm does not retain the checked partition",
    )
    for observed, expected in (
        (assessment.storm.preburst.mean_depth_mm, 93.36),
        (result.burst.mean_depth_mm, 600),
        (gross.mean_depth_mm, 693.36),
        (gross.total_volume_m3, 69_336_000),
    ):
        require(math.isclose(observed, expected, rel_tol=1e-12, abs_tol=0), f"Expected {expected}; got {observed}")
    require(depths[-8:] == result.burst.subareas[0].depths_mm, "Complete storm altered the burst")
    expected_peaks = ((36, 641.10), (48, 673.98))
    require(len(assessment.checks) == len(expected_peaks), "Unexpected longer-duration scope")
    for check, (hours, expected) in zip(assessment.checks, expected_peaks, strict=True):
        require(
            check.duration_seconds == hours * HOUR
            and check.status == "below_limit"
            and math.isclose(check.peak.depth_mm, expected, rel_tol=1e-12, abs_tol=0),
            f"Longer-duration bound differs for {hours} h",
        )

    try:
        storm(limits[:1]).for_export()
    except ValueError as exc:
        require("172800s missing_limit" in str(exc), f"Unexpected export refusal: {exc}")
    else:
        raise RuntimeError("Export accepted with missing 48 h limit")

    stm = root / "evidence" / "complete.stm"
    render_rorb_stm(gross, ("A",), len(depths), title="Hypothetical Coastal 24 h control").write_stm(stm)
    model = parse_direct_design_stm(stm.read_bytes()).model
    require(
        model.start_increment == 0
        and model.calculation_increments == len(depths)
        and model.timestep_hours == 3
        and tuple(map(float, model.interval_depths_mm)) == depths,
        "Reopened RORB STM changed the rainfall or clock",
    )
    tuflow = root / "evidence" / "complete.csv"
    render_tuflow_csv(gross, (("A", "Rain_A"),)).write_csv(tuflow)
    with tuflow.open(newline="", encoding="utf-8") as stream:
        rows = csv.reader(stream)
        require(next(rows) == ["Time_hours", "Rain_A"], "Unexpected TUFLOW CSV header")
        actual = [(float(hours), float(depth)) for hours, depth in rows]
    expected_rows = [(0, 0), *zip((seconds / HOUR for seconds in edges[1:]), depths, strict=True)]
    if depths[-1] > 0:
        expected_rows.append((60, 0))
    require(actual == expected_rows, "Reopened TUFLOW CSV changed the rainfall or clock")

    return {
        "duration_hours": edges[-1] / HOUR,
        "timestep_hours": 3,
        "antecedent_mm": assessment.storm.preburst.mean_depth_mm,
        "burst_mm": result.burst.mean_depth_mm,
        "complete_mm": gross.mean_depth_mm,
        "complete_m3": gross.total_volume_m3,
        "peaks_mm": {str(check.duration_seconds // HOUR): check.peak.depth_mm for check in assessment.checks},
        "missing_limit_export_refused": True,
        "reopened_rorb": identity(stm),
        "reopened_tuflow": identity(tuflow),
    }


def check(root: Path) -> None:
    sys.addaudithook(reject_network)
    import pmp_toolkit

    evidence = root / "evidence"
    inputs = json.loads((evidence / "inputs.json").read_bytes())
    require(sys.prefix != sys.base_prefix, "Expected a fresh virtual environment")
    require(
        pmp_toolkit.__file__ is not None
        and Path(pmp_toolkit.__file__).resolve().is_relative_to(Path(sysconfig.get_path("purelib")).resolve()),
        "Toolkit must be imported from the installed wheel",
    )
    version = metadata.version("pmp-toolkit")
    require(version == inputs["toolkit_tag"].removeprefix("v"), "Wrong Toolkit version")
    require(metadata.version("pyrorb") == PYRORB, "Wrong PyRORB version")
    burst, antecedent, inventories = pack_checks(root, inputs)
    result = {
        "python": platform.python_version(),
        "platform": sys.platform,
        "toolkit_version": version,
        "pyrorb_version": PYRORB,
        "inventories": inventories,
        "hypothetical_coastal_24h": storm_checks(root, burst, antecedent),
    }
    write_json(evidence / "replay.json", result)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    phase, target, *options = sys.argv[1:]
    directory = Path(target).resolve()
    if phase == "prepare":
        (toolkit_tag,) = options
        prepare(directory, toolkit_tag)
    elif phase == "check" and not options:
        check(directory)
    else:
        raise SystemExit("Use 'prepare WORKDIR TOOLKIT_TAG' or 'check WORKDIR'")
