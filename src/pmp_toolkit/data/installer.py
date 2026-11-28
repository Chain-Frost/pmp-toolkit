"""Pinned offline installation, adapted from the Datapack reference harness (modified)."""

# Sustainable Use License 1.0; upstream Chain-Frost/pmp-datapack
# pinned at 4de631314ec515c3733cfed66097c3d85192378a.

import hashlib
import stat
import struct
import tempfile
from importlib.metadata import version
from pathlib import Path
from typing import BinaryIO
from zipfile import ZIP_STORED, BadZipFile, ZipFile, ZipInfo

from .contract import (
    INSTALL_RECEIPT,
    MANIFEST_NAME,
    MAX_ASSET,
    MAX_INDEX,
    MAX_MANIFEST,
    MAX_MEMBERS,
    IncompatibleResource,
    Index,
    Manifest,
    PackError,
    TrustedIndex,
    parse_manifest,
    read_limited,
    require_regular,
    verify_stream,
)

_END_OF_CENTRAL_DIRECTORY = struct.Struct("<4s4H2LH")
_DIRECTORY_ENTRY = struct.Struct("<4s24x3H12x")
_LOCAL_HEADER = struct.Struct("<4s5H3I2H")


def _check_zip_size(stream: BinaryIO, size: int) -> tuple[int, int]:
    eocd = _END_OF_CENTRAL_DIRECTORY
    if size < eocd.size:
        raise PackError("Truncated ZIP")
    stream.seek(size - eocd.size)
    raw_eocd = stream.read(eocd.size)
    if len(raw_eocd) != eocd.size:
        raise PackError("Truncated ZIP directory footer")
    signature, disk, start_disk, on_disk, count, table_bytes, offset, comment_bytes = eocd.unpack(raw_eocd)
    if (
        signature != b"PK\x05\x06"
        or disk
        or start_disk
        or on_disk != count
        or not 1 <= count <= MAX_MEMBERS
        or table_bytes > 1024**2
        or offset + table_bytes != size - eocd.size
        or comment_bytes
    ):
        raise PackError("ZIP directory exceeds limits or uses an unsupported layout")
    return offset, count


