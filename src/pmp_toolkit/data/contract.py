"""Hydrology Datapack v2 contract shared by preparation tools and offline consumers."""

# Sustainable Use License 1.0. Canonical source: Chain-Frost/hydrology-datapack tools/contract.py.
# Includes runtime checks from Chain-Frost/pmp-toolkit at 86ea7fe.

import hashlib
import json
import math
import re
import stat
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import IO, Literal, NotRequired, TypedDict, cast

from jsonschema import Draft202012Validator, ValidationError, exceptions
from packaging.version import InvalidVersion, Version

# Preparation uses the repository schema tree. Toolkit bundles the two envelope schemas.
_MODULE_ROOT = Path(__file__).resolve().parent
SCHEMAS = (_MODULE_ROOT.parent if __package__ == "tools" else _MODULE_ROOT) / "schemas"
# Leave headroom below the hosted limit and Python's ZIP64 threshold.
MAX_ASSET = 1900 * 1024**2
MAX_INDEX = 16 * 1024
MAX_MANIFEST = 4 * 1024**2
MAX_MEMBERS = 1024
NOTICE_INDEX = "THIRD_PARTY_NOTICES.md"
MANIFEST_NAME = "manifest.json"
INSTALL_RECEIPT = "installed-index.json"
BOOTSTRAP_TOOLKIT_VERSION = "0.0.0.dev0"
_COMPONENT = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*")
_DEVICE = re.compile(r"CON|PRN|AUX|NUL|COM[0-9]|LPT[0-9]", re.IGNORECASE)


class PackError(ValueError):
    """A pack failed validation."""


class MissingResource(PackError):
    """A requested local pack or resource is absent."""


class IncompatibleResource(PackError):
    """The requested version, schema or composition is unsupported."""


class AmbiguousResource(PackError):
    """Explicit selection is required."""


class NotAdmitted(PackError):
    """The pack is not admitted for the requested use."""


class Digest(TypedDict):
    """Record a file byte count and SHA-256."""

    bytes: int
    sha256: str


class Asset(Digest):
    """Identify a named distribution archive and its digest."""

    name: str


class Index(TypedDict):
    """Bind a profile archive and manifest in a detached transport v2 index."""

    schema_version: int
    pack_version: str
    profile: str
    asset: Asset
    manifest_sha256: str


class Source(TypedDict):
    """Identify an original resource source and its notice."""

    notice: str
    publisher: str
    rightsholder: str
    title: str
    edition: str
    official_url: str
    acquisition_id: str
    original_name: str
    sha256: str


class Conversion(TypedDict):
    """Record the procedure and operator responsible for resource preparation."""

    operator: str
    method: str
    tool: str
    version: str


class Decision(TypedDict):
    """Record the evidence for a resource disposition."""

    status: str
    reviewer: str


class Rights(Decision):
    """Record a source rights decision for the prepared resource."""

    basis: str
    date: str


class Verification(Decision):
    """Record the resource verification decision and bound evidence file."""

    evidence: str
    date: str
    tolerance: str
    known_limitations: str


class Resource(TypedDict):
    """Bind a prepared resource to its schema, source and evidence."""

    id: str
    version: str
    schema: str
    path: str
    format: str
    layer: NotRequired[str]
    crs: NotRequired[str]
    source_ids: list[str]
    conversion: Conversion
    locator: str
    units: str
    precision: str
    uncertainty: str
    coverage: str
    interpolation: str
    rights: Rights
    verification: Verification


class Manifest(TypedDict):
    """Describe the complete contents and provenance of a transport v2 profile."""

    schema_version: int
    pack_version: str
    profile: str
    distribution: str
    toolkit_versions: list[str]
    files: dict[str, Digest]
    sources: dict[str, Source]
    resources: list[Resource]


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise PackError(f"Duplicate JSON key: {key}")
        result[key] = value
    return result


def _reject_constant(value: str) -> object:
    raise PackError(f"Invalid JSON constant: {value}")


def _finite_float(value: str) -> float:
    result = float(value)
    if not math.isfinite(result):
        raise PackError("JSON number exceeds finite floating-point range")
    return result


