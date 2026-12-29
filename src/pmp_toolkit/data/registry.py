"""Explicitly pinned, offline access to prepared resources."""

from collections.abc import Callable, Generator
from contextlib import contextmanager
from copy import deepcopy
from io import BytesIO
from pathlib import Path
from typing import TypeVar

from pmp_toolkit.core.models import PackReference, ResourceReference

from .contract import (
    NOTICE_INDEX,
    AmbiguousResource,
    IncompatibleResource,
    MissingResource,
    NotAdmitted,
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
        root = root.absolute()
        self._root = root
        self._trusted = TrustedIndex(trusted_index.path.absolute(), trusted_index.sha256)
        _, self._index = self._trusted.read()
        require_regular(root, directory=True)
        parent = root / self._index["pack_version"]
        require_regular(parent, directory=True)
        self._directory = parent / self._index["profile"]
        self._manifest = verify_installed(self._directory, self._trusted)
        if self._manifest["distribution"] == "synthetic" and not allow_synthetic:
            raise NotAdmitted("Synthetic packs require explicit opt-in")

    @property
    def pack(self) -> PackReference:
        """Installed pack identity for this registry."""
        return PackReference(self._index["pack_version"], self._index["profile"], self._index["manifest_sha256"])

    @property
    def root(self) -> Path:
        """The selected local data root."""
        return self._root

    @property
    def trusted_index_sha256(self) -> str:
        """SHA-256 digest of the trusted profile index."""
        return self._trusted.sha256

    @property
    def distribution(self) -> str:
        """Distribution declared by the installed manifest."""
        return self._manifest["distribution"]

    def verify(self) -> None:
        """Recheck the installed profile against its trusted index."""
        require_regular(self._root, directory=True)
        require_regular(self._directory.parent, directory=True)
        verify_installed(self._directory, self._trusted)

    def resource_ids(self) -> tuple[str, ...]:
        """Return the identifiers of resources in this profile."""
        return tuple(sorted(item["id"] for item in self._manifest["resources"]))

    def _resource(self, resource_id: str) -> Resource:
        for item in self._manifest["resources"]:
            if item["id"] == resource_id:
                return item
        raise MissingResource(f"Missing resource: {resource_id}")

    def metadata(self, resource_id: str) -> Resource:
        """Return a detached copy of the selected resource record."""
        return deepcopy(self._resource(resource_id))

    def reference(self, resource_id: str) -> ResourceReference:
        """Build a traceable resource reference for an assessment."""
        item = self._resource(resource_id)
        notices = {self._manifest["sources"][s]["notice"] for s in item["source_ids"]}
        return ResourceReference(
            self.pack,
            item["id"],
            item["version"],
            item["schema"],
            self._manifest["files"][item["path"]]["sha256"],
            tuple(item["source_ids"]),
            tuple(sorted(notices)),
        )

    def source(self, source_id: str) -> Source:
        """Retrieve a source record after checking the installed profile."""
        self.verify()
        if source_id not in self._manifest["sources"]:
            raise MissingResource(f"Missing source: {source_id}")
        return self._manifest["sources"][source_id].copy()

    def source_records(self, resource_ids: tuple[str, ...]) -> tuple[dict[str, Source], dict[str, str]]:
        """Collect distinct source and notice records for one verified profile selection."""
        self.verify()
        try:
            source_ids = dict.fromkeys(
                source_id for identifier in resource_ids for source_id in self._resource(identifier)["source_ids"]
            )
            sources = {source_id: self._manifest["sources"][source_id].copy() for source_id in source_ids}
            names = dict.fromkeys(source["notice"] for source in sources.values())
            notices = {name: self._read_payload(name).decode("utf-8") for name in names}
            return sources, notices
        finally:
            self.verify()

    def _read_payload(self, name: str) -> bytes:
        """Check the file and its own digest inside a verified profile operation."""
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
        """Read a declared attribution notice or the notice index."""
        if name != NOTICE_INDEX and name not in {source["notice"] for source in self._manifest["sources"].values()}:
            raise PackError(f"Unknown notice: {name}")
        self.verify()
        return self._read_payload(name).decode("utf-8")

    def json_lookup(self, resource_id: str, schema: str, validate: Callable[[object], T]) -> T:
        """Read exact JSON and require a dataset-specific decoder; never infer a schema."""
        item = self._resource(resource_id)
        if item["format"] != "json" or item["schema"] != schema:
            raise IncompatibleResource(f"Incompatible JSON resource: {resource_id}")
        self.verify()
        return validate(read_json(self._read_payload(item["path"])))

    @contextmanager
    def file_resource(
        self, resource_id: str, schema: str, format_name: str
    ) -> Generator[tuple[Path, Resource], None, None]:
        """Yield an explicitly selected, verified local resource file."""
        with self.file_resources((resource_id,), schema, format_name) as files:
            yield files[resource_id]

    @contextmanager
    def file_resources(
        self, resource_ids: tuple[str, ...], schema: str, format_name: str
    ) -> Generator[dict[str, tuple[Path, Resource]], None, None]:
        """Verify the entire profile before and after one group of same-schema reads."""
        if not resource_ids or len(set(resource_ids)) != len(resource_ids):
            raise ValueError("Select distinct resources for a grouped read")
        files: dict[str, tuple[Path, Resource]] = {}
        for resource_id in resource_ids:
            item = self._resource(resource_id)
            if item["format"] != format_name or item["schema"] != schema:
                raise IncompatibleResource(f"Incompatible file resource: {resource_id}")
            files[resource_id] = self._directory / item["path"], deepcopy(item)
        self.verify()
        try:
            yield files
        finally:
            self.verify()

    @contextmanager
    def spatial_resource(
        self, resource_id: str, schema: str, format_name: str
    ) -> Generator[tuple[Path, Resource], None, None]:
        """Yield a verified spatial file; retain the existing spatial API."""
        item = self._resource(resource_id)
        if item["format"] != format_name or item["schema"] != schema:
            raise IncompatibleResource(f"Incompatible spatial resource: {resource_id}")
        with self.file_resource(resource_id, schema, format_name) as selected:
            yield selected


class RegistrySet:
    """A single-version set of explicitly selected, verified profiles."""

    def __init__(self, registries: tuple[Registry, ...]) -> None:
        if not registries:
            raise MissingResource("No explicitly selected or configured data pack")
        if len({registry.root.resolve() for registry in registries}) != 1:
            raise IncompatibleResource("Mixed data roots are not supported")
        packs = tuple(registry.pack for registry in registries)
        if len({pack.pack_version for pack in packs}) != 1:
            raise IncompatibleResource("Mixed pack versions are not supported")
        if len({pack.profile for pack in packs}) != len(packs):
            raise AmbiguousResource("Duplicate or conflicting profile pins")
        self._registries = registries

    @property
    def packs(self) -> tuple[PackReference, ...]:
        """Pack identities in the registry selection."""
        return tuple(registry.pack for registry in self._registries)

    @classmethod
    def open_selected(
        cls,
        root: Path,
        trusted_indices: tuple[TrustedIndex, ...],
        *,
        requested: tuple[PackReference, ...] = (),
        configured: tuple[PackReference, ...] = (),
        allow_synthetic: bool = False,
    ) -> "RegistrySet":
        """Resolve request pins first, then explicit project configuration.

        No registry scan, implicit latest, network access or mixed versions.
        """
        selection = requested or configured
        if not selection:
            raise MissingResource("No explicitly selected or configured data pack")
        if len({pack.pack_version for pack in selection}) != 1:
            raise IncompatibleResource("Mixed pack versions are not supported")
        if len({pack.profile for pack in selection}) != len(selection):
            raise AmbiguousResource("Duplicate or conflicting profile pins")
        available: dict[PackReference, TrustedIndex] = {}
        profiles: set[tuple[str, str]] = set()
        for trusted in trusted_indices:
            _, index = trusted.read()
            pin = PackReference(index["pack_version"], index["profile"], index["manifest_sha256"])
            key = (pin.pack_version, pin.profile)
            if key in profiles:
                raise AmbiguousResource("Multiple trusted indices for the same version/profile")
            profiles.add(key)
            available[pin] = trusted
        registries: list[Registry] = []
        for pin in selection:
            if pin not in available:
                raise MissingResource("No trusted index for the exact selected pack reference")
            registries.append(Registry(root, available[pin], allow_synthetic=allow_synthetic))
        return cls(tuple(registries))

    def resolve(self, resource_id: str, *, pack: PackReference | None = None) -> Registry:
        """Resolve a resource without silently choosing between profiles."""
        matches = [
            registry
            for registry in self._registries
            if (pack is None or registry.pack == pack) and resource_id in registry.resource_ids()
        ]
        if not matches:
            raise MissingResource(f"No selected profile contains resource: {resource_id}")
        if len(matches) != 1:
            raise AmbiguousResource(f"Select an explicit profile for resource: {resource_id}")
        return matches[0]
