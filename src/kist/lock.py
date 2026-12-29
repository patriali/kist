"""One instance at a time, using flock for the whole run."""

import contextlib
import fcntl
import os
from collections.abc import Iterator
from pathlib import Path

from .errors import Locked


@contextlib.contextmanager
def single_instance(state_dir: Path) -> Iterator[None]:
    state_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    handle = os.open(state_dir / "lock", os.O_RDWR | os.O_CREAT, 0o600)
    try:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Locked("another instance is running") from None
        yield
    finally:
        os.close(handle)
