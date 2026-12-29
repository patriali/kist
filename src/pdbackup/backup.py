"""The local restic snapshot."""

import re
import shutil
from pathlib import Path
from typing import Any

from . import sysstate
from .config import Config
from .console import Console
from .constants import APP_NAME, PACK_SIZE_MIB
from .context import Context
from .errors import AppError, Exit
from .restic import Restic
from .units import format_size, parse_size


def _escape(path: str) -> str:
    """Make a path match only itself as a restic exclude pattern."""
    return re.sub(r"([*?\[\\])", r"\\\1", path)


def arguments(context: Context, config: Config, sources: "list[str]") -> "list[str]":
    args = ["backup", "--json", f"--pack-size={PACK_SIZE_MIB}"]
    args += [f"--tag={APP_NAME}", f"--tag=profile-{config.profile}"]
    if config["exclude_caches"]:
        args.append("--exclude-caches")
    if config["one_file_system"]:
        args.append("--one-file-system")
    for pattern in config["exclude"]:
        args.append(f"--exclude={config.expand(pattern)}")
    # The repository must never be inside its own backup, also via a symlink.
    repository = config.path("repository.path")
    for spelling in sorted({str(repository.absolute()), str(repository.resolve())}):
        args.append(f"--exclude={_escape(spelling)}")
    if context.dry_run:
        args.append("--dry-run")
    return [*args, "--", *sources]


def run_backup(context: Context, config: Config) -> "tuple[Exit, dict[str, Any]]":
    console: Console = context.console
    restic = Restic(config, context.env, console)
    repository = restic.repository.resolve()
    needed = parse_size(config["repository.min_free_space"])
    if repository.is_dir() and shutil.disk_usage(repository).free < needed:
        raise AppError(
            f"less than {config['repository.min_free_space']} is free for {repository}; "
            "see repository.min_free_space"
        )
    sources, missing = [], []
    for text in config["paths"]:
        path = Path(config.expand(text)).absolute()
        if not (path.exists() or path.is_symlink()):
            missing.append(str(path))
            continue
        if path.resolve() == repository or repository in path.resolve().parents:
            raise AppError(f"{path} is inside the repository and cannot be backed up")
        sources.append(str(path))
    for name in missing:
        console.error(f"{name}: does not exist")
    if not sources:
        raise AppError("none of the configured paths exist")

    if config["system_state.packages"] or config["system_state.enabled_services"]:
        staging = context.state_dir / "system-state" / config.profile
        if not context.dry_run:
            sysstate.collect(
                context.env,
                staging,
                config["system_state.packages"],
                config["system_state.enabled_services"],
                console.note,
            )
        if staging.is_dir():
            sources.append(str(staging))

    summary: dict[str, Any] = {}
    show_progress = console.err.isatty() and not console.quiet and not console.json

    def on_message(message: "dict[str, Any]") -> None:
        kind = message.get("message_type")
        if kind == "summary":
            summary.update(message)
        elif kind == "error":
            detail = message.get("error", {}).get("message", "error")
            console.error(f"{message.get('item', '')}: {detail}")
        elif kind == "status" and show_progress:
            percent = 100 * message.get("percent_done", 0)
            console.err.write(f"\r\033[Kbacking up: {percent:.0f}%")
            console.err.flush()
        elif kind == "exit_error":
            console.error(message.get("message", "restic failed"))

    try:
        code = restic.stream(arguments(context, config, sources), on_message, allowed=(0, 3))
    finally:
        if show_progress:
            console.err.write("\r\033[K")
    partial = code == 3 or bool(missing)
    return (Exit.PARTIAL_BACKUP if partial else Exit.OK), summary


def describe(summary: "dict[str, Any]", dry_run: bool) -> str:
    snapshot = summary.get("snapshot_id", "")[:8]
    done = "would add" if dry_run else f"snapshot {snapshot}: added"
    return (
        f"{done} {format_size(summary.get('data_added', 0))} from "
        f"{summary.get('total_files_processed', 0)} files"
    )
