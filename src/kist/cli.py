"""Command-line entry point."""

import os
import signal
import sys
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Optional, TextIO

from .args import Command, Invocation, Option, parse
from .commands import config as config_commands
from .commands import schedule as schedule_commands
from .commands.backup import backup
from .commands.doctor import doctor
from .commands.init import init
from .commands.prune import prune
from .commands.restore import restore
from .commands.run import run
from .commands.snapshots import list_snapshots
from .commands.status import status
from .commands.sync import sync
from .commands.verify import verify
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
    Option("system", help="system scope: back up as root with /etc configuration"),
    Option("json", help="print results as JSON"),
    Option("help", "h", help="show help and exit"),
    Option("version", "V", help="show version and exit"),
)


COMMANDS = (
    Command(
        "init",
        "set up configuration, repository, password and remote folder",
        options=(Option("recovery-saved", help="confirm the recovery details are saved"),),
    ),
    Command(
        "run",
        "back up, upload, and apply retention if due",
        options=(Option("if-due", help="do nothing if a recent run succeeded"),),
    ),
    Command("backup", "take a local snapshot"),
    Command(
        "sync",
        "mirror the repository to Proton Drive",
        options=(Option("reconcile", help="list the remote again before comparing"),),
    ),
    Command(
        "list",
        "show snapshots, or the files in one",
        operands="SNAPSHOT PATH",
        options=(
            Option("long", "l", help="show permissions, owner, size and time"),
            Option("human-readable", help="show sizes as KiB, MiB, ..."),
            Option("sort-size", "S", help="largest first"),
            Option("sort-time", "t", help="newest first"),
            Option("sort-extension", "X", help="sort by extension"),
            Option("unsorted", "U", help="keep the snapshot's order"),
            Option("sort", "", "WORD", "name, size, time, extension or none"),
            Option("reverse", "r", help="reverse the order"),
            Option("group-directories-first", help="list directories before files"),
            Option("directory", "d", help="show PATH itself, not its contents"),
            Option("max-depth", "", "N", "go at most N levels below PATH"),
            Option("type", "", "TYPE", "only files (f), directories (d) or links (l)"),
        ),
    ),
    Command(
        "restore",
        "restore files",
        operands="SNAPSHOT",
        options=(
            Option("target", "t", "DIR", "restore into DIR (default: a new directory)"),
            Option("include", "i", "PATTERN", "restore only matching paths", repeat=True),
            Option("overwrite", help="allow existing files to be replaced"),
            Option("from-remote", help="download the repository from Proton Drive first"),
            Option("remote", "", "PATH", "Proton Drive folder holding the backup"),
            Option("repository", "", "DIR", "local repository to use"),
            Option("password-file", "", "FILE", "read the repository password from FILE"),
        ),
    ),
    Command(
        "verify",
        "check the repository and the remote copy",
        options=(Option("sample", "", "N", "download N random files and check their hashes"),),
    ),
    Command("prune", "apply the retention policy locally, then remotely"),
    Command("status", "show the last success, sizes and pending uploads"),
    Command(
        "schedule",
        "install, remove or show the daily job",
        subcommands=(
            Command("install", "create and enable the job"),
            Command("remove", "disable and delete the job"),
            Command("show", "print the installed job"),
        ),
    ),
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
    "init": init,
    "run": run,
    "backup": backup,
    "sync": sync,
    "list": list_snapshots,
    "restore": restore,
    "verify": verify,
    "prune": prune,
    "status": status,
    "schedule install": schedule_commands.install,
    "schedule remove": schedule_commands.remove,
    "schedule show": schedule_commands.show,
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
    if chosen:
        usage += "".join(f" [{name}]" for name in chosen.operands.split())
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
    chosen = subcommand or command
    allowed = len(chosen.operands.split())
    if len(invocation.operands) > allowed:
        raise UsageError(f"extra operand '{invocation.operands[allowed]}'")
    context.operands = invocation.operands
    if context.system_scope and os.geteuid() != 0:
        raise AppError("--system must be run as root")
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
    if argv is None:
        # systemd stops jobs with SIGTERM; clean up the same way as for Ctrl-C.
        signal.signal(signal.SIGTERM, signal.default_int_handler)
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
