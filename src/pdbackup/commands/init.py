"""Guided setup. Safe to run again: it only creates what is missing."""

import os
import secrets
import socket
from pathlib import Path

from ..config import Config, user_config_path
from ..config.schema import TEMPLATE
from ..constants import APP_NAME
from ..context import Context
from ..errors import AppError, ConfigError, Exit
from ..lock import single_instance
from ..proton import Proton
from ..restic import Restic, ResticError
from ..state import State
from .config import write_private


def _config_target(context: Context) -> Path:
    if context.config_file:
        return Path(context.config_file)
    if context.system_scope:
        return context.system_dir / "config.toml"
    return user_config_path(context.env)


def _generate_password(context: Context, config: Config, target: Path) -> Config:
    console = context.console
    if "yes" not in context.options:
        if not console.interactive():
            raise ConfigError(
                "no password is configured; use --yes to generate one, or set "
                "repository.password_command"
            )
        console.err.write(
            "No password is configured. Generate one and keep it in a file readable "
            "only by you? [Y/n] "
        )
        console.err.flush()
        if input().strip().lower() not in ("", "y", "yes"):
            raise ConfigError("set repository.password_command or password_file, then run again")
    secret = target.parent / f"password-{config.profile}"
    if not secret.exists():
        handle = os.open(secret, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(handle, "w") as stream:
            stream.write(secrets.token_urlsafe(32) + "\n")
    fragment = target.parent / "conf.d" / f"50-password-{config.profile}.toml"
    fragment.parent.mkdir(mode=0o700, exist_ok=True)
    # A TOML literal string: no escapes to get wrong.
    write_private(
        fragment,
        f"[profile.{config.profile}.repository]\npassword_file = '{secret}'\n",
    )
    return context.load_config()


def _show_recovery(context: Context, config: Config, restic: Restic) -> None:
    console = context.console
    say = console.error
    say("")
    say("RECOVERY DETAILS. If this computer is lost, you need these to get your files back.")
    say(f"  Proton Drive folder: {config.remote_root().path()}")
    if config["repository.password_command"]:
        say(f"  Password: the output of: {config['repository.password_command']}")
        say("  Make sure that password can be read without this computer.")
    else:
        secret = config.path("repository.password_file")
        # The password itself is only ever written to a terminal, never to a log.
        if console.err.isatty():
            say(f"  Password: {secret.read_text().strip()}")
        else:
            say(f"  Password: the contents of {secret}")
    say("Save the password somewhere else now: a password manager on your phone, or on paper.")
    say("Without it, nobody can decrypt the backup, including you.")
    say("")


def init(context: Context) -> Exit:
    console = context.console
    target = _config_target(context)
    if context.dry_run:
        console.result(f"would set up {target}, the repository and the remote folder")
        return Exit.OK
    if not target.exists():
        target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        # Fix the folder name now: some networks change the hostname.
        pinned = TEMPLATE.replace("Backups/{hostname}", f"Backups/{socket.gethostname()}")
        write_private(target, pinned)
        console.note(f"wrote {target}")
    config = context.load_config()

    with single_instance(context.state_dir):
        if not (config["repository.password_command"] or config["repository.password_file"]):
            config = _generate_password(context, config, target)
        restic = Restic(config, context.env, console)
        if (restic.repository / "config").exists():
            restic.output("cat", "config")  # proves the password opens it
            console.note(f"using the repository at {restic.repository}")
        else:
            restic.repository.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            try:
                restic.output("init", "--repository-version=2")
            except ResticError as error:
                raise AppError(f"cannot create the repository: {error}") from None
            console.note(f"created the repository at {restic.repository}")

        state = State(context.state_dir, config.profile)
        if not state.read().get("recovery_confirmed"):
            _show_recovery(context, config, restic)
            if "recovery-saved" not in context.options:
                if not console.interactive():
                    raise AppError(
                        "confirm that you saved the recovery details with --recovery-saved"
                    )
                console.err.write("Type 'saved' once you have saved them elsewhere: ")
                console.err.flush()
                if input().strip().lower() != "saved":
                    raise AppError("not confirmed; run init again when you are ready")
            state.update(recovery_confirmed=True)

        try:
            Proton(config, context.env).ensure_root()
            console.note("the folder on Proton Drive is ready")
        except AppError as error:
            console.note(f"the Proton Drive folder was not created yet: {error}")
            console.note("the first sync creates it")

    if not console.quiet:
        console.result(f"ready; make a first backup with: {APP_NAME} run")
    return Exit.OK
