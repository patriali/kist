"""Diagnose dependencies, login, disk space, permissions and the scheduler."""

import os
import re
import shutil
import stat
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from . import proc
from .config import Config
from .constants import APP_NAME, MIN_RESTIC, TESTED_PROTON_CLI
from .errors import Exit
from .system import System, proton_instructions, restic_instructions, which
from .units import format_size, parse_size

SYSTEMD_MARKER = Path("/run/systemd/system")
LOGIN_TIMEOUT = 60.0


@dataclass(frozen=True)
class Check:
    name: str
    status: str  # "ok", "warn", "fail" or "skip"
    message: str
    exit_code: Exit = Exit.FAILURE


def _version(text: str) -> "Optional[tuple[int, ...]]":
    match = re.search(r"(\d+)\.(\d+)\.(\d+)", text)
    return tuple(int(part) for part in match.groups()) if match else None


def _dotted(version: "tuple[int, ...]") -> str:
    return ".".join(map(str, version))


def _first_line(text: str) -> str:
    for line in text.splitlines():
        if line.strip() and not line.startswith("="):
            return line.strip()
    return "no error message"


def check_system(system: System) -> "list[Check]":
    python = _dotted(sys.version_info[:3])
    libc = "musl" if system.musl else "glibc"
    text = f"{system.distro}, {system.machine}, {libc}, Python {python}"
    checks = [Check("system", "ok" if system.arch else "warn", text)]
    if system.avx2 is False:
        checks.append(Check("cpu", "warn", proton_instructions(system)))
    return checks


def check_restic(system: System, env: Mapping[str, str]) -> Check:
    path = which("restic", env)
    if path is None:
        return Check("restic", "fail", f"not found; {restic_instructions(system)}")
    try:
        result = proc.run([path, "version"], env, timeout=30)
    except OSError as error:
        return Check("restic", "fail", f"cannot run {path}: {error}")
    version = _version(result.stdout)
    if result.returncode != 0 or version is None:
        return Check("restic", "fail", f"cannot read version from {path}")
    if version < MIN_RESTIC:
        return Check(
            "restic",
            "fail",
            f"{_dotted(version)} is too old, {_dotted(MIN_RESTIC)} or newer is required; "
            f"{restic_instructions(system)}",
        )
    return Check("restic", "ok", f"{_dotted(version)} at {path}")


def proton_env(env: Mapping[str, str], config: Optional[Config]) -> "dict[str, str]":
    child = dict(env)
    if config:
        child["PROTON_DRIVE_CREDENTIALS_STORE"] = config["remote.credentials_store"]
    # The CLI's log defaults to DEBUG.
    child.setdefault("PROTON_DRIVE_LOG_LEVEL", "INFO")
    return child


def check_proton(system: System, env: Mapping[str, str]) -> "tuple[Check, Optional[str]]":
    path = which("proton-drive", env)
    if path is None:
        return Check("proton-drive", "fail", f"not found; {proton_instructions(system)}"), None
    try:
        result = proc.run([path, "version"], proton_env(env, None), timeout=30)
    except OSError as error:
        return Check("proton-drive", "fail", f"cannot run {path}: {error}"), None
    if result.returncode == -4:  # SIGILL
        hint = "it crashed with an illegal instruction, so this CPU probably lacks AVX2"
        return Check("proton-drive", "fail", hint), None
    match = re.search(r"cli-drive[\w-]*@(\d+\.\d+\.\d+)", result.stdout)
    if result.returncode != 0 or result.timed_out or match is None:
        return Check("proton-drive", "fail", f"cannot read version from {path}"), None
    if match[1] != TESTED_PROTON_CLI:
        message = f"{match[1]} has not been tested with {APP_NAME} (tested: {TESTED_PROTON_CLI})"
        return Check("proton-drive", "warn", message), path
    return Check("proton-drive", "ok", f"{match[1]} at {path}"), path


