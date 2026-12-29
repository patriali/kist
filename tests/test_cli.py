import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
from conftest import Sandbox

from pdbackup.args import parse
from pdbackup.cli import COMMANDS, GLOBAL_OPTIONS
from pdbackup.errors import UsageError

SRC = Path(__file__).parent.parent / "src"


@pytest.mark.parametrize(
    "argv",
    [
        ["--config=f", "-p", "work", "config", "show", "--origin"],
        ["config", "--config", "f", "show", "-pwork", "--origin"],
        ["config", "show", "--origin", "--profile=work", "-cf"],
    ],
)
def test_option_forms_and_order(argv: "list[str]") -> None:
    got = parse(argv, GLOBAL_OPTIONS, COMMANDS)
    assert got.options == {"config": "f", "profile": "work", "origin": ""}
    assert got.subcommand is not None and got.subcommand.name == "show"


def test_bundled_flags_and_end_of_options() -> None:
    got = parse(["-qnv", "restore", "a", "-y", "--", "-b", "--json"], GLOBAL_OPTIONS, COMMANDS)
    assert set(got.options) == {"quiet", "dry-run", "verbose", "yes"}
    assert got.operands == ["a", "-b", "--json"]


@pytest.mark.parametrize(
    "argv",
    [["--nope"], ["-z"], ["--config"], ["--quiet=1"], ["frob"], ["config", "frob"], ["--origin"]],
)
def test_bad_arguments(argv: "list[str]") -> None:
    with pytest.raises(UsageError):
        parse(argv, GLOBAL_OPTIONS, COMMANDS)


@pytest.mark.parametrize("argv", [[], ["config"], ["--bad"], ["doctor", "extra"]])
def test_usage_errors(box: Sandbox, argv: "list[str]") -> None:
    run = box.run(*argv)
    assert run.code == 2
    assert run.out == ""
    assert run.err.startswith("pdbackup: ")
    assert run.err.endswith("Try 'pdbackup --help' for more information.\n")


@pytest.mark.parametrize("argv", [["--help"], ["config", "--help"], ["config", "show", "-h"]])
def test_help(box: Sandbox, argv: "list[str]") -> None:
    run = box.run(*argv)
    assert (run.code, run.err) == (0, "")
    assert run.out.startswith("Usage: pdbackup")


def test_version_layout(box: Sandbox) -> None:
    run = box.run("--version")
    assert run.code == 0
    assert re.match(r"pdbackup \d+\.\d+\.\d+\nCopyright \(C\) ", run.out)


def test_unimplemented_command_says_so(box: Sandbox) -> None:
    run = box.run("backup")
    assert run.code == 1
    assert run.err == "pdbackup: 'backup' is not implemented yet\n"


def test_runs_as_a_module() -> None:
    env = {**os.environ, "PYTHONPATH": str(SRC)}
    done = subprocess.run(
        [sys.executable, "-m", "pdbackup", "--version"], env=env, capture_output=True, text=True
    )
    assert done.returncode == 0 and done.stdout.startswith("pdbackup ")


def test_name_is_written_in_one_place() -> None:
    offenders = [
        f"{file.relative_to(SRC)}:{number}"
        for file in (SRC / "pdbackup").rglob("*.py")
        if file.name != "constants.py" and "_vendor" not in file.parts
        for number, line in enumerate(file.read_text().splitlines(), 1)
        if "pdbackup" in line.lower()
    ]
    assert offenders == []
