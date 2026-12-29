from dataclasses import asdict

from ..context import Context
from ..doctor import Check, diagnose, exit_code
from ..errors import ConfigError, Exit
from ..system import detect


def doctor(context: Context) -> Exit:
    console = context.console
    checks = []
    config = None
    try:
        config = context.load_config()
    except ConfigError as error:
        checks.append(Check("configuration", "fail", str(error), Exit.CONFIG))
    else:
        read = ", ".join(map(str, config.files)) or "no files, built-in defaults"
        checks.append(Check("configuration", "ok", read))
    checks += diagnose(detect(context.env), config, context.env)
    code = exit_code(checks)

    if console.json:
        items = [{k: v for k, v in asdict(c).items() if k != "exit_code"} for c in checks]
        console.data({"ok": code == Exit.OK, "checks": items})
    else:
        for check in checks:
            if console.quiet and check.status in ("ok", "skip"):
                continue
            label = console.paint(check.status, f"{check.status:<4}")
            console.result(f"{label}  {check.name}: {check.message}")
    return code
