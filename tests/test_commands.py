"""init, run, prune, status, hooks, schedule and system state."""

import json
import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest
from conftest import Backup, Sandbox
from test_cli import SRC

from kist import schedule, sysstate
from kist.doctor import SYSTEMD_MARKER


def test_init_from_nothing(vault: Backup) -> None:
    vault.user_config.unlink()
    vault.env["FAKE_PD_ROOT"] = "/my-files/Backups/" + __import__("socket").gethostname()
    refused = vault.run("init")
    assert refused.code == 4 and "--yes" in refused.err
    unconfirmed = vault.run("init", "--yes")
    assert unconfirmed.code == 1 and "--recovery-saved" in unconfirmed.err
    done = vault.ok("init", "--yes", "--recovery-saved")
    secret = vault.user_config.parent / "password-default"
    assert stat.S_IMODE(secret.stat().st_mode) == 0o600
    password = secret.read_text().strip()
    # stderr is not a terminal here, so the password must not appear in it.
    assert password not in unconfirmed.err + done.err + done.out
    assert (vault.repository / "config").is_file()
    assert vault.fake.joinpath("drive", vault.env["FAKE_PD_ROOT"].lstrip("/")).is_dir()
    again = vault.ok("init")
    assert "RECOVERY" not in again.err and "using the repository" in again.err


def test_init_without_login_still_sets_up(vault: Backup) -> None:
    vault.fault("*", "expired", times=99)
    run = vault.ok("init", "--recovery-saved")
    assert "not created yet" in run.err and (vault.repository / "config").is_file()


def test_run_status_and_hooks(vault: Backup) -> None:
    vault.init()
    vault.add_file("a")
    log = vault.home / "hooks"
    vault.stub("hook", f'echo "$1 $KIST_HOOK_STATUS" >> "{log}"')
    hooks = "".join(
        f"{name} = ['hook {name}']\n" for name in ("pre_backup", "post_success", "on_failure")
    )
    vault.write(
        vault.user_config, vault.user_config.read_text() + "[profile.default.hooks]\n" + hooks
    )
    vault.ok("run")
    assert log.read_text().splitlines() == ["pre_backup starting", "post_success success"]
    assert vault.remote_files() == vault.local_files()
    status = json.loads(vault.ok("status", "--json").out)
    assert status["pending_files"] == 0 and status["snapshots"] == 1
    assert status["last_success"] and status["last_prune"] and not status["last_error"]
    assert "waiting to upload: 0 files" in vault.ok("status").out

    log.unlink()
    vault.add_file("b")
    vault.fault("*", "expired", times=99)
    assert vault.run("run").code == 5
    assert log.read_text().splitlines() == ["pre_backup starting", "on_failure failure"]
    status = json.loads(vault.ok("status", "--json").out)
    assert "not logged in" in status["last_error"] and status["pending_files"] > 0


@pytest.mark.skipif(os.geteuid() == 0, reason="root can read everything")
def test_failed_upload_exits_6_and_unreadable_source_exits_3(vault: Backup) -> None:
    vault.init()
    secret = vault.add_file("locked")
    secret.chmod(0)
    run = vault.run("run")
    assert run.code == 3, run.err
    assert vault.remote_files() == vault.local_files()
    status = json.loads(vault.ok("status", "--json").out)
    assert status["last_success"] and status["last_partial"]
    secret.chmod(0o600)
    vault.add_file("more")
    vault.fault("upload", "throttle", times=99)
    assert vault.run("run").code == 6


def test_failing_pre_backup_hook_stops_the_run(vault: Backup) -> None:
    vault.init()
    vault.stub("broken", "exit 1")
    text = (
        vault.user_config.read_text()
        + "[profile.default.hooks]\npre_backup=['broken --token=s3']\n"
    )
    vault.write(vault.user_config, text)
    run = vault.run("run")
    assert run.code == 1 and "hook 'broken' failed" in run.err and "s3" not in run.err
    assert list((vault.repository / "snapshots").iterdir()) == []


def test_run_if_due(vault: Backup) -> None:
    vault.init()
    vault.ok("run")
    vault.clear("calls")
    assert vault.ok("run", "--if-due").out == ""
    assert vault.lines("calls") == []


def test_prune_mirrors_removals(vault: Backup) -> None:
    vault.init()
    for name in ("a", "b", "c"):
        vault.add_file(name)
        vault.ok("backup")
    vault.ok("sync")
    before = len(vault.remote_files())
    assert "would" in vault.ok("prune", "--dry-run").out
    assert len(vault.remote_files()) == before
    vault.ok("prune", "--yes")
    assert vault.remote_files() == vault.local_files()
    # restic keeps the newest, plus the oldest while a weekly or monthly bucket is unfilled.
    assert len(json.loads(vault.ok("list", "--json").out)) == 2
    assert len(vault.ok("list").out.splitlines()) == 2


