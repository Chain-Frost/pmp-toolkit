"""Stage outputs before exclusive publication, rolling back on failure."""

import os
import shutil
from collections.abc import Generator
from contextlib import ExitStack, contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory


def _rollback(destination: Path, created: os.stat_result) -> None:
    # A competing writer might have replaced a file since we created it.
    try:
        if os.path.samestat(destination.lstat(), created):
            destination.unlink()
    except FileNotFoundError:
        pass


def _publish(staged: Path, destination: Path, rollback: ExitStack) -> None:
    identity = staged.stat()
    try:
        # One atomic, exclusive directory entry on filesystems that support links.
        destination.hardlink_to(staged)
    except FileExistsError:
        raise
    except OSError:
        # Network drives and removable media may not support hard links.
        with staged.open("rb") as source, destination.open("xb") as output:
            rollback.callback(_rollback, destination, os.fstat(output.fileno()))
            shutil.copyfileobj(source, output)
    else:
        rollback.callback(_rollback, destination, identity)


@contextmanager
def staged_outputs(*destinations: Path) -> Generator[dict[Path, Path], None, None]:
    """Prepare all files before publishing any. This is not crash-atomic across files."""
    if len({path.resolve() for path in destinations}) != len(destinations):
        raise ValueError("Outputs require separate files")
    for path in destinations:
        if path.exists() or path.is_symlink():
            raise FileExistsError(path)
        if not path.parent.is_dir():
            raise ValueError("Destination directory must exist")

    with ExitStack() as rollback:
        with ExitStack() as temporary:
            staged: dict[Path, Path] = {}
            for path in destinations:
                directory = temporary.enter_context(TemporaryDirectory(prefix="pmp-", dir=path.parent))
                staged[path] = Path(directory) / path.name
            yield staged
            for destination, source in staged.items():
                _publish(source, destination, rollback)
        rollback.pop_all()


@contextmanager
def staged_output(destination: Path) -> Generator[Path, None, None]:
    """Provide a private path in the destination filesystem for a single writer."""
    with staged_outputs(destination) as staged:
        yield staged[destination]
