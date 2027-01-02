from ..backup import describe, run_backup
from ..context import Context
from ..errors import Exit
from ..lock import single_instance
from ..state import State
from .listing import save_latest


def backup(context: Context) -> Exit:
    config = context.load_config()
    with single_instance(context.state_dir):
        code, summary = run_backup(context, config)
        if not context.dry_run:
            State(context.state_dir, config.profile).stamp("last_backup")
        save_latest(context, config)
    if context.console.json:
        context.console.data(summary)
    elif not context.console.quiet:
        context.console.result(describe(summary, context.dry_run))
    return code
