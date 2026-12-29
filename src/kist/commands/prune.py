from dataclasses import asdict

from ..context import Context
from ..errors import Exit
from ..lock import single_instance
from ..retention import apply_retention
from ..state import State
from ..sync_run import run_sync
from .sync import describe


def prune(context: Context) -> Exit:
    config = context.load_config()
    console = context.console
    with single_instance(context.state_dir):
        if not apply_retention(context, config):
            console.note("every retention.keep_* value is 0, so everything is kept")
            return Exit.OK
        state = State(context.state_dir, config.profile)
        if not context.dry_run:
            state.stamp("last_prune")
        report = run_sync(context, config)
        if not context.dry_run:
            state.stamp("last_sync")
    if console.json:
        console.data(asdict(report))
    elif not console.quiet:
        console.result(describe(report, context.dry_run))
    return Exit.OK
