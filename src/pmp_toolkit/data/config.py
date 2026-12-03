"""Select a local data root and open explicitly pinned project profiles."""

import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from pmp_toolkit.core.models import PackReference

from .contract import PackError, TrustedIndex, read_json, read_limited
from .registry import RegistrySet


def data_root(explicit: Path | None = None, *, configured: Path | None = None) -> Path:
    """Explicit root > project root > environment > platform user-data directory.

    Project callers resolve project-relative paths before passing them here.
    Environment roots must be absolute. No directory is created or searched.
    """
    if explicit is not None:
        return explicit.expanduser().absolute()
    if configured is not None:
        return configured.expanduser().absolute()
    env = os.environ.get("PMP_TOOLKIT_DATA_DIR")
    if env is not None:
        root = Path(env).expanduser()
        if not env.strip() or not root.is_absolute():
            raise PackError("PMP_TOOLKIT_DATA_DIR must be a nonblank absolute path")
        return root
    if sys.platform == "win32":
        local = os.environ.get("LOCALAPPDATA")
        root = Path(local) if local and Path(local).is_absolute() else Path.home() / "AppData" / "Local"
    elif sys.platform == "darwin":
        root = Path.home() / "Library" / "Application Support"
    else:
        xdg = os.environ.get("XDG_DATA_HOME")
        root = Path(xdg) if xdg and Path(xdg).is_absolute() else Path.home() / ".local" / "share"
    return root / "pmp-toolkit" / "datapacks"


def pack_reference(trusted: TrustedIndex) -> PackReference:
    """Read the exact identity from an independently pinned index."""
    _, index = trusted.read()
    return PackReference(index["pack_version"], index["profile"], index["manifest_sha256"])


@dataclass(frozen=True, slots=True)
class ProjectConfig:
    """Local, explicit data selection; paths are relative to the config file."""

    root: Path | None = None
    indices: tuple[TrustedIndex, ...] = ()

    def open_registries(
        self,
        *,
        requested: tuple[PackReference, ...] = (),
        allow_synthetic: bool = False,
    ) -> RegistrySet:
        """Open the exact installed profiles once for subsequent offline operations."""
        configured = () if requested else tuple(pack_reference(index) for index in self.indices)
        return RegistrySet.open_selected(
            data_root(configured=self.root),
            self.indices,
            requested=requested,
            configured=configured,
            allow_synthetic=allow_synthetic,
        )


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
        document = read_json(read_limited(path, 4 * 1024**2))
    except (OSError, PackError) as error:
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

