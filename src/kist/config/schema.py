"""Every configuration key: its type, default and extra checks."""

import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Optional

from ..constants import APP_NAME
from ..errors import ConfigError
from ..remote_path import RemoteRoot
from ..units import parse_duration, parse_size

Check = Callable[[Any], None]


@dataclass(frozen=True)
class Key:
    kind: str  # "str", "int", "bool" or "list" (of strings)
    default: Any
    check: Optional[Check] = None


def _size(value: str) -> None:
    parse_size(value)


def _duration(value: str) -> None:
    parse_duration(value)


def _rate(value: str) -> None:
    if parse_size(value) <= 0:
        raise ValueError("must be more than zero")


def _non_negative(value: int) -> None:
    if value < 0:
        raise ValueError("must not be negative")


def _not_empty(value: Any) -> None:
    if not value:
        raise ValueError("must not be empty")


def _non_empty_items(value: "list[str]") -> None:
    if any(not item.strip() for item in value):
        raise ValueError("must not contain empty strings")


def _paths(value: "list[str]") -> None:
    _not_empty(value)
    _non_empty_items(value)


def _remote(value: str) -> None:
    # {hostname} is expanded later; any valid name will do for the check.
    try:
        RemoteRoot.parse(value.replace("{hostname}", "host"))
    except ConfigError as error:
        raise ValueError(str(error)) from None


def _store(value: str) -> None:
    if value not in ("keychain", "pass"):
        raise ValueError('must be "keychain" or "pass"')


def _password_command(value: str) -> None:
    words = value.split()
    if words and words[0].rsplit("/", 1)[-1] in ("echo", "printf"):
        raise ValueError("must not contain the password itself; use a password manager")


# Flat "section.key" names, relative to a profile.
SCHEMA: "dict[str, Key]" = {
    "paths": Key("list", ["~", "/etc"], _paths),
    "exclude": Key(
        "list",
        ["~/.cache", "~/Downloads", "**/node_modules", "**/.venv", "**/__pycache__"],
        _non_empty_items,
    ),
    "exclude_caches": Key("bool", True),
    "one_file_system": Key("bool", True),
    "system_state.packages": Key("bool", True),
    "system_state.enabled_services": Key("bool", True),
    "repository.path": Key("str", f"~/.local/share/{APP_NAME}/repo", _not_empty),
    "repository.password_command": Key("str", "", _password_command),
    "repository.password_file": Key("str", ""),
    "repository.min_free_space": Key("str", "20GiB", _size),
    "remote.path": Key("str", "/my-files/Backups/{hostname}", _remote),
    "remote.max_size": Key("str", "400GiB", _size),
    "remote.credentials_store": Key("str", "keychain", _store),
    "remote.stall_timeout": Key("str", "5m", _duration),
    "remote.min_upload_rate": Key("str", "128KiB", _rate),
    "remote.retries": Key("int", 3, _non_negative),
    "retention.keep_daily": Key("int", 7, _non_negative),
    "retention.keep_weekly": Key("int", 4, _non_negative),
    "retention.keep_monthly": Key("int", 12, _non_negative),
    "retention.prune_every": Key("str", "30d", _duration),
    "schedule.calendar": Key("str", "daily", _not_empty),
    "schedule.randomized_delay": Key("str", "1h", _duration),
    "hooks.pre_backup": Key("list", [], _non_empty_items),
    "hooks.post_success": Key("list", [], _non_empty_items),
    "hooks.on_failure": Key("list", [], _non_empty_items),
}

# Root's "~" is /root, a session keyring is rarely available to it, and the user
# and system backups of one computer must not share a folder.
SYSTEM_DEFAULTS: "dict[str, Any]" = {
    "paths": ["/etc", "/root", "/home"],
    "exclude": [
        "/root/.cache",
        "/home/*/.cache",
        "/home/*/Downloads",
        "**/node_modules",
        "**/.venv",
        "**/__pycache__",
    ],
    "repository.path": f"/var/lib/{APP_NAME}/repo",
    "remote.path": "/my-files/Backups/{hostname}-system",
    "remote.credentials_store": "pass",
}

SECTIONS = frozenset(name.split(".")[0] for name in SCHEMA if "." in name)
DEFAULT_PROFILE = "default"

# What `config init` writes. Keep in step with SCHEMA (a test compares them).
TEMPLATE = f"""\
# Configuration for {APP_NAME}. Every key is optional; the values shown are the defaults.
# Never put a password or other secret in this file.
version = 1

[profile.default]
paths = ["~", "/etc"]
exclude = ["~/.cache", "~/Downloads", "**/node_modules", "**/.venv", "**/__pycache__"]
exclude_caches = true
one_file_system = true

[profile.default.system_state]
packages = true          # explicitly installed packages, per package manager
enabled_services = true

[profile.default.repository]
path = "~/.local/share/{APP_NAME}/repo"
password_command = ""    # for example: "pass show {APP_NAME}"
password_file = ""       # must be mode 0600
min_free_space = "20GiB"

[profile.default.remote]
path = "/my-files/Backups/{{hostname}}"
max_size = "400GiB"
credentials_store = "keychain"   # or "pass"
stall_timeout = "5m"
min_upload_rate = "128KiB"   # per second; slower than this counts as stalled
retries = 3

[profile.default.retention]
keep_daily = 7
keep_weekly = 4
keep_monthly = 12
prune_every = "30d"

[profile.default.schedule]
calendar = "daily"
randomized_delay = "1h"

[profile.default.hooks]
pre_backup = []
post_success = []
on_failure = []
"""


def template(system_scope: bool) -> str:
    """The configuration file that init writes, showing the defaults of the scope."""
    if not system_scope:
        return TEMPLATE
    lines, section = [], ""
    for line in TEMPLATE.splitlines():
        if line.startswith("["):
            section = line.strip("[]").removeprefix("profile.default").lstrip(".")
        key = line.split(" = ")[0]
        name = f"{section}.{key}" if section else key
        if name in SYSTEM_DEFAULTS:
            # A JSON string or list of strings is also valid TOML.
            line = f"{key} = {json.dumps(SYSTEM_DEFAULTS[name])}"
        lines.append(line)
    return "\n".join(lines) + "\n"
