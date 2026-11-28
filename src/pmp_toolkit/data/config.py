"""Select a single, explicit platform-local data root."""

import os
import sys
from pathlib import Path

from .contract import PackError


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
