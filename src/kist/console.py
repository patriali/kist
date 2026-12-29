"""Results go to stdout; diagnostics go to stderr."""

import json
import os
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TextIO

from .constants import APP_NAME

_COLOURS = {"ok": "32", "warn": "33", "fail": "31", "skip": "2"}


@dataclass
class Console:
    env: Mapping[str, str]
    out: TextIO
    err: TextIO
    quiet: bool = False
    verbose: bool = False
    json: bool = False

    def result(self, text: str) -> None:
        try:
            print(text, file=self.out, flush=True)
        except BrokenPipeError:
            # "| head" stopped reading. The command still finishes its work.
            with Path(os.devnull).open("w") as devnull:
                os.dup2(devnull.fileno(), self.out.fileno())

    def data(self, value: Any) -> None:
        self.result(json.dumps(value, indent=2))

    def note(self, text: str) -> None:
        if not self.quiet:
            print(f"{APP_NAME}: {text}", file=self.err)

    def error(self, text: str) -> None:
        print(f"{APP_NAME}: {text}", file=self.err)

    def paint(self, status: str, text: str) -> str:
        if self.env.get("NO_COLOR") or not self.out.isatty():
            return text
        return f"\033[{_COLOURS[status]}m{text}\033[0m"

    @staticmethod
    def interactive() -> bool:
        return sys.stdin is not None and sys.stdin.isatty()
