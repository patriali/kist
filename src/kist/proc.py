"""Run external programs: argument lists only, never a shell, always a deadline."""

import contextlib
import os
import signal
import subprocess
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Optional


@dataclass(frozen=True)
class Result:
    returncode: int
    stdout: str
    stderr: str
    timed_out: bool = False


def run(
    argv: Sequence[str],
    env: Mapping[str, str],
    timeout: float,
    cwd: Optional[Path] = None,
    stdin: Optional[str] = None,
) -> Result:
    # A new session lets us kill helpers the program starts, too.
    process = subprocess.Popen(
        list(argv),
        env=dict(env),
        cwd=cwd,
        stdin=subprocess.DEVNULL if stdin is None else subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        encoding="utf-8",
        errors="replace",
        start_new_session=True,
        umask=0o077,
    )

    def kill() -> None:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(process.pid, signal.SIGKILL)

    try:
        out, err = process.communicate(stdin, timeout=timeout)
    except subprocess.TimeoutExpired:
        kill()
        out, err = process.communicate()
        return Result(process.returncode, out, err, timed_out=True)
    except BaseException:
        kill()
        process.wait()
        raise
    return Result(process.returncode, out, err)
