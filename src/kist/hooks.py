"""User commands run around a backup. Split like a shell would, run without one."""

import shlex
import subprocess
from collections.abc import Mapping

from .console import Console
from .constants import HOOK_STATUS_ENV
from .errors import AppError

HOOK_TIMEOUT = 3600.0


def run_hooks(
    commands: "list[str]", env: Mapping[str, str], console: Console, status: str, fatal: bool
) -> None:
    for command in commands:
        try:
            subprocess.run(
                shlex.split(command),
                env={**env, HOOK_STATUS_ENV: status},
                stdin=subprocess.DEVNULL,
                stdout=console.err if console.err.isatty() else subprocess.DEVNULL,
                timeout=HOOK_TIMEOUT,
                check=True,
            )
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            # The command line may hold a token, so only its first word is shown.
            name = command.split()[0]
            message = f"hook '{name}' failed: {type(error).__name__}"
            if fatal:
                raise AppError(message) from None
            console.error(message)
