import io
from dataclasses import dataclass
from pathlib import Path

import pytest

from pdbackup.cli import main


@dataclass
class Run:
    code: int
    out: str
    err: str


class Sandbox:
    """An isolated HOME, /etc directory and PATH. Nothing real is read."""

    def __init__(self, root: Path) -> None:
        self.home = root / "home"
        self.system_dir = root / "etc"
        self.bin = root / "bin"
        for directory in (self.home, self.system_dir, self.bin):
            directory.mkdir()
        self.env = {"HOME": str(self.home), "PATH": str(self.bin)}
        self.user_config = self.home / ".config" / "pdbackup" / "config.toml"

    def write(self, path: Path, text: str) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return path

    def stub(self, name: str, script: str) -> None:
        self.write(self.bin / name, f"#!/bin/sh\n{script}\n").chmod(0o755)

    def run(self, *argv: str) -> Run:
        out, err = io.StringIO(), io.StringIO()
        code = main(list(argv), self.env, out, err, self.system_dir)
        return Run(code, out.getvalue(), err.getvalue())


@pytest.fixture
def box(tmp_path: Path) -> Sandbox:
    return Sandbox(tmp_path)
