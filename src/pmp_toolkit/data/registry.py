"""Explicitly pinned, offline access to prepared resources."""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from copy import deepcopy
from importlib.metadata import version
from io import BytesIO
from pathlib import Path
from typing import TypeVar

from pmp_toolkit.core.models import PackReference, ResourceReference

from .contract import (
    NOTICE_INDEX,
    PackError,
    Resource,
    Source,
    TrustedIndex,
    read_json,
    read_limited,
    require_regular,
    verify_stream,
)
from .installer import verify_installed

T = TypeVar("T")


class Registry:
    """Resolve resources only from a caller-selected trusted index and local directory."""

    def __init__(self, root: Path, trusted_index: TrustedIndex, *, allow_synthetic: bool = False) -> None:
        self._trusted = trusted_index
        _, self._index = trusted_index.read()
        require_regular(root, directory=True)
        parent = root / self._index["pack_version"]
        require_regular(parent, directory=True)
        self._directory = parent / self._index["profile"]
        self._manifest = verify_installed(self._directory, self._trusted, version("pmp-toolkit"))
        if self._manifest["distribution"] == "synthetic" and not allow_synthetic:
            raise PackError("Synthetic packs require explicit opt-in")

    @property
    def pack(self) -> PackReference:
        return PackReference(self._index["pack_version"], self._index["profile"], self._index["manifest_sha256"])

    @property
    def trusted_index_sha256(self) -> str:
        return self._trusted.sha256

    def verify(self) -> None:
        verify_installed(self._directory, self._trusted, version("pmp-toolkit"))

    def resource_ids(self) -> tuple[str, ...]:
        return tuple(sorted(item["id"] for item in self._manifest["resources"]))

    def metadata(self, resource_id: str) -> Resource:
        for item in self._manifest["resources"]:
            if item["id"] == resource_id:
                return deepcopy(item)
        raise PackError(f"Missing resource: {resource_id}")

    def reference(self, resource_id: str) -> ResourceReference:
        for item in self._manifest["resources"]:
            if item["id"] == resource_id:
                notices = {NOTICE_INDEX, *(self._manifest["sources"][s]["notice"] for s in item["source_ids"])}
                return ResourceReference(
                    self.pack,
                    item["id"],
                    item["version"],
                    item["schema"],
                    self._manifest["files"][item["path"]]["sha256"],
                    tuple(item["source_ids"]),
                    tuple(sorted(notices)),
                )
        raise PackError(f"Missing resource: {resource_id}")

    def source(self, source_id: str) -> Source:
        self.verify()
        if source_id not in self._manifest["sources"]:
            raise PackError(f"Missing source: {source_id}")
        return self._manifest["sources"][source_id].copy()

    def _read(self, name: str) -> bytes:
        self.verify()
        path = self._directory / name
        for parent in path.parents:
            require_regular(parent, directory=True)
            if parent == self._directory:
                break
        require_regular(path)
        digest = self._manifest["files"][name]
        data = read_limited(path, digest["bytes"])
        verify_stream(BytesIO(data), digest)
        return data

    def notice(self, name: str) -> str:
        if name != NOTICE_INDEX and name not in {source["notice"] for source in self._manifest["sources"].values()}:
            raise PackError(f"Unknown notice: {name}")
        return self._read(name).decode("utf-8")

    def json_lookup(self, resource_id: str, schema: str, validate: Callable[[object], T]) -> T:
        """Read exact JSON and require a dataset-specific decoder; never infer a schema."""
        for item in self._manifest["resources"]:
            if item["id"] == resource_id:
                if item["format"] != "json" or item["schema"] != schema:
                    raise PackError(f"Incompatible JSON resource: {resource_id}")
                return validate(read_json(self._read(item["path"])))
        raise PackError(f"Missing resource: {resource_id}")

    @contextmanager
    def spatial_resource(self, resource_id: str, schema: str, format_name: str) -> Iterator[tuple[Path, Resource]]:
        """Yield a verified local file with checks before and after use."""
        for item in self._manifest["resources"]:
            if item["id"] == resource_id:
                if item["format"] != format_name or item["schema"] != schema:
                    raise PackError(f"Incompatible spatial resource: {resource_id}")
                verify_installed(self._directory, self._trusted, version("pmp-toolkit"))
                try:
                    yield self._directory / item["path"], deepcopy(item)
                finally:
                    verify_installed(self._directory, self._trusted, version("pmp-toolkit"))
                return
        raise PackError(f"Missing resource: {resource_id}")
