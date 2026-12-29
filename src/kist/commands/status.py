import time
from typing import Any

from ..context import Context
from ..errors import Exit
from ..repo import scan
from ..state import State
from ..sync import plan
from ..sync_run import open_manifest
from ..units import format_size


def _age(stamp: "float | None") -> str:
    if not stamp:
        return "never"
    seconds = max(time.time() - stamp, 0)
    for limit, unit, size in ((3600, "minutes", 60), (172800, "hours", 3600)):
        if seconds < limit:
            return f"{seconds / size:.0f} {unit} ago"
    return f"{seconds / 86400:.0f} days ago"


def status(context: Context) -> Exit:
    """Read local records only: no password and no network are needed."""
    config = context.load_config()
    state = State(context.state_dir, config.profile).read()
    repository = config.path("repository.path")
    files = scan(repository)
    manifest = open_manifest(context, config)
    try:
        pending, removed = plan(repository, manifest)
        remote = sum(r.size for r in manifest.all().values())
    finally:
        manifest.close()
    data: dict[str, Any] = {
        "last_success": state.get("last_success"),
        "last_backup": state.get("last_backup"),
        "last_sync": state.get("last_sync"),
        "last_prune": state.get("last_prune"),
        "last_error": state.get("last_error"),
        "last_partial": bool(state.get("last_partial")),
        "snapshots": sum(f.category == "snapshots" for f in files),
        "local_bytes": sum(f.size for f in files),
        "remote_bytes": remote,
        "pending_files": len(pending),
        "pending_bytes": sum(f.size for f in pending),
        "stale_remote_files": len(removed),
    }
    console = context.console
    if console.json:
        console.data(data)
        return Exit.OK
    for name in ("last_success", "last_backup", "last_sync", "last_prune"):
        console.result(f"{name.replace('_', ' ')}: {_age(data[name])}")
    if data["last_error"]:
        console.result(f"last error: {data['last_error']}")
    if data["last_partial"]:
        console.result("some source files could not be read in the last run")
    console.result(f"snapshots: {data['snapshots']}")
    console.result(f"local repository: {format_size(data['local_bytes'])}")
    console.result(f"on Proton Drive: {format_size(remote)}")
    console.result(f"waiting to upload: {len(pending)} files, {format_size(data['pending_bytes'])}")
    return Exit.OK
