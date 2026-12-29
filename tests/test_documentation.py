"""Check local documentation against the checkout without network or project data."""

import json
import re
import shlex
import subprocess
import sys
from pathlib import Path
from urllib.parse import unquote, urlsplit

import pytest

from pmp_toolkit._arguments import create_parser

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
GUIDES = sorted((*ROOT.glob("*.md"), *DOCS.rglob("*.md"), *ROOT.glob("examples/*.md")))


def headings(page: Path) -> set[str]:
    titles = re.findall(r"^#{1,6} (.+)$", page.read_text(encoding="utf-8-sig"), re.MULTILINE)
    return {re.sub(r"[^\w -]", "", title.lower()).replace(" ", "-") for title in titles}


@pytest.mark.parametrize("page", GUIDES, ids=[str(page.relative_to(ROOT)) for page in GUIDES])
def test_local_links(page: Path) -> None:
    source = page.read_text(encoding="utf-8-sig")
    for match in re.finditer(r"\]\(([^\s)]+)\)", source):
        href = match.group(1)
        url = urlsplit(href)
        if url.scheme or url.netloc:
            continue
        target = page.parent / unquote(url.path) if url.path else page
        assert target.exists(), (page, href)
        if url.fragment and target.suffix == ".md":
            assert unquote(url.fragment) in headings(target), (page, href)


@pytest.mark.parametrize("name", ["CLI", "API", "PRACTICAL_WORKFLOW", "INSTALL", "DATAPACK"])
def test_guide_examples(name: str) -> None:
    page = DOCS / f"{name}.md"
    source = page.read_text(encoding="utf-8")
    if name == "DATAPACK":
        source = source.split("## Install Datapack v1.2", 1)[0]  # Later sections replay historical releases.
    parser = create_parser()
    for block in re.findall(r"^```python\n(.*?)^```", source, re.MULTILINE | re.DOTALL):
        compile(block, str(page), "exec")
    commands = re.findall(r"^\s*pmp-toolkit (.+)$", source.replace("\\\n", " "), re.MULTILINE)
    if name == "CLI":
        assert commands
    for command in commands:
        args = shlex.split(command.split(" >")[0])
        if args not in (["--version"], ["--help"]):
            parser.parse_args(args)


def test_current_data_instructions() -> None:
    data = (DOCS / "DATAPACK.md").read_text(encoding="utf-8")
    current = data.split("## Use Datapack ", 1)[1].split("\n## ", 1)[0]
    release = current.splitlines()[0].removeprefix("v")
    assert f"/v{release}/hydrology-datapack-{release}-complete.zip" in current
    for config in ("project.json", "preburst.json"):
        assert f"pmp-toolkit data verify --config {config}" in current


def test_generate_example_inputs(tmp_path: Path) -> None:
    from pmp_toolkit.core.codec import request_from_json

    polygon = tmp_path / "control.geojson"
    request = tmp_path / "gsam.json"
    for script, output in (("make_gsdm_control.py", polygon), ("gsam_arithmetic.py", request)):
        subprocess.run([sys.executable, ROOT / "examples" / script, output], cwd=tmp_path, check=True)
    geometry = json.loads(polygon.read_text(encoding="utf-8"))
    assert geometry["crs"]["properties"]["name"] == "EPSG:4283"
    ring = geometry["features"][0]["geometry"]["coordinates"][0]
    assert len(ring) == 201 and ring[0] == ring[-1]
    assert request_from_json(request.read_text(encoding="utf-8")).durations_s == (86400,)
