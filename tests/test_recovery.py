"""The test that matters: lose the computer, get the files back."""

import hashlib
import json
import os
import shutil
import signal
import stat
import subprocess
import sys
from pathlib import Path

import pytest
from conftest import ROOT, Backup

SRC = Path(__file__).parent.parent / "src"


def _tree(root: Path) -> "dict[str, tuple[object, ...]]":
    found: dict[str, tuple[object, ...]] = {}
    for path in [root, *root.rglob("*")]:
        info = path.lstat()
        name = str(path.relative_to(root))
        if path.is_symlink():
            found[name] = ("link", str(path.readlink()), info.st_mtime_ns)
        elif path.is_dir():
            found[name] = ("dir", stat.S_IMODE(info.st_mode), info.st_mtime_ns)
        else:
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            found[name] = ("file", stat.S_IMODE(info.st_mode), info.st_mtime_ns, digest)
    return found


def _populate(vault: Backup) -> None:
    vault.add_file("plain", 100_000)
    vault.add_file("deep/er/file [1] *?{x}", 10)
    vault.add_file("empty", 0)
    vault.add_file("secret").chmod(0o600)
    vault.add_file("tool.sh").chmod(0o755)
    (vault.source / "private").mkdir(mode=0o700)
    (vault.source / "link").symlink_to("plain")
    (vault.source / "dangling").symlink_to("/nowhere")
    os.utime(vault.source / "plain", ns=(1_000_000_123, 1_000_000_123))


def _new_machine(vault: Backup) -> None:
    """Only restic, proton-drive, this program and the password survive."""
    shutil.rmtree(vault.repository)
    shutil.rmtree(vault.home / ".local")
    vault.user_config.unlink()


def _recover(vault: Backup, *extra: str) -> "dict[str, tuple[object, ...]]":
    target = vault.home / "recovered"
    shutil.rmtree(target, ignore_errors=True)
    vault.ok(
        "restore",
        "--from-remote",
        f"--remote={ROOT}",
        f"--password-file={vault.password}",
        f"--target={target}",
        *extra,
    )
    return _tree(target / str(vault.source).lstrip("/"))


def test_full_recovery_on_a_new_machine(vault: Backup) -> None:
    _populate(vault)
    expected = _tree(vault.source)
    vault.init()
    vault.ok("backup")
    vault.ok("sync")
    _new_machine(vault)
    assert _recover(vault) == expected
    # The fresh manifest knows the remote, so nothing is uploaded again.
    vault.configure()
    vault.clear("journal")
    vault.ok("sync")
    assert vault.lines("journal") == []


@pytest.mark.parametrize("kind", ["truncate", "throttle", "bad_listing"])
def test_recovery_survives_bad_downloads(vault: Backup, kind: str) -> None:
    _populate(vault)
    expected = _tree(vault.source)
    vault.init()
    vault.ok("backup")
    vault.ok("sync")
    _new_machine(vault)
    vault.fault("list" if kind == "bad_listing" else "download", kind, times=2)
    assert _recover(vault) == expected


def test_recovery_refuses_a_damaged_remote_file(vault: Backup) -> None:
    _populate(vault)
    vault.init()
    vault.ok("backup")
    vault.ok("sync")
    pack = next(vault.remote_dir("data").rglob("?" * 64))
    pack.write_bytes(bytes(pack.stat().st_size))
    _new_machine(vault)
    run = vault.run(
        "restore", "--from-remote", f"--remote={ROOT}", f"--password-file={vault.password}"
    )
    assert run.code == 1 and "intact" in run.err


def test_restore_does_not_overwrite_by_default(vault: Backup) -> None:
    _populate(vault)
    vault.init()
    vault.ok("backup")
    target = vault.home / "out"
    target.mkdir()
    (target / "keep").write_text("mine")
    run = vault.run("restore", f"--target={target}")
    assert run.code == 1 and "--overwrite" in run.err
    vault.ok("restore", f"--target={target}", "--overwrite", "--include=*/plain")
    assert (target / str(vault.source).lstrip("/") / "plain").is_file()
    assert (target / "keep").read_text() == "mine"


# Kill the whole program after this many files have reached the remote.
@pytest.mark.parametrize("survive", [0, 1, 3, 5, 8, 9, 11, 13, 14, 15])
def test_recovery_after_the_sync_is_killed(vault: Backup, survive: int) -> None:
    _populate(vault)
    vault.init()
    vault.ok("backup")
    vault.ok("sync")
    states = [_tree(vault.source)]
    for number in range(4):
        vault.add_file(f"more{number}", 5000)
        vault.ok("backup")
        states.append(_tree(vault.source))

    (vault.fake / "die_after").write_text(str(survive))
    env = {**vault.env, "PYTHONPATH": str(SRC)}
    done = subprocess.run(
        [sys.executable, "-m", "pdbackup", "sync"], env=env, capture_output=True, text=True
    )
    assert done.returncode == -signal.SIGKILL, done.stderr

    # Whatever is up there now must be a complete, restorable backup.
    saved = vault.home / "saved-repo"
    shutil.copytree(vault.repository, saved)
    local_state = vault.home / "saved-state"
    shutil.copytree(vault.home / ".local/state", local_state)
    shutil.rmtree(vault.repository)
    fresh = vault.home / "fresh"
    assert _recover(vault, f"--repository={fresh}") in states

    # And running again on the original machine finishes the job.
    shutil.rmtree(fresh)
    saved.rename(vault.repository)
    shutil.rmtree(vault.home / ".local/state")
    local_state.rename(vault.home / ".local/state")
    vault.ok("sync")
    assert vault.remote_files() == vault.local_files()


def test_verify_finds_and_repairs_silent_damage(vault: Backup) -> None:
    _populate(vault)
    vault.init()
    vault.ok("backup")
    vault.ok("sync")
    pack = next(vault.remote_dir("data").rglob("?" * 64))
    pack.write_bytes(bytes(pack.stat().st_size))  # same size, same claimed SHA-1
    name = str(pack.relative_to(vault.remote_dir()))

    assert vault.run("verify").code == 0  # a listing cannot see it
    dry = vault.run("verify", "--sample=100", "--dry-run")
    assert dry.code == 1 and f"damaged: {name}" in dry.out
    fixed = vault.ok("verify", "--sample=100", "--json")
    assert json.loads(fixed.out)["repaired"] == [name]
    assert pack.read_bytes() == (vault.repository / name).read_bytes()


def test_verify_reports_missing_files(vault: Backup) -> None:
    _populate(vault)
    vault.init()
    vault.ok("backup")
    vault.ok("sync")
    next(vault.remote_dir("snapshots").iterdir()).unlink()
    run = vault.run("verify")
    assert run.code == 6 and "missing: snapshots/" in run.out
    vault.ok("sync")
    vault.ok("verify")
