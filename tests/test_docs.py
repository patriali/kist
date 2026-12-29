"""The man page and completions must keep up with the parser, and the manual recovery must work."""

import re
import subprocess
import sys
from pathlib import Path

import pytest
from conftest import ROOT, Backup

from pdbackup.args import Command
from pdbackup.cli import COMMANDS, GLOBAL_OPTIONS
from pdbackup.config.schema import SCHEMA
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


def test_guides_cover_every_setting_command_and_option() -> None:
    configuration = (PROJECT / "docs/configuration.md").read_text()
    assert [key for key in SCHEMA if f"`{key}`" not in configuration] == []
    commands = (PROJECT / "docs/commands.md").read_text()
    assert [c.name for c in ALL if c.name not in commands] == []
    assert [o for o in OPTIONS if f"--{o}" not in commands] == []


def test_links_between_documents_work() -> None:
    broken = []
    for file in (PROJECT / "README.md", *(PROJECT / "docs").glob("*.md")):
        for target in re.findall(r"\]\(([^)\s]+)\)", file.read_text()):
            if target.startswith("http"):
                continue
            name, _, anchor = target.partition("#")
            linked = file.parent / name if name else file
            if not linked.exists():
                broken.append((file.name, target))
                continue
            headings = re.findall(r"^#+ (.+)$", linked.read_text(), re.M) if anchor else []
            slugs = [re.sub(r"[^a-z0-9 _-]", "", h.lower()).replace(" ", "-") for h in headings]
            if anchor and anchor not in slugs:
                broken.append((file.name, target))
    assert broken == []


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