def check_login(path: str, config: Config, env: Mapping[str, str]) -> Check:
    """Look up the configured remote folder, and nothing else, to test the session."""
    remote = config.remote_root().path()
    store = config["remote.credentials_store"]
    result = proc.run(
        [path, "filesystem", "info", "--json", remote],
        proton_env(env, config),
        timeout=LOGIN_TIMEOUT,
    )
    login = "proton-drive auth login"
    if store != "keychain":
        login = f"PROTON_DRIVE_CREDENTIALS_STORE={store} {login}"
    if result.timed_out:
        return Check("login", "fail", "proton-drive did not answer; is the network up?")
    if result.returncode == 0:
        return Check("login", "ok", f"logged in; {remote} exists")
    if "You need to login first" in result.stderr:
        return Check("login", "fail", f"not logged in; run: {login}", Exit.AUTH)
    if "Failed to load session from" in result.stderr:
        message = f"the credential store is locked or unavailable: {_first_line(result.stderr)}"
        return Check("login", "fail", message, Exit.AUTH)
    if "Node not found" in result.stderr:
        return Check("login", "ok", f"logged in; {remote} does not exist yet")
    return Check("login", "fail", _first_line(result.stderr))


def check_credentials_store(config: Config, env: Mapping[str, str]) -> Check:
    store = config["remote.credentials_store"]
    if store == "pass":
        if which("pass", env) is None:
            return Check("credential store", "fail", "pass is configured but not installed")
        return Check("credential store", "ok", "pass (its GPG key must unlock without a prompt)")
    if not env.get("DBUS_SESSION_BUS_ADDRESS"):
        return Check(
            "credential store",
            "warn",
            "keychain needs a Secret Service (GNOME Keyring, KWallet), but there is no "
            "D-Bus session here",
        )
    return Check("credential store", "ok", "keychain (needs GNOME Keyring or KWallet unlocked)")


def check_disk(config: Config) -> Check:
    repository = config.path("repository.path")
    existing = repository
    while not existing.exists() and existing != existing.parent:
        existing = existing.parent
    try:
        free = shutil.disk_usage(existing).free
    except OSError as error:
        return Check("disk space", "fail", f"cannot check {existing}: {error}")
    needed = parse_size(config["repository.min_free_space"])
    text = f"{format_size(free)} free for {repository}, minimum {format_size(needed)}"
    return Check("disk space", "ok" if free >= needed else "fail", text)


def check_password(config: Config) -> Check:
    if config["repository.password_command"]:
        return Check("password", "ok", "read from password_command")
    if not config["repository.password_file"]:
        return Check("password", "warn", "no password_command or password_file is configured")
    path = config.path("repository.password_file")
    try:
        mode = stat.S_IMODE(path.stat().st_mode)
    except OSError as error:
        return Check("password", "fail", f"cannot read password_file: {error}", Exit.CONFIG)
    if mode not in (0o600, 0o400):
        message = f"{path} has mode {mode:04o}; run: chmod 600 {path}"
        return Check("password", "fail", message, Exit.CONFIG)
    return Check("password", "ok", f"read from {path}")


def check_permissions(config: Config) -> "list[Check]":
    # Hooks and password_command are executed, so others must not edit the config.
    status = "fail" if os.geteuid() == 0 else "warn"
    checks = [
        Check("permissions", status, f"{file} is writable by other users")
        for file in config.files
        if file.stat().st_mode & 0o022
    ]
    missing = [p for p in config["paths"] if not Path(os.path.expanduser(p)).exists()]  # noqa: PTH111
    if missing:
        checks.append(Check("sources", "warn", f"do not exist: {', '.join(missing)}"))
    return checks


def check_scheduler(config: Optional[Config], env: Mapping[str, str]) -> Check:
    if SYSTEMD_MARKER.is_dir():
        text = "systemd"
        if config and config["remote.credentials_store"] == "keychain":
            text += (
                ". A user timer that runs without a login session may find the keyring "
                "locked, and the upload would then fail"
            )
        return Check("scheduler", "ok", text)
    if which("crontab", env):
        return Check("scheduler", "ok", "cron (systemd is not running)")
    return Check("scheduler", "warn", "neither systemd nor cron is available")


def diagnose(system: System, config: Optional[Config], env: Mapping[str, str]) -> "list[Check]":
    checks = check_system(system)
    checks.append(check_restic(system, env))
    proton_check, proton_path = check_proton(system, env)
    checks.append(proton_check)
    if config:
        checks.append(check_credentials_store(config, env))
        if proton_path:
            checks.append(check_login(proton_path, config, env))
        else:
            checks.append(Check("login", "skip", "needs proton-drive"))
        checks.append(check_password(config))
        checks.append(check_disk(config))
        checks += check_permissions(config)
    checks.append(check_scheduler(config, env))
    return checks


def exit_code(checks: "list[Check]") -> Exit:
    failed = {check.exit_code for check in checks if check.status == "fail"}
    for code in (Exit.CONFIG, Exit.AUTH, Exit.FAILURE):
        if code in failed:
            return code
    return Exit.OK
