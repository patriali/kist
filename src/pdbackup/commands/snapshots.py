import json

from ..context import Context
from ..errors import Exit
from ..restic import Restic


def list_snapshots(context: Context) -> Exit:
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
