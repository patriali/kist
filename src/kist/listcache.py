"""The latest snapshot's file list, kept ready so `list latest` prints at once.

Reading every file of a snapshot from restic takes seconds. Snapshots never
change, so the list is made once. It holds file names unencrypted, readable only
by its owner, in the cache directory.
"""

import gzip
import json
import os
import tempfile
import zlib
from pathlib import Path
from typing import Optional

from .config import Config
from .constants import APP_NAME
from .context import Context, xdg

# Shorter IDs are left to restic, which knows whether they are ambiguous.
_ID_LENGTH = 8


def _file(context: Context, config: Config) -> Path:
    if context.system_scope:
        base = Path("/var/cache")
    else:
        base = xdg(context.env, "XDG_CACHE_HOME", ".cache")
    return base / APP_NAME / f"list-{config.profile}.gz"


def snapshot_names(config: Config) -> "list[str]":
    """The repository's snapshot files. Any backup or prune changes them."""
    try:
        return sorted(p.name for p in (config.path("repository.path") / "snapshots").iterdir())
    except OSError:
        return []


def load(context: Context, config: Config, snapshot: str) -> Optional[str]:
    """The saved list for this snapshot, or None if there is no current one."""
    try:
        header, _, text = gzip.decompress(_file(context, config).read_bytes()).partition(b"\n")
        saved = json.loads(header)
        names = snapshot_names(config)
        if saved["repository"] != str(config.path("repository.path")):
            return None
        if snapshot == "latest":
            current = saved["snapshots"] == names
        else:
            current = (
                len(snapshot) >= _ID_LENGTH
                and saved["id"].startswith(snapshot)
                and [n for n in names if n.startswith(snapshot)] == [saved["id"]]
            )
        return text.decode() if current else None
    except (OSError, EOFError, zlib.error, ValueError, KeyError, TypeError):
        return None


def save(context: Context, config: Config, ident: str, names: "list[str]", text: str) -> None:
    """Save the list of the latest snapshot. `names` must predate the listing."""
    header = {"repository": str(config.path("repository.path")), "id": ident, "snapshots": names}
    data = gzip.compress(f"{json.dumps(header)}\n{text}".encode(errors="replace"), 1)
    target = _file(context, config)
    try:
        target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        handle, temporary = tempfile.mkstemp(dir=target.parent)  # mode 0600
        try:
            with os.fdopen(handle, "wb") as out:
                out.write(data)
            Path(temporary).replace(target)
        finally:
            Path(temporary).unlink(missing_ok=True)
    except OSError as error:
        context.console.note(f"could not save the file list: {error}")
