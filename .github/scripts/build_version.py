"""Offline Hatch version source and Perth calendar release allocator."""

import re
import subprocess
import tomllib
from datetime import date, datetime, timedelta, timezone
from email.parser import BytesHeaderParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MARKER = ".github/release-base"


def _git(root: Path, *args: str) -> str:
    return subprocess.check_output(["git", *args], cwd=root, text=True, stderr=subprocess.PIPE).strip()


def calendar_version(timestamp: int, tags: list[str], current: list[str]) -> str:
    """Allocate from the Perth commit date and tags, reusing a tagged checkout."""
    day = datetime.fromtimestamp(timestamp, timezone(timedelta(hours=8))).date()
    revision = 0
    existing = []
    for tag in tags:
        if re.fullmatch(r"v[0-9]+(?:\.[0-9]+){2}(?:\.dev[0-9]+)?", tag):
            continue
        match = re.fullmatch(r"v([1-9][0-9])\.([1-9][0-9]?)\.([1-9][0-9]?)\.([1-9][0-9]*)", tag)
        if match is None:
            raise RuntimeError(f"Unexpected release tag {tag}")
        year, month, number, counter = map(int, match.groups())
        day, revision = max((day, revision), (date(2000 + year, month, number), counter))
        if tag in current:
            existing.append(tag[1:])
    if len(existing) > 1:
        raise RuntimeError("Multiple calendar tags on one commit")
    if existing:
        return existing[0]
    return f"{day.year % 100}.{day.month}.{day.day}.{revision + 1}"


def release_version(root: Path) -> str:
    """Allocate a release only from a complete first-parent history."""
    marker = root / MARKER
    project = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    if "version" in project:
        if marker.exists():
            raise RuntimeError("Refusing to allocate a second version from a stamped checkout")
        return str(project["version"])
    base = marker.read_text(encoding="utf-8").strip()
    if base != "calendar" and not re.fullmatch(r"[0-9]+(?:\.[0-9]+){2}(?:\.dev[0-9]+)?", base):
        raise RuntimeError("Invalid release base")
    if _git(root, "rev-parse", "--is-shallow-repository") != "false":
        raise RuntimeError("Full history required")
    if base == "calendar":
        return calendar_version(
            int(_git(root, "show", "-s", "--format=%ct", "HEAD")),
            _git(root, "tag", "--list", "v[0-9]*").splitlines(),
            _git(root, "tag", "--points-at", "HEAD").splitlines(),
        )
    if ".dev" in base:
        return base
    anchor = _git(root, "log", "--first-parent", "-1", "--format=%H", "--", MARKER)
    if not anchor:
        raise RuntimeError("Missing release base commit")
    distance = int(_git(root, "rev-list", "--first-parent", "--count", f"{anchor}..HEAD"))
    series, patch = base.rsplit(".", 1)
    return f"{series}.{int(patch) + distance}"


def distribution_version(root: Path = ROOT) -> str:
    """Identify source installs at build time. Installed wheels never invoke Git."""
    if not (root / MARKER).exists() and (root / "PKG-INFO").is_file():
        # Rebuilding an unpacked source distribution must reproduce its original metadata.
        with (root / "PKG-INFO").open("rb") as stream:
            metadata = BytesHeaderParser().parse(stream)
        if metadata.get("Name") != "pmp-toolkit" or not metadata.get("Version"):
            raise ValueError("Missing PMP Toolkit source distribution identity")
        return str(metadata["Version"])
    if not (root / ".git").exists():
        return "0+unknown"
    try:
        commit = _git(root, "rev-parse", "--verify", "HEAD")
        dirty = bool(_git(root, "status", "--porcelain", "--untracked-files=normal"))
        if _git(root, "rev-parse", "--is-shallow-repository") == "true":
            base, suffix = "0", ".shallow"
        else:
            base, suffix = release_version(root), ""
    except (OSError, subprocess.CalledProcessError):
        return "0+unknown"
    return f"{base}+g{commit[:12]}{suffix}" + (".dirty" if dirty else "")
