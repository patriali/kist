"""Sync as a command does it: with its manifest, confirmation and safety check."""

from .config import Config
from .context import Context
from .errors import UploadIncomplete
from .manifest import Manifest
from .proton import Proton
from .restic import Restic
from .sync import MAX_DELETE_FRACTION, Report, synchronize


def open_manifest(context: Context, config: Config) -> Manifest:
    database = context.state_dir / f"manifest-{config.profile}.sqlite"
    return Manifest(database, config.remote_root().path())


def run_sync(context: Context, config: Config, force_reconcile: bool = False) -> Report:
    console = context.console
    restic = Restic(config, context.env, console)
    proton = Proton(config, context.env)
    manifest = open_manifest(context, config)

    def check_repository() -> None:
        console.note("checking the repository before removing remote files")
        restic.stream(["check"], on_message=lambda _: None)

    def approve_deletion(count: int, total: int) -> None:
        if count <= total * MAX_DELETE_FRACTION or "yes" in context.options:
            return
        question = f"{count} of {total} remote files would be moved to the trash"
        if not console.interactive():
            raise UploadIncomplete(f"{question}; run 'sync --yes' to allow this")
        console.err.write(f"{question}. Continue? [y/N] ")
        console.err.flush()
        if input().strip().lower() not in ("y", "yes"):
            raise UploadIncomplete("nothing was removed")

    try:
        return synchronize(
            config,
            proton,
            manifest,
            console,
            check_repository=check_repository,
            approve_deletion=approve_deletion,
            force_reconcile=force_reconcile,
            dry_run=context.dry_run,
        )
    finally:
        manifest.close()
