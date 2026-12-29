from .. import schedule
from ..context import Context
from ..errors import Exit


def install(context: Context) -> Exit:
    config = context.load_config()
    if context.dry_run:
        context.console.result(schedule.preview(context, config))
    else:
        context.console.result(schedule.install(context, config))
    return Exit.OK


def remove(context: Context) -> Exit:
    config = context.load_config()
    if context.dry_run:
        context.console.result("would remove the scheduled job")
    else:
        context.console.result(schedule.remove(context, config))
    return Exit.OK


def show(context: Context) -> Exit:
    context.console.result(schedule.show(context, context.load_config()))
    return Exit.OK