def _validate_member(stream: BinaryIO, boundary: int, info: ZipInfo, expected_bytes: int) -> None:
    mode = info.external_attr >> 16
    if (
        info.filename != info.orig_filename
        or info.is_dir()
        or stat.S_IFMT(mode) != stat.S_IFREG
        or info.external_attr & stat.FILE_ATTRIBUTE_REPARSE_POINT
        or info.comment
        or info.extra
        or info.volume
        or info.flag_bits != 0
        or info.compress_type != ZIP_STORED
        or info.file_size != expected_bytes
        or info.compress_size != expected_bytes
    ):
        raise PackError(f"Unsupported ZIP member or unexpected size: {info.filename}")
    name = info.filename.encode("ascii")
    offset = info.header_offset
    if offset < 0 or offset + _LOCAL_HEADER.size + len(name) + expected_bytes > boundary:
        raise PackError(f"ZIP member is outside the file data: {info.filename}")
    stream.seek(offset)
    raw_header = stream.read(_LOCAL_HEADER.size)
    if len(raw_header) != _LOCAL_HEADER.size:
        raise PackError(f"Truncated ZIP local header: {info.filename}")
    header = _LOCAL_HEADER.unpack(raw_header)
    signature, version, flags, method, time, date, crc, compressed, size, name_length, extra_length = header
    year, month, day, hour, minute, second = info.date_time
    directory_time = (hour << 11) | (minute << 5) | (second // 2)
    directory_date = ((year - 1980) << 9) | (month << 5) | day
    if (
        signature != b"PK\x03\x04"
        or version != info.extract_version
        or flags != info.flag_bits
        or method != info.compress_type
        or time != directory_time
        or date != directory_date
        or crc != info.CRC
        or compressed != info.compress_size
        or size != expected_bytes
        or extra_length
        or name_length != len(name)
        or stream.read(name_length) != name
    ):
        raise PackError(f"ZIP local header disagrees with the directory: {info.filename}")


def _manifest(data: bytes, index: Index, toolkit_version: str) -> Manifest:
    if len(data) > MAX_MANIFEST or hashlib.sha256(data).hexdigest() != index["manifest_sha256"]:
        raise PackError("Manifest size or hash is invalid")
    manifest = parse_manifest(data)
    for key in ("schema_version", "pack_version", "profile"):
        if manifest[key] != index[key]:
            raise PackError(f"Manifest does not match the pinned {key}")
    if toolkit_version not in manifest["toolkit_versions"]:
        raise IncompatibleResource(f"Incompatible Toolkit version: {toolkit_version}")
    return manifest


def verify_installed(directory: Path, trusted: TrustedIndex, toolkit_version: str) -> Manifest:
    """Verify immutable installed files and return their metadata without network access."""
    _, index = trusted.read()
    require_regular(directory, directory=True)
    require_regular(directory / INSTALL_RECEIPT)
    receipt = read_limited(directory / INSTALL_RECEIPT, MAX_INDEX)
    if hashlib.sha256(receipt).hexdigest() != trusted.sha256:
        raise PackError("Installed version and profile are bound to a different asset")
    require_regular(directory / MANIFEST_NAME)
    manifest = _manifest(read_limited(directory / MANIFEST_NAME, MAX_MANIFEST), index, toolkit_version)
    expected = {MANIFEST_NAME, INSTALL_RECEIPT, *manifest["files"]}
    allowed_dirs = {parent.as_posix() for name in expected for parent in Path(name).parents if parent != Path(".")}
    pending = [directory]
    actual: set[str] = set()
    while pending:
        for entry in pending.pop().iterdir():
            if entry.is_dir():
                require_regular(entry, directory=True)
                if entry.relative_to(directory).as_posix() not in allowed_dirs:
                    raise PackError("Installed pack contains an unexpected directory")
                pending.append(entry)
                continue
            require_regular(entry)
            actual.add(entry.relative_to(directory).as_posix())
    if actual != expected:
        raise PackError("Installed pack contains missing or unexpected files")
    for filename, digest in manifest["files"].items():
        with (directory / filename).open("rb") as reader:
            verify_stream(reader, digest)
    return manifest


def _extract(
    archive: ZipFile, stream: BinaryIO, boundary: int, temporary: Path, index: Index, toolkit_version: str
) -> None:
    members = archive.infolist()
    by_name = {info.filename: info for info in members}
    if len(by_name) != len(members) or MANIFEST_NAME not in by_name:
        raise PackError("ZIP contains duplicate members or has no manifest")
    manifest_info = by_name[MANIFEST_NAME]
    if manifest_info.file_size > MAX_MANIFEST:
        raise PackError("ZIP manifest exceeds the metadata limit")
    _validate_member(stream, boundary, manifest_info, manifest_info.file_size)
    data = archive.read(manifest_info)
    manifest = _manifest(data, index, toolkit_version)
    if by_name.keys() != {MANIFEST_NAME, *manifest["files"]}:
        raise PackError("ZIP contains missing or unexpected members")
    for filename, digest in manifest["files"].items():
        _validate_member(stream, boundary, by_name[filename], digest["bytes"])
    stream.seek(boundary)
    for info in members:
        entry = stream.read(_DIRECTORY_ENTRY.size)
        name = info.filename.encode("ascii")
        if (
            len(entry) != _DIRECTORY_ENTRY.size
            or _DIRECTORY_ENTRY.unpack(entry) != (b"PK\x01\x02", len(name), 0, 0)
            or stream.read(len(name)) != name
        ):
            raise PackError(f"Invalid ZIP directory entry: {info.filename}")
    if stream.tell() != index["asset"]["bytes"] - _END_OF_CENTRAL_DIRECTORY.size:
        raise PackError("ZIP contains unlisted directory data")
    end = 0
    for info in sorted(members, key=lambda member: member.header_offset):
        if info.header_offset != end:
            raise PackError("ZIP contains overlapping records or unlisted local data")
        end += _LOCAL_HEADER.size + len(info.filename.encode("ascii")) + info.file_size
    if end != boundary:
        raise PackError("ZIP contains unlisted local data")
    (temporary / MANIFEST_NAME).write_bytes(data)
    for filename, digest in manifest["files"].items():
        destination = temporary / filename
        destination.parent.mkdir(parents=True, exist_ok=True)
        with archive.open(by_name[filename]) as reader, destination.open("xb") as writer:
            verify_stream(reader, digest, writer)


def _install(trusted: TrustedIndex, archive_path: Path, data_root: Path, toolkit_version: str) -> Path:
    """Install an explicitly pinned local pack into an owner-controlled data root."""
    index_data, index = trusted.read()
    asset = index["asset"]
    require_regular(archive_path)
    if archive_path.name != asset["name"] or not 0 < asset["bytes"] <= MAX_ASSET:
        raise PackError("Wrong archive name or invalid pinned size")

    with archive_path.open("rb") as stream:
        verify_stream(stream, asset)
        boundary, member_count = _check_zip_size(stream, asset["bytes"])
        data_root.mkdir(parents=True, exist_ok=True)
        require_regular(data_root, directory=True)
        version_root = data_root / index["pack_version"]
        version_root.mkdir(exist_ok=True)
        require_regular(version_root, directory=True)
        destination = version_root / index["profile"]
        with tempfile.TemporaryDirectory(prefix=".staging-", dir=version_root) as staging:
            unpacked = Path(staging) / "pack"
            unpacked.mkdir()
            try:
                with ZipFile(stream) as archive:
                    if len(archive.infolist()) != member_count:
                        raise PackError("ZIP directory member count disagrees with footer")
                    _extract(archive, stream, boundary, unpacked, index, toolkit_version)
            except (BadZipFile, UnicodeDecodeError, NotImplementedError, struct.error) as exc:
                raise PackError(f"Invalid or unsupported ZIP archive: {exc}") from exc
            (unpacked / INSTALL_RECEIPT).write_bytes(index_data)
            verify_installed(unpacked, trusted, toolkit_version)

            if destination.exists() or destination.is_symlink():
                verify_installed(destination, trusted, toolkit_version)
                return destination
            try:
                unpacked.rename(destination)
            except OSError:
                if not destination.is_dir():
                    raise
                # If another process installed first, accept only the same verified bytes.
                verify_installed(destination, trusted, toolkit_version)
    return destination


def install_pack(trusted: TrustedIndex, archive_path: Path, data_root: Path) -> Path:
    """Install against the actual running Toolkit distribution version."""
    return _install(trusted, archive_path, data_root, version("pmp-toolkit"))
