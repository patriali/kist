import io
import json
import os
import shutil
import subprocess
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest

from pdbackup import proton
from pdbackup.cli import main
from pdbackup.repo import scan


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


ROOT = "/my-files/Backups/box"


def find_restic() -> str:
    found = os.environ.get("PDBACKUP_TEST_RESTIC") or shutil.which("restic")
    if not found:
        pytest.fail("the integration tests need restic; set PDBACKUP_TEST_RESTIC to its path")
    return found


class Backup(Sandbox):
    """A sandbox with real restic, the fake proton-drive and something to back up."""

    def __init__(self, root: Path) -> None:
        super().__init__(root)
        self.fake = root / "proton"
        self.fake.mkdir()
        self.source = self.home / "data"
        self.source.mkdir()
        self.repository = self.home / ".local/share/pdbackup/repo"
        self.password = self.write(self.home / "password", "correct horse\n")
        self.password.chmod(0o600)
        (self.bin / "restic").symlink_to(Path(find_restic()).resolve())
        script = Path(__file__).with_name("fake_proton_drive.py")
        self.stub("proton-drive", f'exec "{sys.executable}" "{script}" "$@"')
        self.env.update(
            PATH=f"{self.bin}",
            FAKE_PD=str(self.fake),
            FAKE_PD_ROOT=ROOT,
            XDG_CACHE_HOME=str(root / "cache"),
        )
        self.configure()

    def configure(self, **remote: str) -> None:
        settings = {"path": ROOT, "max_size": "1GiB", **remote}
        lines = "".join(f"{key} = '{value}'\n" for key, value in settings.items())
        self.write(
            self.user_config,
            f"[profile.default]\npaths = ['{self.source}']\nexclude = []\n"
            "[profile.default.system_state]\npackages = false\nenabled_services = false\n"
            f"[profile.default.repository]\npassword_file = '{self.password}'\n"
            "min_free_space = '1B'\n"
            f"[profile.default.remote]\n{lines}",
        )

    def add_file(self, name: str, size: int = 2000) -> Path:
        path = self.source / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(os.urandom(size))
        return path

    def init(self) -> None:
        self.restic("init")

    def restic(self, *args: str) -> str:
        env = {
            **self.env,
            "RESTIC_REPOSITORY": str(self.repository),
            "RESTIC_PASSWORD_FILE": str(self.password),
        }
        done = subprocess.run(
            [str(self.bin / "restic"), *args], env=env, check=True, capture_output=True, text=True
        )
        return done.stdout

    def ok(self, *argv: str) -> Run:
        run = self.run(*argv)
        assert run.code == 0, run.err
        return run

    def fault(self, command: str, kind: str, times: int = 1, after: int = 0) -> None:
        fault = {"command": command, "kind": kind, "times": times, "after": after}
        (self.fake / "faults.json").write_text(json.dumps([fault]))

    def remote_dir(self, *below: str) -> Path:
        return self.fake.joinpath("drive", ROOT.lstrip("/"), *below)

    def remote_files(self) -> "set[str]":
        root = self.remote_dir()
        return {str(p.relative_to(root)) for p in root.rglob("*") if p.is_file()}

    def local_files(self) -> "set[str]":
        return {f.path for f in scan(self.repository)}

    def lines(self, name: str) -> "list[str]":
        file = self.fake / name
        return file.read_text().splitlines() if file.exists() else []

    def clear(self, name: str) -> None:
        (self.fake / name).unlink(missing_ok=True)


@pytest.fixture
def vault(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> "Iterator[Backup]":
    monkeypatch.setattr(proton, "BACKOFF_BASE", 0.0)
    built = Backup(tmp_path)
    yield built
    assert built.lines("violations") == []
