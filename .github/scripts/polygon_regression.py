"""Exercise the installed PR wheel with the release oracle, without drafting a release."""

import math
import shutil
import subprocess
import sys
import tempfile
import urllib.request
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


def check_qld(project: Path) -> None:
    """Exercise native factors separately from geographic eligibility or adoption."""
    from pyproj import Transformer
    from shapely.geometry import box
    from shapely.ops import transform

    from pmp_toolkit.data.config import read_project_config
    from pmp_toolkit.data.raster import RasterCoverageError
    from pmp_toolkit.methods import gtsmr

    registries = read_project_config(project / "project.json").open_registries()
    to_grid = Transformer.from_crs(9473, 4283, always_xy=True)

    def calculate(west: float, south: float) -> gtsmr.RegistryCalculation:
        square = box(west, south, west + 10000, south + 10000).segmentize(50)
        return gtsmr.calculate_from_registry(
            registries,
            gtsmr.TableKind.COASTAL_ANNUAL,
            square.area / 1e6,
            wkt=transform(to_grid.transform, square).wkt,
            crs="EPSG:4283",
            durations_s=(86400,),
        )

    # Independently forward-project native cell centres into each 100 km² square.
    result = calculate(1510972.3970667212, -2196583.731940132)
    expected = (94.40933588405797, 1.0, 1.1812381449275362)
    for receipt, mean in zip(result.grid_means, expected, strict=True):
        oracle.require(
            receipt.centre_count == 345 and math.isclose(receipt.mean, mean, rel_tol=1e-12),
            "Queensland grid selection changed",
        )
    (depth,) = result.preliminary.depths
    oracle.require(
        depth.duration_s == 86400
        and depth.raw_depths[0].depth_mm == 1327
        and math.isclose(depth.adjusted_mm, 1327 * expected[0] / 120 * expected[2], rel_tol=1e-12)
        and depth.preliminary_rounded_mm == 1230
        and depth.adopted_mm is None,
        "Queensland annual GTSMR control changed",
    )
    try:
        calculate(1547231.5813549876, -2156030.206249253)
    except RasterCoverageError as error:
        oracle.require((error.centre_count, error.nodata_count) == (344, 248), "Queensland EPW mask changed")
    else:
        raise RuntimeError("Partial Queensland EPW coverage supplied a depth")
    print("PASS Queensland GTSMR 1230 mm preliminary and incomplete EPW refusal")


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
        bundle = root / oracle.DATAPACK_DOWNLOAD
        url = f"https://github.com/{oracle.DATAPACK}/releases/download/v{oracle.BUNDLE_VERSION}/{bundle.name}"
        with urllib.request.urlopen(url, timeout=120) as response, bundle.open("xb") as output:
            shutil.copyfileobj(response, output)
        oracle.extract_distribution(bundle, project)
        with chdir(project):
            oracle.check(root, "3.14")
            check_wa(project)
            check_qld(project)
        receipt = oracle.read_json(root / "receipts" / "3.14" / "acceptance.json")
        print(commit, receipt["actual_depth"], receipt["missing_input_exit"])


if __name__ == "__main__":
    main()
