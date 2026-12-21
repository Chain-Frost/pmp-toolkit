"""Exercise the installed PR wheel with the release oracle, without drafting a release."""

import math
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from contextlib import chdir
from importlib.metadata import version
from pathlib import Path

import release_acceptance as oracle


def check_wa(project: Path) -> None:
    """Fixed synthetic 100 km² control inside the published WA transition."""
    import numpy as np
    from pyogrio.raw import write
    from shapely.geometry import box

    west, south = -737945.0011270347, -3352128.824218696
    polygon = box(west, south, west + 10000, south + 10000)
    write(
        project / "wa.gpkg",
        np.array([polygon.wkb], dtype=object),
        [],
        [],
        driver="GPKG",
        layer="control",
        geometry_type="Polygon",
        crs="EPSG:9473",
    )
    cli = str(Path(sys.executable).with_name("pmp-toolkit.exe" if sys.platform == "win32" else "pmp-toolkit"))
    oracle.run(
        [
            cli,
            "assess-polygon",
            "wa.gpkg",
            "--wa-transition",
            "--config",
            "project.json",
            "--area-evidence",
            "Constructed WA interior control",
            "--duration-s",
            "86400",
            "--result-json",
            "wa.json",
        ],
        project,
        project / "wa-output.json",
        expected=8,
    )
    cases = {case["method"]: case for case in oracle.read_json(project / "wa.json")["payload"]["cases"]}
    coastal, inland = cases["gtsmr"], cases["gsam"]
    oracle.require(coastal["zone_id"] == "coastal" and coastal["calculation"] == "computed", "Coastal GTSMR blocked")
    (depth,) = coastal["depths"]
    # Independent forward projection selected 375 centres in each pinned v1.2 grid.
    adjusted = 1327 * (72.59742632 / 120) * 0.7 * 1.0903787733333334
    oracle.require(
        depth["duration_s"] == 86400
        and depth["raw_depths"][0]["depth_mm"] == 1327
        and math.isclose(depth["adjusted_mm"], adjusted, rel_tol=1e-12)
        and depth["preliminary_rounded_mm"] == 610
        and depth["adopted_mm"] is None,
        "WA Coastal GTSMR control changed",
    )
    oracle.require(inland["calculation"] == "blocked" and not inland["depths"], "Unqualified Inland GSAM")
    print("PASS WA Coastal GTSMR 610 mm preliminary, Inland GSAM blocked")


def main() -> None:
    (wheel,) = Path("dist").glob("*.whl")
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "receipts" / "3.14").mkdir(parents=True)
        oracle.write_json(
            root / "receipts" / "build.json",
            {
                "source_commit": commit,
                "version": version("pmp-toolkit"),
                "artifact_sha256": oracle.digest(wheel),
                "release_files": [oracle.identity(wheel)],
            },
        )
        project = root / "project"
        downloads = project / "downloads"
        downloads.mkdir(parents=True)
        shutil.copy2(oracle.CONFIG, project / "project.json")
        bundle = root / oracle.DATAPACK_DOWNLOAD
        url = f"https://github.com/{oracle.DATAPACK}/releases/download/v{oracle.PACK}/{bundle.name}"
        with urllib.request.urlopen(url, timeout=120) as response, bundle.open("xb") as output:
            shutil.copyfileobj(response, output)
        oracle.require(oracle.digest(bundle) == oracle.DATAPACK_SHA256, "Datapack pin differs")
        with zipfile.ZipFile(bundle) as package:
            for suffix in ("index.json", "zip"):
                name = f"hydrology-datapack-{oracle.PACK}-complete.{suffix}"
                with package.open(f"toolkit/{name}") as source, (downloads / name).open("xb") as target:
                    shutil.copyfileobj(source, target)
        with chdir(project):
            oracle.check(root, "3.14")
            check_wa(project)
        receipt = oracle.read_json(root / "receipts" / "3.14" / "acceptance.json")
        print(commit, receipt["actual_depth"], receipt["missing_input_exit"])


if __name__ == "__main__":
    main()
