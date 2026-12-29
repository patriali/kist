import getpass
import time
from pathlib import Path
from typing import Any

from ..config import Config
from ..constants import APP_NAME
from ..context import Context
from ..errors import AppError, ConfigError, Exit, UsageError
from ..lock import single_instance
from ..manifest import Manifest
from ..proton import Proton
from ..recover import fetch
from ..restic import Restic
from ..sync import reconcile

COMMAND_LINE = "command line"


def _override(config: Config, key: str, value: str) -> None:
    config.values[key] = value
    config.origins[key] = COMMAND_LINE


def _apply_options(context: Context, config: Config) -> None:
    options = context.options
    if "remote" in options:
        _override(config, "remote.path", options["remote"])
    if "repository" in options:
        _override(config, "repository.path", str(Path(options["repository"]).absolute()))
    if "password-file" in options:
        _override(config, "repository.password_command", "")
        _override(
            config, "repository.password_file", str(Path(options["password-file"]).absolute())
        )


def restore(context: Context) -> Exit:
    config = context.load_config()
    _apply_options(context, config)
    console = context.console
    snapshot = context.operands[0] if context.operands else "latest"
    if snapshot.startswith("-"):
        raise UsageError(f"invalid snapshot '{snapshot}'")
    overwrite = "overwrite" in context.options
    target = Path(
        context.options.get("target") or f"restore-{time.strftime('%Y%m%d-%H%M%S')}"
    ).absolute()
    if target.exists() and not overwrite and (not target.is_dir() or any(target.iterdir())):
        raise AppError(f"{target} is not empty; choose another --target, or use --overwrite")

    from_remote = "from-remote" in context.options
    password = None
    if from_remote and not (
        config["repository.password_command"] or config["repository.password_file"]
    ):
        if not console.interactive():
            raise ConfigError("no password source; use --password-file=FILE")
        password = getpass.getpass("Repository password: ")

    with single_instance(context.state_dir):
        restic = Restic(config, context.env, console, password=password)
        if from_remote:
            if context.dry_run:
                raise UsageError("--dry-run cannot be used with --from-remote")
            proton = Proton(config, context.env)
            fetch(proton, restic.repository, console)
            restic.stream(["check"])
            manifest = Manifest(
                context.state_dir / f"manifest-{config.profile}.sqlite", proton.root.path()
            )
            try:
                reconcile(proton, restic.repository, manifest)
            finally:
                manifest.close()

        args = ["restore", snapshot, f"--target={target}", "--json"]
        args += [f"--overwrite={'always' if overwrite else 'never'}"]
        args += [f"--include={pattern}" for pattern in context.many("include")]
        if snapshot == "latest":
            args.append(f"--tag={APP_NAME}")
        if context.dry_run:
            args += ["--dry-run", "--verbose=2"]
        summary: dict[str, Any] = {}

        def on_message(message: "dict[str, Any]") -> None:
            kind = message.get("message_type")
            if kind == "summary":
                summary.update(message)
            elif kind == "error":
                detail = message.get("error", {}).get("message", "error")
                console.error(f"{message.get('item', '')}: {detail}")
            elif kind == "exit_error":
                console.error(message.get("message", "restic failed"))
            elif kind == "verbose_status" and context.dry_run and not console.quiet:
                console.note(f"{message.get('action')} {message.get('item')}")

        restic.stream(args, on_message)

    if console.json:
        console.data({"target": str(target), **summary})
    elif not console.quiet:
        verb = "would restore" if context.dry_run else "restored"
        console.result(f"{verb} {summary.get('files_restored', 0)} files and folders to {target}")
    return Exit.OK
