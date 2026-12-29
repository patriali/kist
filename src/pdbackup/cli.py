"""Command-line entry point."""

import os
import sys
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Optional, TextIO

from .args import Command, Invocation, Option, parse
from .commands import config as config_commands
from .commands.doctor import doctor
from .config.loader import SYSTEM_DIR
from .console import Console
from .constants import APP_NAME, LICENSE_NOTICE, VERSION
from .context import Context
from .errors import AppError, Exit, UsageError

GLOBAL_OPTIONS = (
    Option("config", "c", "FILE", "read FILE instead of the user configuration"),
    Option("profile", "p", "NAME", "use the named profile"),
    Option("dry-run", "n", help="show what would be done, change nothing"),
    Option("quiet", "q", help="print only problems"),
    Option("verbose", "v", help="print more detail"),
    Option("yes", "y", help="answer yes to confirmations"),
    Option("json", help="print results as JSON"),
    Option("help", "h", help="show help and exit"),
    Option("version", "V", help="show version and exit"),
)


def _later(name: str, summary: str) -> Command:
    return Command(name, summary, implemented=False)


COMMANDS = (
    _later("init", "set up configuration, repository, password and remote folder"),
    _later("run", "back up, upload, and apply retention if due"),
    _later("backup", "take a local snapshot"),
    _later("sync", "mirror the repository to Proton Drive"),
    _later("list", "show snapshots"),
    _later("restore", "restore files"),
    _later("verify", "check the repository and the remote copy"),
    _later("prune", "apply the retention policy"),
    _later("status", "show the last success, sizes and pending uploads"),
    _later("schedule", "install, remove or show the daily job"),
    Command(
        "config",
        "create and inspect the configuration",
        subcommands=(
            Command("init", "write a configuration file with the defaults"),
            Command("check", "validate the configuration"),
            Command(
                "show",
                "print the effective configuration",
                options=(Option("origin", help="show where each value comes from"),),
            ),
            Command("path", "list the configuration files in order of precedence"),
        ),
    ),
    Command("doctor", "diagnose dependencies, login, disk space and scheduler"),
)

HANDLERS: "dict[str, Callable[[Context], Exit]]" = {
    "config init": config_commands.init,
    "config check": config_commands.check,
    "config show": config_commands.show,
    "config path": config_commands.path,
    "doctor": doctor,
}


def _option_line(option: Option) -> str:
    short = f"-{option.short}, " if option.short else "    "
    long = f"--{option.long}" + (f"={option.metavar}" if option.metavar else "")
    return f"  {short}{long:<18} {option.help}"


def help_text(invocation: Invocation) -> str:
    command, subcommand = invocation.command, invocation.subcommand
    chosen = subcommand or command
    words = " ".join(c.name for c in (command, subcommand) if c)
    listing = command.subcommands if command and not subcommand else ()
    if command is None:
        listing = COMMANDS
    usage = f"Usage: {APP_NAME} [OPTION]... {words or 'COMMAND'}"
    if listing and words:
        usage += " COMMAND"
    about = chosen.summary if chosen else "encrypted Linux backups to Proton Drive"
    lines = [usage, f"{about[0].upper()}{about[1:]}."]
    if listing:
        lines += ["", "Commands:"]
        lines += [f"  {c.name:<10} {c.summary}" for c in listing]
    lines += ["", "Options:"]
    own = chosen.options if chosen else ()
    lines += [_option_line(o) for o in (*own, *GLOBAL_OPTIONS)]
    return "\n".join(lines)


def _dispatch(invocation: Invocation, context: Context) -> Exit:
    command, subcommand = invocation.command, invocation.subcommand
    if command is None:
        raise UsageError("missing command")
    if command.subcommands and subcommand is None:
        raise UsageError(f"'{command.name}' needs a command")
    if not command.implemented:
        raise AppError(f"'{command.name}' is not implemented yet")
    if invocation.operands:
        raise UsageError(f"extra operand '{invocation.operands[0]}'")
    name = " ".join(c.name for c in (command, subcommand) if c)
    return HANDLERS[name](context)


def main(
    argv: Optional[Sequence[str]] = None,
    env: Optional[Mapping[str, str]] = None,
    out: Optional[TextIO] = None,
    err: Optional[TextIO] = None,
    system_dir: Path = SYSTEM_DIR,
) -> int:
    environment = os.environ if env is None else env
    console = Console(environment, out or sys.stdout, err or sys.stderr)
    try:
        invocation = parse(sys.argv[1:] if argv is None else argv, GLOBAL_OPTIONS, COMMANDS)
        options = invocation.options
        console.quiet = "quiet" in options
        console.verbose = "verbose" in options
        console.json = "json" in options
        if "help" in options:
            console.result(help_text(invocation))
            return Exit.OK
        if "version" in options:
            console.result(f"{APP_NAME} {VERSION}\n{LICENSE_NOTICE}")
            return Exit.OK
        return _dispatch(invocation, Context(environment, console, options, system_dir))
    except UsageError as error:
        console.error(str(error))
        print(f"Try '{APP_NAME} --help' for more information.", file=console.err)
        return error.exit_code
    except AppError as error:
        console.error(str(error))
        return error.exit_code
    except (KeyboardInterrupt, EOFError):
        console.error("interrupted")
        return Exit.INTERRUPTED
    except OSError as error:
        console.error(str(error))
        return Exit.FAILURE
