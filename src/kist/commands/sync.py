from dataclasses import asdict

from ..context import Context
from ..errors import Exit
from ..lock import single_instance
from ..state import State
from ..sync import Report
from ..sync_run import run_sync
from ..units import format_size


def describe(report: Report, dry_run: bool) -> str:
    if dry_run:
        return (
            f"would upload {report.pending} files ({format_size(report.pending_bytes)}) "
            f"and move {report.to_trash} to the trash"
        )
    text = f"uploaded {report.uploaded} files ({format_size(report.uploaded_bytes)})"
    if report.trashed:
        text += f", moved {report.trashed} to the trash (empty it yourself to free space)"
    return text


def sync(context: Context) -> Exit:
    config = context.load_config()
    with single_instance(context.state_dir):
        report = run_sync(context, config, force_reconcile="reconcile" in context.options)
        if not context.dry_run:
            State(context.state_dir, config.profile).stamp("last_sync")
    if context.console.json:
        context.console.data(asdict(report))
    elif not context.console.quiet:
        context.console.result(describe(report, context.dry_run))
    return Exit.OK
