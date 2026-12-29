"""Against the real Proton account. Writes only below a new test folder.

Needs PDBACKUP_LIVE_TEST=1, restic and proton-drive on PATH, and a completed
"proton-drive auth login". It leaves its folder, /my-files/pdbackup-live-test/TIME,
on Proton Drive for you to delete, and moves a few of its files to the trash.
"""

import io
import json
import os
import shutil
import time
from pathlib import Path

import pytest

from pdbackup.cli import main

pytestmark = pytest.mark.skipif(
    os.environ.get("PDBACKUP_LIVE_TEST") != "1", reason="set PDBACKUP_LIVE_TEST=1 to run"
)


def test_round_trip_on_proton_drive(tmp_path: Path) -> None:
    remote = f"/my-files/pdbackup-live-test/{time.strftime('%Y%m%d-%H%M%S')}"
    source = tmp_path / "data"
    source.mkdir()
    (source / "file").write_bytes(os.urandom(3_000_000))
    (source / "link").symlink_to("file")
    password = tmp_path / "password"
    password.write_text("live-test-password\n")
    password.chmod(0o600)
    repository = tmp_path / "repo"
    # HOME stays real so proton-drive finds its session; everything of ours is in tmp_path.
    env = {k: v for k, v in os.environ.items() if not k.startswith("PDBACKUP_")}
    env.update(
        XDG_CONFIG_HOME=str(tmp_path / "config"),
        XDG_STATE_HOME=str(tmp_path / "state"),
        PDBACKUP_PATHS=str(source),
        PDBACKUP_REMOTE_PATH=remote,
        PDBACKUP_REPOSITORY_PATH=str(repository),
        PDBACKUP_REPOSITORY_PASSWORD_FILE=str(password),
        PDBACKUP_REPOSITORY_MIN_FREE_SPACE="1B",
        PDBACKUP_SYSTEM_STATE_PACKAGES="false",
        PDBACKUP_SYSTEM_STATE_ENABLED_SERVICES="false",
    )

    def run(*argv: str) -> str:
        out, err = io.StringIO(), io.StringIO()
        code = main(list(argv), env, out, err, tmp_path / "etc")
        print(f"$ {' '.join(argv)}\n{out.getvalue()}{err.getvalue()}")
        assert code == 0, err.getvalue()
        return out.getvalue()

    print(f"remote folder: {remote}")
    run("init", "--recovery-saved")
    run("run")
    assert json.loads(run("sync", "--reconcile", "--json"))["uploaded"] == 0
    run("verify", "--sample=5")
    shutil.rmtree(repository)
    run("restore", "--from-remote", f"--target={tmp_path / 'out'}")
    restored = tmp_path / "out" / str(source).lstrip("/")
    assert (restored / "file").read_bytes() == (source / "file").read_bytes()
    assert (restored / "link").readlink() == Path("file")

    # A second snapshot, then retention, to exercise removal through the trash.
    (source / "file").write_bytes(os.urandom(3_000_000))
    run("backup")
    env.update(PDBACKUP_RETENTION_KEEP_DAILY="1", PDBACKUP_RETENTION_KEEP_WEEKLY="0")
    env.update(PDBACKUP_RETENTION_KEEP_MONTHLY="0")
    run("prune", "--yes")
    run("verify")
