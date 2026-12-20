"""Exercise the installed PR wheel with the release oracle, without drafting a release."""

import shutil
import subprocess
import tempfile
import urllib.request
import zipfile
from contextlib import chdir
from importlib.metadata import version
from pathlib import Path

import release_acceptance as oracle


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
        receipt = oracle.read_json(root / "receipts" / "3.14" / "acceptance.json")
        print(commit, receipt["actual_depth"], receipt["missing_input_exit"])


if __name__ == "__main__":
    main()