def read_json(data: bytes) -> object:
    """Decode strict UTF-8 JSON with unique keys and finite numbers."""
    try:
        return json.loads(
            data.decode("utf-8"),
            object_pairs_hook=_unique_object,
            parse_constant=_reject_constant,
            parse_float=_finite_float,
        )
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError) as exc:
        raise PackError(f"Invalid UTF-8 JSON: {exc}") from exc


def json_bytes(value: object) -> bytes:
    """Encode a JSON value using the canonical pack serialization."""
    return (json.dumps(value, sort_keys=True, indent=2, ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8")


def read_limited(path: Path, limit: int) -> bytes:
    """Read file bytes within the specified byte limit."""
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise PackError(f"Metadata exceeds its byte limit: {path.name}")
    return data


@lru_cache(maxsize=2)
def _validated_schema(data: bytes) -> dict[str, object]:
    """Reuse only the parsed, meta-validated bundled schema, not pack validation."""
    schema = cast(dict[str, object], read_json(data))
    Draft202012Validator.check_schema(schema)
    return schema


def _validate(data: bytes, kind: Literal["index", "manifest"]) -> object:
    value = read_json(data)
    schema = _validated_schema((SCHEMAS / f"{kind}-v2.json").read_bytes())
    validator = Draft202012Validator(schema, format_checker=Draft202012Validator.FORMAT_CHECKER)
    # The jsonschema stubs incompletely type these two runtime interfaces.
    # Preserve jsonschema.validate's diagnostic selection.
    iter_errors = cast(
        Callable[[object], Iterable[ValidationError]],
        validator.iter_errors,  # pyright: ignore[reportUnknownMemberType]
    )
    select_error = cast(
        Callable[[Iterable[ValidationError]], ValidationError | None],
        exceptions.best_match,  # pyright: ignore[reportUnknownMemberType]
    )
    error = select_error(iter_errors(value))
    if error is not None:
        raise PackError(f"{kind} v2 at {error.json_path}: {error.message}") from error
    return value


def asset_name(version: str, profile: str) -> str:
    """Build the versioned archive filename for a profile."""
    return f"hydrology-datapack-{version}-{profile}.zip"


def _check_profile(profile: str) -> None:
    if _DEVICE.fullmatch(profile.split(".")[0]):
        raise PackError("Profile name is reserved on Windows")


def _check_integer(value: int, context: str) -> None:
    # JSON Schema considers 1.0 an integer. The wire format uses integer tokens.
    if type(value) is not int:
        raise PackError(f"Expected a JSON integer for {context}")


def parse_index(data: bytes) -> Index:
    """Validate a detached transport v2 index.

    Parameters
    ----------
    data : bytes
        Raw JSON index supplied through a trusted project reference.

    Returns
    -------
    Index
        Validated index with pinned archive name, byte count and digests.

    Raises
    ------
    PackError
        If the envelope, profile, archive size or generated asset name is invalid.
    """
    index = cast(Index, _validate(data, "index"))
    _check_profile(index["profile"])
    _check_integer(index["schema_version"], "schema version")
    _check_integer(index["asset"]["bytes"], "archive byte count")
    if not 0 < index["asset"]["bytes"] <= MAX_ASSET:
        raise PackError("Invalid pinned archive size")
    if index["asset"]["name"] != asset_name(index["pack_version"], index["profile"]):
        raise PackError("Asset name does not match the pinned version and profile")
    return index


def check_paths(files: Mapping[str, Digest]) -> None:
    """Reject nonportable paths and case-insensitive path conflicts."""
    known: dict[str, str] = {}
    folded_files = {path.casefold() for path in files}
    for name in files:
        parts = name.split("/")
        for depth, component in enumerate(parts, 1):
            if (
                not _COMPONENT.fullmatch(component)
                or component.endswith(".")
                or _DEVICE.fullmatch(component.split(".")[0])
            ):
                raise PackError(f"Unsafe or nonportable path: {name}")
            prefix = "/".join(parts[:depth])
            folded = prefix.casefold()
            if known.setdefault(folded, prefix) != prefix or (depth < len(parts) and folded in folded_files):
                raise PackError(f"Colliding pack paths: {name}")


# Prepared units are part of the payload contract. Never rescale a signed resource.
# Keep product-specific labels separate from the caller aliases accepted by Toolkit.
_SCHEMA_UNITS: dict[str, tuple[str, ...]] = {
    "gsdm.dda-v1": ("mm",),
    "gsdm.table2-v1": ("mm",),
    "gtsmr.depth-area-v1": ("mm",),
    "gsam.depth-area-v1": ("mm",),
    "bom.ifd.wa.2016.netcdf-v1": ("mm",),
    "gsdm.spatial-template-v1": ("m",),
    "gsdm.spatial-template-v2": ("m",),
    "pmp.temporal-v1": ("dimensionless fractions", "fraction", "dimensionless"),
    "gsam.preburst-v1": ("percent of burst",),
    "gsdm.monthly-moisture-v1": ("%",),
    "arr.climate.rainfall-rates-v1": ("%/degC",),
    "arr.climate.loss-rates-v1": ("%/degC",),
    "arr.climate.global-warming-v1": ("degC",),
}
# EPW and adjustment factors share the same grid schema.
_GRID_UNITS = {
    "bom.epw.annual": "mm",
    "bom.gtsmr.epw.winter": "mm",
    "bom.gsam.epw.autumn": "mm",
    "bom.gtsmr.daf": "dimensionless",
    "bom.gtsmr.taf": "dimensionless",
    "bom.gsam.taf": "dimensionless",
}


def _check_units(resource: Resource) -> None:
    """Check known declarations without rewriting metadata or inferring units from values."""
    identifier = resource["id"]
    schema = resource["schema"]
    expected = _SCHEMA_UNITS.get(schema)
    if schema == "bom.native-grid-v1" and identifier in _GRID_UNITS:
        expected = (_GRID_UNITS[identifier],)
    if expected is not None and resource["units"] not in expected:
        raise PackError(
            f"Resource metadata differs for {identifier} ({schema}): "
            f"expected units {' or '.join(expected)}, got {resource['units']!r}"
        )


def parse_manifest(data: bytes) -> Manifest:
    """Validate a transport v2 profile manifest.

    Parameters
    ----------
    data : bytes
        Raw JSON manifest bytes from the staged or pinned profile.

    Returns
    -------
    Manifest
        Validated resource, file, source and verification bindings.

    Raises
    ------
    PackError
        If the schema, file allowlist, units or admission records fail validation.

    Notes
    -----
    The manifest describes the profile. Use independent file verification to check
    that its payload bytes match the recorded sizes and digests.
    """
    manifest = cast(Manifest, _validate(data, "manifest"))
    _check_profile(manifest["profile"])
    _check_integer(manifest["schema_version"], "schema version")
    files = manifest["files"]
    for filename, digest in files.items():
        _check_integer(digest["bytes"], f"byte count for {filename}")
    if any(name.split("/", 1)[0].casefold() in {MANIFEST_NAME, INSTALL_RECEIPT} for name in files):
        raise PackError("Pack metadata paths are reserved")
    if sum(file["bytes"] for file in files.values()) > MAX_ASSET:
        raise PackError("Declared pack size exceeds the supported limit")
    check_paths(files)

    needed = {NOTICE_INDEX}
    for source in manifest["sources"].values():
        notice = source["notice"]
        if not notice.startswith("notices/") or not notice.endswith(".md"):
            raise PackError(f"Expected a source-specific Markdown notice: {notice}")
        needed.add(notice)
    ids: set[str] = set()
    used_sources: set[str] = set()
    distribution = manifest["distribution"]
    synthetic = distribution == "synthetic"
    for toolkit_version in manifest["toolkit_versions"]:
        try:
            canonical = str(Version(toolkit_version))
        except InvalidVersion as exc:
            raise PackError(f"Invalid Toolkit version: {toolkit_version}") from exc
        if canonical != toolkit_version:
            raise PackError(f"Toolkit version is not canonical: {toolkit_version}")
    if synthetic != (re.fullmatch(r"\d+\.\d+\.\d+-synthetic\.[1-9][0-9]*", manifest["pack_version"]) is not None):
        raise PackError("Synthetic packs must have a version ending in -synthetic.N")
    if not synthetic and BOOTSTRAP_TOOLKIT_VERSION in manifest["toolkit_versions"]:
        raise PackError("The foundation Toolkit version is reserved for synthetic packs")
    rights_status = "public-admitted" if distribution == "public" else distribution
    for resource in manifest["resources"]:
        _check_units(resource)
        resource_id = resource["id"]
        if resource_id in ids:
            raise PackError(f"Duplicate dataset ID: {resource_id}")
        ids.add(resource_id)
        sources = set(resource["source_ids"])
        if not sources <= manifest["sources"].keys():
            raise PackError(f"Unknown source IDs for {resource_id}")
        used_sources.update(sources)

        path, format_name = resource["path"], resource["format"]
        suffix = {"json": ".json", "gpkg": ".gpkg", "geotiff": ".tif", "parquet": ".parquet", "netcdf": ".nc"}[
            format_name
        ]
        if not path.startswith("resources/") or not path.endswith(suffix):
            raise PackError(f"Prepared file path does not match the resource format: {path}")
        if format_name in {"gpkg", "geotiff", "netcdf"} and "crs" not in resource:
            raise PackError(f"Missing CRS for {resource_id}")
        if (format_name == "gpkg") != ("layer" in resource):
            raise PackError(f"Only a GeoPackage resource must specify a layer: {resource_id}")
        needed.add(path)

        review = resource["verification"]
        if not review["evidence"].startswith("verification/") or not review["evidence"].endswith(".md"):
            raise PackError(f"Expected a Markdown verification record for {resource_id}")
        needed.add(review["evidence"])
        conversion = resource["conversion"]
        if resource["rights"]["status"] != rights_status or synthetic != (conversion["method"] == "synthetic"):
            raise PackError(f"Rights or preparation record does not match distribution class: {resource_id}")
        expected_status = "synthetic-test" if synthetic else "independently-verified"
        if review["status"] != expected_status or (
            not synthetic and review["reviewer"].strip().casefold() == conversion["operator"].strip().casefold()
        ):
            raise PackError(f"Independent verification is required for {resource_id}")
    if used_sources != manifest["sources"].keys() or needed != files.keys():
        raise PackError("The manifest must bind every source and exactly every required prepared file")
    return manifest


def require_regular(path: Path, *, directory: bool = False) -> None:
    """Require a regular file or directory without links or Windows reparse points."""
    try:
        data = path.lstat()
    except FileNotFoundError as exc:
        raise MissingResource(f"Missing local pack file or directory: {path}") from exc
    expected_type = stat.S_ISDIR if directory else stat.S_ISREG
    attributes = getattr(data, "st_file_attributes", 0)
    if not expected_type(data.st_mode) or attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise PackError(f"Expected a regular {'directory' if directory else 'file'}: {path}")


def file_digest(path: Path) -> Digest:
    """Return the size in bytes and SHA-256 of a regular file."""
    require_regular(path)
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
        return {"bytes": stream.tell(), "sha256": digest}


def verify_stream(source: IO[bytes], expected: Digest, target: IO[bytes] | None = None) -> None:
    """Verify a stream against its pinned size and digest.

    Parameters
    ----------
    source : IO[bytes]
        File data stream positioned at the beginning of the member.
    expected : Digest
        Pinned byte count and hexadecimal SHA-256.
    target : IO[bytes] or None, optional
        Destination to receive bytes as verification proceeds.

    Raises
    ------
    PackError
        If the byte count or digest differs.

    Notes
    -----
    The destination can receive bytes before validation completes. Publish it only
    after this call succeeds.
    """
    digest = hashlib.sha256()
    remaining = expected["bytes"]
    while block := source.read(min(remaining + 1, 1024**2)):
        remaining -= len(block)
        if remaining < 0:
            raise PackError("File exceeds its pinned size")
        digest.update(block)
        if target is not None:
            target.write(block)
    if remaining or digest.hexdigest() != expected["sha256"]:
        raise PackError("File size or SHA-256 does not match the manifest")


@dataclass(frozen=True, slots=True)
class TrustedIndex:
    """A detached index and its independently obtained exact-byte digest.

    A digest computed from an untrusted download does not establish trust.
    """

    path: Path
    sha256: str

    def read(self) -> tuple[bytes, Index]:
        """Check the trusted digest and return raw index bytes and the parsed index."""
        if re.fullmatch(r"[0-9a-f]{64}", self.sha256) is None:
            raise PackError("Expected a lowercase SHA-256 digest for the trusted index")
        require_regular(self.path)
        data = read_limited(self.path, MAX_INDEX)
        if hashlib.sha256(data).hexdigest() != self.sha256:
            raise PackError("Trusted index SHA-256 mismatch")
        return data, parse_index(data)
