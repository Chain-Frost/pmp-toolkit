"""Offline command-line entry point and project configuration replay."""

import json
import sys
from argparse import ArgumentParser, Namespace
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from importlib.metadata import version
from pathlib import Path
from typing import cast

from pmp_toolkit.core.codec import request_from_json, request_to_json
from pmp_toolkit.core.models import PackReference
from pmp_toolkit.data.config import data_root
from pmp_toolkit.data.contract import (
    AmbiguousResource,
    IncompatibleResource,
    MissingResource,
    NotAdmitted,
    PackError,
    TrustedIndex,
    read_json,
    read_limited,
)
from pmp_toolkit.data.installer import install_pack
from pmp_toolkit.data.registry import Registry, RegistrySet

_MAX_INPUT = 4 * 1024**2


@dataclass(frozen=True, slots=True)
class ProjectConfig:
    """Local, explicit data selection; paths are relative to the config file."""

    root: Path | None = None
    indices: tuple[TrustedIndex, ...] = ()


def _input_bytes(path: Path) -> bytes:
    try:
        return read_limited(path, _MAX_INPUT)
    except (OSError, PackError) as error:
        raise ValueError(f"Cannot read input document: {path}: {error}") from error


def _nonblank(value: object, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a nonblank string")
    return value


def _relative_path(value: object, base: Path) -> Path:
    return base / Path(_nonblank(value, "path")).expanduser()


def read_project_config(path: Path) -> ProjectConfig:
    """Read a strict version-1 JSON configuration, without fetching data."""
    path = path.expanduser().absolute()
    try:
        document = read_json(_input_bytes(path))
    except PackError as error:
        raise ValueError(f"Invalid project configuration: {error}") from error
    if not isinstance(document, dict):
        raise ValueError("Project configuration must be an object")
    config = cast(dict[str, object], document)
    if set(config) != {"schema_version", "data_root", "indices"}:
        raise ValueError("Project configuration requires schema_version, data_root and indices")
    schema_version = config["schema_version"]
    if type(schema_version) is not int or schema_version != 1:
        raise ValueError("Unsupported project configuration schema version")
    root = None if config["data_root"] is None else _relative_path(config["data_root"], path.parent)
    entries = config["indices"]
    if not isinstance(entries, list):
        raise ValueError("indices must be an array")
    indices: list[TrustedIndex] = []
    for entry in cast(list[object], entries):
        if not isinstance(entry, dict):
            raise ValueError("Each index entry must be an object")
        item = cast(dict[str, object], entry)
        if set(item) != {"path", "sha256"}:
            raise ValueError("Each index entry requires path and sha256")
        indices.append(
            TrustedIndex(_relative_path(item["path"], path.parent), _nonblank(item["sha256"], "index sha256"))
        )
    return ProjectConfig(root, tuple(indices))


class _Arguments(Namespace):
    command: str | None
    data_command: str | None
    config: Path | None
    data_root: Path | None
    index: list[list[str]] | None
    allow_synthetic: bool
    archive: Path
    resource: str | None
    request: Path


def _selection_options(parser: ArgumentParser, *, reading: bool = True) -> None:
    parser.add_argument("--config", type=Path, help="versioned local project JSON configuration")
    parser.add_argument("--data-root", type=Path, help="override the configured data root")
    parser.add_argument(
        "--index",
        nargs=2,
        action="append",
        metavar=("PATH", "SHA256"),
        help="local detached index and independently trusted digest; repeat for multiple profiles",
    )
    if reading:
        parser.add_argument("--allow-synthetic", action="store_true", help="enable fictional test profiles only")


def _selection(args: _Arguments) -> tuple[Path, tuple[TrustedIndex, ...]]:
    config = ProjectConfig() if args.config is None else read_project_config(args.config)
    indices = config.indices
    if args.index is not None:
        indices = tuple(TrustedIndex(Path(path).expanduser().absolute(), digest) for path, digest in args.index)
    return data_root(args.data_root, configured=config.root), indices


def _pack_reference(trusted: TrustedIndex) -> PackReference:
    _, index = trusted.read()
    return PackReference(index["pack_version"], index["profile"], index["manifest_sha256"])


def _print_json(value: object) -> None:
    print(json.dumps(value, sort_keys=True, indent=2, allow_nan=False))


def _data_command(args: _Arguments) -> None:
    root, indices = _selection(args)
    if not indices:
        raise MissingResource("No explicitly selected or configured trusted index")
    if args.data_command in ("install", "update"):
        if len(indices) != 1:
            raise AmbiguousResource("Installation requires exactly one trusted index")
        trusted = indices[0]
        pack = _pack_reference(trusted)
        installed = install_pack(trusted, args.archive.expanduser(), root)
        _print_json(
            {
                "status": "installed",
                "pack": asdict(pack),
                "trusted_index_sha256": trusted.sha256,
                "directory": str(installed),
            }
        )
        return

    # Every selected profile is verified by Registry; RegistrySet validates composition.
    registries = tuple(Registry(root, trusted, allow_synthetic=args.allow_synthetic) for trusted in indices)
    selection = RegistrySet(registries)
    resource_filter = args.resource if args.data_command == "sources" else None
    chosen = selection.resolve(resource_filter) if resource_filter is not None else None
    profiles: list[dict[str, object]] = []
    for registry in registries:
        if chosen is not None and chosen is not registry:
            continue
        resources: list[dict[str, object]] = []
        for identifier in registry.resource_ids():
            if resource_filter is not None and identifier != resource_filter:
                continue
            reference = registry.reference(identifier)
            item: dict[str, object] = {
                "reference": asdict(reference),
                "metadata": registry.metadata(identifier),
            }
            if args.data_command == "sources":
                item["sources"] = {source: registry.source(source) for source in reference.source_ids}
                item["notices"] = {notice: registry.notice(notice) for notice in reference.notice_paths}
            resources.append(item)
        profiles.append(
            {
                "pack": asdict(registry.pack),
                "distribution": registry.distribution,
                "trusted_index_sha256": registry.trusted_index_sha256,
                "resources": resources,
            }
        )
    _print_json({"status": "verified", "data_root": str(root), "profiles": profiles})


def _inspect(args: _Arguments) -> None:
    try:
        request = request_from_json(_input_bytes(args.request.expanduser()).decode("utf-8"))
    except (UnicodeError, RecursionError) as error:
        raise ValueError("Invalid assessment request JSON") from error
    root, indices = _selection(args)
    packs: tuple[PackReference, ...] = ()
    if request.packs or indices:
        configured = () if request.packs else tuple(_pack_reference(index) for index in indices)
        selection = RegistrySet.open_selected(
            root,
            indices,
            requested=request.packs,
            configured=configured,
            allow_synthetic=args.allow_synthetic,
        )
        packs = selection.packs
    # This is wire-contract validation, not geometry resolution or scientific applicability.
    mode = {
        "manual": "manual_input",
        "point_area": "screening",
        "vector": "polygon_input",
        "geometry": "polygon_input",
    }[request.catchment.kind]
    _print_json(
        {
            "status": "validated_request",
            "calculation": "not_run",
            "mode": mode,
            "request": read_json(request_to_json(request).encode("utf-8")),
            "data_root": str(root),
            "data_status": "verified" if packs else "not_selected",
            "packs": [asdict(pack) for pack in packs],
        }
    )


def _parser() -> ArgumentParser:
    parser = ArgumentParser(
        prog="pmp-toolkit",
        description="Australian PMP Toolkit (pre-alpha). Calculation commands are unavailable.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {version('pmp-toolkit')}")
    commands = parser.add_subparsers(dest="command")
    data = commands.add_parser("data", help="manage explicitly pinned local prepared packs")
    data_commands = data.add_subparsers(dest="data_command", required=True)
    for name in ("install", "update"):
        command = data_commands.add_parser(name, help="install an exact local pack without changing project pins")
        command.add_argument("archive", type=Path, help="prepared profile ZIP")
        _selection_options(command, reading=False)
    for name in ("status", "verify", "sources"):
        command = data_commands.add_parser(name, help="verify selected installed profiles")
        _selection_options(command)
        if name == "sources":
            command.add_argument("--resource", help="select an unambiguous resource ID")
    inspect = commands.add_parser("inspect", help="validate an assessment request; no calculation")
    inspect.add_argument("request", type=Path, help="common-contract assessment request JSON")
    _selection_options(inspect)
    return parser


def _error(code: int, status: str, error: Exception) -> int:
    print(json.dumps({"status": status, "message": str(error)}, sort_keys=True), file=sys.stderr)
    return code


def main(argv: Sequence[str] | None = None) -> int:
    """Run an offline CLI operation and return its stable exit code."""
    parser = _parser()
    args = _Arguments()
    parser.parse_args(argv, namespace=args)
    try:
        if args.command == "data":
            _data_command(args)
        elif args.command == "inspect":
            _inspect(args)
        else:
            parser.print_help()
    except MissingResource as error:
        return _error(3, "missing", error)
    except IncompatibleResource as error:
        return _error(4, "incompatible", error)
    except AmbiguousResource as error:
        return _error(5, "ambiguous", error)
    except NotAdmitted as error:
        return _error(6, "not_admitted", error)
    except (PackError, OSError) as error:
        return _error(7, "data_error", error)
    except ValueError as error:
        return _error(2, "invalid_input", error)
    return 0
