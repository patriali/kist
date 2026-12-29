import json

from ..context import Context
from ..errors import Exit, UsageError
from ..restic import Restic
from .listing import list_files

_ALWAYS_ALLOWED = ("config", "profile", "dry-run", "quiet", "verbose", "yes", "system", "json")


def list_snapshots(context: Context) -> Exit:
    if context.operands:
        return list_files(context)
    listing_only = set(context.options) - set(_ALWAYS_ALLOWED)
    if listing_only:
        option = sorted(listing_only)[0]
        raise UsageError(f"option '--{option}' needs a SNAPSHOT, such as 'latest'")
    config = context.load_config()
    restic = Restic(config, context.env, context.console)
    snapshots = json.loads(restic.output("snapshots", "--json", "--no-lock"))
    if context.console.json:
        context.console.data(snapshots)
        return Exit.OK
    for item in snapshots:
        when = item["time"][:19].replace("T", " ")
        paths = ", ".join(item["paths"])
        context.console.result(f"{item['short_id']}  {when}  {item['hostname']}  {paths}")
    return Exit.OK