def test_keeping_nothing_means_keeping_everything(vault: Backup) -> None:
    vault.init()
    vault.add_file("a")
    vault.ok("backup")
    for period in ("DAILY", "WEEKLY", "MONTHLY"):
        vault.env[f"KIST_RETENTION_KEEP_{period}"] = "0"
    assert "everything is kept" in vault.ok("prune").err


def test_wrong_password_and_missing_repository(vault: Backup) -> None:
    assert "init" in vault.run("backup").err
    vault.init()
    vault.password.write_text("wrong\n")
    run = vault.run("list")
    assert run.code == 1 and "wrong repository password" in run.err


def test_list_latest_is_saved(vault: Backup) -> None:
    vault.add_file("a")
    vault.init()
    vault.ok("backup")
    saved = Path(vault.env["XDG_CACHE_HOME"]) / "kist" / "list-default.gz"
    assert saved.stat().st_mode & 0o777 == 0o600
    first = vault.ok("list", "latest").out
    assert str(vault.source / "a") in first.splitlines()

    # The saved list needs no restic, and matches what restic would give.
    assert vault.ok("list", "latest").out == first
    saved.unlink()
    assert vault.ok("list", "latest").out == first
    assert saved.exists()

    # A new snapshot replaces it, and a damaged file is ignored.
    vault.add_file("b")
    vault.ok("run")
    assert str(vault.source / "b") in vault.ok("list", "latest").out.splitlines()
    saved.write_bytes(b"not gzip")
    assert str(vault.source / "b") in vault.ok("list", "latest").out.splitlines()


def _job_tools(box: Sandbox) -> Path:
    log = box.home / "jobs"
    table = box.home / "crontab"
    box.stub("systemctl", f'echo "$*" >> "{log}"')
    box.stub(
        "crontab",
        f'if [ "$1" = -l ]; then [ -f "{table}" ] || {{ echo "no crontab" >&2; exit 1; }}; '
        f'/bin/cat "{table}"; else /bin/cat > "{table}"; fi',
    )
    return table


def test_systemd_timer(box: Sandbox, monkeypatch: pytest.MonkeyPatch) -> None:
    _job_tools(box)
    box.stub("restic", "exit 0")
    monkeypatch.setattr(schedule, "uses_systemd", lambda: True)
    preview = box.run("schedule", "install", "--dry-run")
    assert "Persistent=true" in preview.out and "OnCalendar=daily" in preview.out
    assert not (box.home / "jobs").exists()
    assert box.run("schedule", "install").code == 0
    units = box.home / ".config/systemd/user"
    service = (units / "kist.service").read_text()
    assert '"run" "--quiet" "--profile=default"' in service and str(box.bin) in service
    assert (box.home / "jobs").read_text().splitlines() == [
        "--user daemon-reload",
        "--user enable --now kist.timer",
    ]
    assert "RandomizedDelaySec=3600" in box.run("schedule", "show").out
    assert box.run("schedule", "remove").code == 0
    assert list(units.iterdir()) == []


def test_cron_keeps_other_jobs(box: Sandbox, monkeypatch: pytest.MonkeyPatch) -> None:
    table = _job_tools(box)
    table.write_text("0 1 * * * other\n")
    monkeypatch.setattr(schedule, "uses_systemd", lambda: False)
    for _ in range(2):
        assert box.run("schedule", "install").code == 0
    lines = table.read_text().splitlines()
    assert lines[0] == "0 1 * * * other" and len(lines) == 4
    assert "--if-due" in lines[2]
    assert "--if-due" in box.run("schedule", "show").out
    assert box.run("schedule", "remove").code == 0
    assert table.read_text() == "0 1 * * * other\n"
    assert SYSTEMD_MARKER.name == "system"


@pytest.mark.skipif(os.geteuid() == 0, reason="needs a normal user")
def test_system_scope_needs_root(box: Sandbox) -> None:
    run = box.run("doctor", "--system")
    assert run.code == 1 and "root" in run.err


