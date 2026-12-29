"""Forget old snapshots locally; the next sync then mirrors the removals."""

from .config import Config
from .constants import APP_NAME, PACK_SIZE_MIB
from .context import Context
from .restic import Restic


def apply_retention(context: Context, config: Config) -> bool:
    """Return False if every keep value is zero, which means "keep everything"."""
    keep = [
        f"--keep-{period}={config[f'retention.keep_{period}']}"
        for period in ("daily", "weekly", "monthly")
        if config[f"retention.keep_{period}"]
    ]
    if not keep:
        return False
    args = [
        "forget",
        "--prune",
        "--group-by=host,tags",
        f"--tag={APP_NAME},profile-{config.profile}",
        f"--pack-size={PACK_SIZE_MIB}",
        *keep,
    ]
    if context.dry_run:
        args.append("--dry-run")
    restic = Restic(config, context.env, context.console)
    console = context.console
    show = console.verbose or context.dry_run
    for line in restic.output(*args).splitlines():
        if show:
            console.note(line)
    if not context.dry_run:
        restic.stream(["check"])
    return True
