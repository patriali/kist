"""The man page and completions must keep up with the parser, and the manual recovery must work."""

import subprocess
import sys
from pathlib import Path

import pytest
from conftest import ROOT, Backup

from pdbackup.args import Command
from pdbackup.cli import COMMANDS, GLOBAL_OPTIONS
from pdbackup.constants import VERSION

PROJECT = Path(__file__).parent.parent
ALL: "list[Command]" = [c for top in COMMANDS for c in (top, *top.subcommands)]
OPTIONS = {o.long for o in GLOBAL_OPTIONS} | {o.long for c in ALL for o in c.options}


@pytest.mark.parametrize(
    "file",
    [
        "man/pdbackup.1",
        "completions/pdbackup.bash",
        "completions/_pdbackup",
        "completions/pdbackup.fish",
    ],
)
def test_documents_every_command_and_option(file: str) -> None:
    text = (PROJECT / file).read_text().replace("\\-", "-")
    missing = [c.name for c in ALL if c.name not in text]
    # fish names long options with -l.
    missing += [o for o in OPTIONS if f"--{o}" not in text and f"-l {o}" not in text]
    assert missing == []


def test_versions_agree() -> None:
    for file in ("man/pdbackup.1", "packaging/PKGBUILD", "packaging/pdbackup.spec"):
        assert VERSION in (PROJECT / file).read_text(), file


def test_zipapp_runs_and_keeps_exit_codes(tmp_path: Path) -> None:
    pyz = tmp_path / "out.pyz"
    subprocess.run(
        [sys.executable, str(PROJECT / "packaging/build_zipapp.py"), str(pyz)], check=True
    )
    version = subprocess.run(
        [sys.executable, str(pyz), "--version"], capture_output=True, text=True
    )
    assert version.returncode == 0 and VERSION in version.stdout
    assert subprocess.run([sys.executable, str(pyz), "--bad"], capture_output=True).returncode == 2


def test_manual_recovery_from_the_guide(vault: Backup) -> None:
    """Run the commands in docs/RECOVERY.md, "By hand, without pdbackup"."""
    vault.add_file("a")
    vault.init()
    vault.ok("backup")
    vault.ok("sync")
    guide = (PROJECT / "docs/RECOVERY.md").read_text()
    block = guide.split("## By hand, without pdbackup")[1].split("```sh\n")[1].split("```")[0]
    folder = ROOT.rsplit("/", 1)[-1]
    script = block.replace("proton-drive auth login\n", "").replace("myhost", folder)
    script = script.replace("/my-files/Backups/" + folder, ROOT)
    env = {
        **vault.env,
        "PATH": f"{vault.bin}:/usr/bin:/bin",
        "RESTIC_PASSWORD_FILE": str(vault.password),
    }
    done = subprocess.run(["sh", "-eu", "-c", script], env=env, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    restored = vault.home / "restored" / str(vault.source).lstrip("/") / "a"
    assert restored.read_bytes() == (vault.source / "a").read_bytes()