def test_system_state(box: Sandbox) -> None:
    box.stub("pacman", 'if [ "$1" = -Qqem ]; then exit 1; fi; printf "vim\\n\\ngit\\n"')
    box.stub("flatpak", "echo broken >&2; exit 2")
    box.stub("rpm", 'printf "a\\nb\\n"')
    box.stub("zypper", "exit 0")
    box.stub("apk", "exit 0")
    root = box.home / "root"
    box.write(root / "var/lib/zypp/AutoInstalled", "b\n")
    box.write(root / "etc/apk/world", "curl\n")
    out = box.home / "state"
    box.write(out / "stale.txt", "old")
    warnings: list[str] = []
    sysstate.collect(box.env, out, True, False, warnings.append, root)
    found = {p.name: p.read_text() for p in out.iterdir()}
    assert found == {
        "pacman-native.txt": "vim\ngit\n",
        "pacman-aur.txt": "",
        "zypper.txt": "a\n",
        "apk.txt": "curl\n",
    }
    assert len(warnings) == 1 and "flatpak" in warnings[0]


def test_system_state_is_in_the_backup(vault: Backup) -> None:
    vault.stub("pacman", "echo vim")
    vault.env["KIST_SYSTEM_STATE_PACKAGES"] = "true"
    vault.init()
    vault.ok("backup")
    listing = vault.restic("ls", "latest")
    assert "system-state/default/pacman-native.txt" in listing


def test_run_json(vault: Backup) -> None:
    vault.init()
    vault.add_file("a")
    result = json.loads(vault.ok("run", "--json").out)
    assert result["sync"]["uploaded"] > 0 and result["backup"]["snapshot_id"]


def test_list_files_like_ls(vault: Backup) -> None:
    (vault.source / "sub").mkdir()
    (vault.source / "sub" / "big.bin").write_bytes(b"x" * 5000)
    (vault.source / "small.txt").write_bytes(b"x")
    (vault.source / "new\nline").write_bytes(b"")
    os.utime(vault.source / "small.txt", (0, 0))
    vault.init()
    vault.ok("backup")
    data = str(vault.source)

    def names(*args: str) -> "list[str]":
        out = vault.ok("list", "latest", data, *args).out
        return [line[len(data) + 1 :] for line in out.splitlines()]

    assert names() == ["new?line", "small.txt", "sub", "sub/big.bin"]
    assert names("--max-depth=1", "-S") == ["sub", "small.txt", "new?line"]
    assert names("--max-depth=1", "--group-directories-first", "-r")[0] == "sub"
    assert names("--type=f", "-t")[-1] == "small.txt"
    assert names("--type=f", "-X") == ["new?line", "sub/big.bin", "small.txt"]
    assert data in vault.ok("list", "latest").out.splitlines()
    assert vault.ok("list", "latest", data, "-d").out == data + "\n"
    long = vault.ok("list", "latest", data + "/sub", "-l").out
    assert long.startswith("-") and " 5000 " in long
    assert "4.9 KiB" in vault.ok("list", "latest", data, "-ld", "--human-readable").out
    entries = json.loads(vault.ok("list", "latest", data, "--json").out)
    assert {e["path"] for e in entries} >= {data + "/new\nline", data + "/sub"}

    assert vault.run("list", "latest", data + "/missing").code == 1
    # One level without sizes does not walk the tree, and shows the same names.
    assert names("--max-depth=1") == ["new?line", "small.txt", "sub"]
    assert vault.ok("list", "latest", data + "/small.txt").out == data + "/small.txt\n"
    top = vault.ok("list", "latest", "/", "--max-depth=1").out.splitlines()
    assert top and all(line.count("/") == 1 for line in top)
    # A directory's size still counts everything below it.
    assert " 5000 " in vault.ok("list", "latest", data + "/sub", "-ld").out
    for bad in (
        ["-S"],
        ["latest", "-S", "-t"],
        ["latest", "--max-depth=0"],
        ["latest", "--type=x"],
    ):
        assert vault.run("list", *bad).code == 2


def test_a_closed_pipe_is_not_an_error(vault: Backup) -> None:
    vault.init()
    env = {**vault.env, "PYTHONPATH": str(SRC)}
    for args in (["config", "show"], ["status"], ["--help"]):
        process = subprocess.Popen(
            [sys.executable, "-m", "kist", *args],
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        assert process.stdout is not None and process.stderr is not None
        process.stdout.close()
        errors = process.stderr.read()
        assert (process.wait(), errors) == (0, b""), args


def test_latest_means_our_latest(vault: Backup) -> None:
    vault.add_file("ours")
    vault.init()
    vault.ok("backup")
    other = vault.home / "other"
    other.mkdir()
    (other / "foreign").write_text("x")
    vault.restic("backup", str(other))
    listing = vault.ok("list", "latest").out
    assert "ours" in listing and "foreign" not in listing
    error = vault.run("list", "nope").err
    assert "no matching ID" in error and "{" not in error
