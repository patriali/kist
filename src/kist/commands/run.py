import time
from dataclasses import asdict
from typing import Any

from ..backup import describe, run_backup
from ..config import Config
from ..context import Context
from ..errors import AppError, Exit, Locked, UploadIncomplete
from ..hooks import run_hooks
from ..lock import single_instance
from ..retention import apply_retention
from ..state import State
from ..sync_run import run_sync
from ..units import parse_duration
from .listing import save_latest
from .sync import describe as describe_sync


def interval(calendar: str) -> int:
    return {"hourly": 3600, "weekly": 7 * 86400, "monthly": 30 * 86400}.get(calendar, 86400)


def prune_due(config: Config, state: State) -> bool:
    last = state.read().get("last_prune", 0)
    return bool(time.time() - last >= parse_duration(config["retention.prune_every"]))


def _cycle(context: Context, config: Config, state: State) -> "tuple[Exit, dict[str, Any]]":
    console = context.console
    code, summary = run_backup(context, config)
    result: dict[str, Any] = {"backup": summary}
    text = console.result if not (console.quiet or console.json) else lambda _: None
    if not context.dry_run:
        state.stamp("last_backup")
    text(describe(summary, context.dry_run))
    try:
        report = run_sync(context, config)
        result["sync"] = asdict(report)
        if not context.dry_run:
            state.stamp("last_sync")
        text(describe_sync(report, context.dry_run))
        pruned = prune_due(config, state) and apply_retention(context, config)
        if pruned and not context.dry_run:
            state.stamp("last_prune")
            result["prune_sync"] = asdict(run_sync(context, config))
            state.stamp("last_sync")
    except AppError as error:
        if error.exit_code == Exit.FAILURE:
            raise UploadIncomplete(f"the local backup is good, but: {error}") from None
        raise
    return code, result


def run(context: Context) -> Exit:
    config = context.load_config()
    state = State(context.state_dir, config.profile)
    if "if-due" in context.options:
        age = time.time() - state.read().get("last_success", 0)
        # A tenth of slack, so a daily job does not slip to every other day.
        if age < interval(config["schedule.calendar"]) * 0.9:
            return Exit.OK
    console = context.console

    def hooks(name: str, status: str, fatal: bool = False) -> None:
        if not context.dry_run:
            run_hooks(config[f"hooks.{name}"], context.env, console, status, fatal)

    with single_instance(context.state_dir):
        try:
            hooks("pre_backup", "starting", fatal=True)
            code, result = _cycle(context, config, state)
        except Locked:
            raise
        except BaseException as error:
            if not context.dry_run:
                state.update(last_error=str(error) or type(error).__name__)
            hooks("on_failure", "failure")
            raise
        # Unreadable source files make the run partial, but the backup exists and is
        # uploaded. Without system scope this is normal for parts of /etc.
        status = "success" if code == Exit.OK else "partial"
        if not context.dry_run:
            state.stamp("last_success")
            state.update(last_error=None, last_partial=code != Exit.OK)
        hooks("post_success", status)
        # Last, so that it neither delays the upload nor predates a prune.
        save_latest(context, config)
    if console.json:
        console.data(result)
    return code
