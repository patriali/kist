"""Running restic. The password reaches it only through its environment variables."""

import contextlib
import json
import signal
import subprocess
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any, Optional

from .config import Config
from .console import Console
from .constants import APP_NAME, MIN_RESTIC
from .errors import AppError, ConfigError, Locked
from .system import detect, restic_instructions, which


class ResticError(AppError):
    def __init__(self, returncode: int, message: str) -> None:
        super().__init__(message)
        self.returncode = returncode


def _readable(stderr: str) -> str:
    """With --json, restic reports errors as JSON; return just their messages."""
    lines = []
    for line in stderr.strip().splitlines():
        with contextlib.suppress(ValueError, KeyError, TypeError):
            line = str(json.loads(line)["message"])
        lines.append(line)
    return "\n".join(lines)


class Restic:
    def __init__(
        self,
        config: Config,
        env: Mapping[str, str],
        console: Console,
        password: Optional[str] = None,
    ) -> None:
        self.config = config
        self.console = console
        self.repository = config.path("repository.path")
        path = which("restic", env)
        if path is None:
            raise AppError(f"restic not found; {restic_instructions(detect(env))}")
        self.binary = path
        # Inherited RESTIC_* variables could silently point somewhere else.
        self.env = {k: v for k, v in env.items() if not k.startswith("RESTIC_")}
        self.env["RESTIC_REPOSITORY"] = str(self.repository)
        if password is not None:
            # Typed by the user; passed in the environment, never as an argument.
            self.env["RESTIC_PASSWORD"] = password
        elif config["repository.password_command"]:
            self.env["RESTIC_PASSWORD_COMMAND"] = config["repository.password_command"]
        elif config["repository.password_file"]:
            self.env["RESTIC_PASSWORD_FILE"] = str(config.path("repository.password_file"))
        elif not console.interactive():
            raise ConfigError(
                "no password source; set repository.password_command or "
                "repository.password_file in the configuration"
            )
        self._check_version(env)

    def _check_version(self, env: Mapping[str, str]) -> None:
        output = subprocess.run(
            [self.binary, "version"], env=self.env, capture_output=True, text=True
        ).stdout.split()
        try:
            version = tuple(int(part) for part in output[1].split("-")[0].split("."))
        except (IndexError, ValueError):
            raise AppError(f"cannot read the version of {self.binary}") from None
        if version < MIN_RESTIC:
            needed = ".".join(map(str, MIN_RESTIC))
            raise AppError(
                f"restic {output[1]} is too old, {needed} or newer is required; "
                f"{restic_instructions(detect(env))}"
            )

    def _failure(self, returncode: int, detail: str) -> AppError:
        if returncode == 10:
            return ResticError(
                10, f"no repository at {self.repository}; run '{APP_NAME} init' first"
            )
        if returncode == 11:
            return Locked(
                "the restic repository is locked; if nothing else is using it, run: "
                f"restic -r {self.repository} unlock"
            )
        if returncode == 12:
            return ResticError(12, "wrong repository password")
        if returncode in (130, -signal.SIGINT):
            raise KeyboardInterrupt
        return ResticError(returncode, detail or f"restic failed with exit code {returncode}")

    def output(self, *args: str) -> str:
        """Run restic and return its stdout."""
        done = subprocess.run(
            [self.binary, *args], env=self.env, capture_output=True, text=True, errors="replace"
        )
        if done.returncode != 0:
            raise self._failure(done.returncode, _readable(done.stderr))
        return done.stdout

    def stream(
        self,
        args: Sequence[str],
        on_message: "Optional[Callable[[dict[str, Any]], None]]" = None,
        allowed: "tuple[int, ...]" = (0,),
        cwd: Optional[Path] = None,
    ) -> int:
        """Run restic, passing JSON messages to on_message and the rest to stderr."""
        process = subprocess.Popen(
            [self.binary, *args],
            env=self.env,
            cwd=cwd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            errors="replace",
        )
        errors = []
        try:
            assert process.stdout is not None  # noqa: S101
            for line in process.stdout:
                try:
                    message = json.loads(line)
                except ValueError:
                    message = None
                if not isinstance(message, dict):
                    # Kept for the error message if restic fails.
                    errors.append(line.rstrip())
                    if self.console.verbose:
                        self.console.note(line.rstrip())
                elif on_message:
                    on_message(message)
            returncode = process.wait()
        except BaseException:
            # SIGINT lets restic remove its repository lock.
            process.send_signal(signal.SIGINT)
            process.wait()
            raise
        if returncode not in allowed:
            raise self._failure(returncode, "\n".join(errors[-5:]))
        return returncode
