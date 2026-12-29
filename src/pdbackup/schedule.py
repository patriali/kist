"""A daily job: a systemd timer, or a crontab line where systemd is absent."""

import hashlib
import shlex
import socket
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Optional

from . import proc
from .config import Config
from .constants import APP_NAME
from .context import Context, xdg
from .doctor import SYSTEMD_MARKER
from .errors import AppError
from .system import which
from .units import parse_duration

SYSTEM_UNIT_DIR = Path("/etc/systemd/system")


def program() -> "list[str]":
    """The command that starts this program from a job with a bare environment."""
    started = Path(sys.argv[0]).resolve()
    if started.is_file() and started.name.startswith(APP_NAME):
        if started.suffix == ".pyz":
            return [sys.executable, str(started)]
        return [str(started)]
    return [sys.executable, "-m", APP_NAME]


def _job_path(env: Mapping[str, str]) -> str:
    found = [which(tool, env) for tool in ("restic", "proton-drive", "pass")]
    directories = [str(Path(p).parent) for p in found if p]
    directories += ["/usr/local/bin", "/usr/bin", "/bin"]
    return ":".join(dict.fromkeys(directories))


def _run_arguments(context: Context, config: Config, extra: "list[str]") -> "list[str]":
    args = [*program(), "run", "--quiet", f"--profile={config.profile}", *extra]
    if context.system_scope:
        args.append("--system")
    if context.config_file:
        args.append(f"--config={Path(context.config_file).absolute()}")
    return args


def unit_name(config: Config) -> str:
    return APP_NAME if config.profile == "default" else f"{APP_NAME}-{config.profile}"


def _quote_unit(word: str) -> str:
    # systemd expands % and $ itself.
    escaped = word.replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%")
    return '"' + escaped.replace("$", "$$") + '"'


def units(context: Context, config: Config) -> "dict[str, str]":
    name = unit_name(config)
    command = " ".join(map(_quote_unit, _run_arguments(context, config, [])))
    delay = parse_duration(config["schedule.randomized_delay"])
    service = f"""[Unit]
Description={APP_NAME} backup ({config.profile})
Wants=network-online.target
After=network-online.target

[Service]
Type=oneshot
# 3 means some source files could not be read; the backup was still made.
SuccessExitStatus=3
Environment={_quote_unit("PATH=" + _job_path(context.env)).replace("$$", "$")}
ExecStart={command}
Nice=10
IOSchedulingClass=idle
"""
    timer = f"""[Unit]
Description=Schedule for {name}

[Timer]
OnCalendar={config["schedule.calendar"]}
RandomizedDelaySec={delay}
Persistent=true

[Install]
WantedBy=timers.target
"""
    return {f"{name}.service": service, f"{name}.timer": timer}


def unit_dir(context: Context) -> Path:
    if context.system_scope:
        return SYSTEM_UNIT_DIR
    return xdg(context.env, "XDG_CONFIG_HOME", ".config") / "systemd" / "user"


def uses_systemd() -> bool:
    return SYSTEMD_MARKER.is_dir()


def _systemctl(context: Context, *args: str) -> None:
    path = which("systemctl", context.env)
    if path is None:
        raise AppError("systemctl not found")
    scope = [] if context.system_scope else ["--user"]
    result = proc.run([path, *scope, *args], context.env, timeout=60)
    if result.returncode != 0:
        raise AppError(f"systemctl {args[0]} failed: {result.stderr.strip()}")


def cron_line(context: Context, config: Config) -> str:
    """cron has no catch-up, so run often and let --if-due decide."""
    calendar = config["schedule.calendar"]
    if calendar not in ("hourly", "daily", "weekly", "monthly"):
        raise AppError(
            f'cron needs schedule.calendar to be "hourly", "daily", "weekly" or "monthly", '
            f"not {calendar!r}"
        )
    # A minute that differs between machines stands in for a random delay.
    minute = int(hashlib.sha256(socket.gethostname().encode()).hexdigest(), 16) % 60
    words = _run_arguments(context, config, ["--if-due"])
    command = " ".join(map(shlex.quote, ["env", "PATH=" + _job_path(context.env), *words]))
    # cron turns an unescaped % into a newline.
    return f"{minute} * * * * {command.replace('%', chr(92) + '%')}"


def _markers(config: Config) -> "tuple[str, str]":
    name = unit_name(config)
    return f"# BEGIN {name}", f"# END {name}"


def _crontab(context: Context, text: Optional[str] = None) -> str:
    path = which("crontab", context.env)
    if path is None:
        raise AppError("neither systemd nor cron is available")
    if text is None:
        result = proc.run([path, "-l"], context.env, timeout=60)
        if result.returncode != 0:
            if "no crontab" in result.stderr:
                return ""
            raise AppError(f"cannot read the crontab: {result.stderr.strip()}")
        return result.stdout
    done = proc.run([path, "-"], context.env, timeout=60, stdin=text)
    if done.returncode != 0:
        raise AppError(f"cannot write the crontab: {done.stderr.strip()}")
    return text


def _without_block(table: str, config: Config) -> "list[str]":
    begin, end = _markers(config)
    kept, inside = [], False
    for line in table.splitlines():
        if line == begin:
            inside = True
        elif line == end:
            inside = False
        elif not inside:
            kept.append(line)
    return kept


def install(context: Context, config: Config) -> str:
    if uses_systemd():
        directory = unit_dir(context)
        files = units(context, config)
        directory.mkdir(parents=True, exist_ok=True)
        for name, text in files.items():
            (directory / name).write_text(text, encoding="utf-8")
        _systemctl(context, "daemon-reload")
        _systemctl(context, "enable", "--now", f"{unit_name(config)}.timer")
        return f"installed and enabled {unit_name(config)}.timer in {directory}"
    begin, end = _markers(config)
    lines = _without_block(_crontab(context), config)
    lines += [begin, cron_line(context, config), end]
    _crontab(context, "\n".join(lines) + "\n")
    return "added a job to your crontab"


def remove(context: Context, config: Config) -> str:
    if uses_systemd():
        directory = unit_dir(context)
        name = unit_name(config)
        if not (directory / f"{name}.timer").exists():
            return "no timer is installed"
        _systemctl(context, "disable", "--now", f"{name}.timer")
        for suffix in ("timer", "service"):
            (directory / f"{name}.{suffix}").unlink(missing_ok=True)
        _systemctl(context, "daemon-reload")
        return f"removed {name}.timer"
    table = _crontab(context)
    lines = _without_block(table, config)
    if len(lines) == len(table.splitlines()):
        return "no job is installed"
    _crontab(context, "".join(f"{line}\n" for line in lines))
    return "removed the job from your crontab"


def show(context: Context, config: Config) -> str:
    if uses_systemd():
        directory = unit_dir(context)
        installed = [directory / n for n in units(context, config) if (directory / n).exists()]
        if not installed:
            return "no timer is installed"
        return "\n".join(f"# {f}\n{f.read_text()}" for f in installed).rstrip()
    begin, end = _markers(config)
    table = _crontab(context).splitlines()
    if begin not in table:
        return "no job is installed"
    return "\n".join(table[table.index(begin) : table.index(end) + 1])


def preview(context: Context, config: Config) -> str:
    if uses_systemd():
        return "\n".join(f"# {n}\n{t}" for n, t in units(context, config).items()).rstrip()
    return cron_line(context, config)
