"""One test (at least) for each sync rule, against real restic and the fake CLI."""

import fcntl
import json
import os
import shutil

import pytest
from conftest import ROOT, Backup

PHASE = {"config": 0, "keys": 0, "data": 1, "index": 2, "snapshots": 3}


def _backup(vault: Backup, name: str = "a") -> None:
    vault.add_file(name)
    vault.ok("backup")


@pytest.fixture
def synced(vault: Backup) -> Backup:
    vault.init()
    _backup(vault)
    vault.ok("sync")
    return vault


def _journal(vault: Backup, action: str) -> "list[str]":
    return [
        line.split(" ", 1)[1][len(ROOT) + 1 :]
        for line in vault.lines("journal")
        if line.startswith(action)
    ]


def test_mirror_and_upload_order(synced: Backup) -> None:
    assert synced.remote_files() == synced.local_files()
    phases = [PHASE[path.split("/")[0]] for path in _journal(synced, "upload")]
    assert phases == sorted(phases)


def test_locks_and_tmp_are_never_uploaded(vault: Backup) -> None:
    vault.init()
    _backup(vault)
    for folder in ("locks", "tmp"):
        vault.write(vault.repository / folder / ("a" * 64), "x")
    vault.write(vault.repository / "data" / "ab" / "ab-tmp-123", "x")
    vault.ok("sync")
    names = vault.remote_files()
    assert not [n for n in names if n.startswith(("locks/", "tmp/")) or "tmp" in n]
    assert not (vault.repository / ".upload-stage").exists()


def test_damaged_remote_file_with_new_claim_is_repaired(synced: Backup) -> None:
    name = next(n for n in synced.local_files() if n.startswith("data/"))
    remote = synced.remote_dir(name)
    remote.write_bytes(b"damaged")
    meta_file = synced.fake / "meta.json"
    meta = json.loads(meta_file.read_text())
    meta[f"{ROOT}/{name}"] = {"size": 7, "sha1": "0" * 40}
    meta_file.write_text(json.dumps(meta))
    synced.clear("journal")
    synced.ok("sync", "--reconcile")
    assert remote.read_bytes() == (synced.repository / name).read_bytes()
    assert _journal(synced, "upload") == [name]


def test_only_changes_are_uploaded_and_manifest_can_be_rebuilt(synced: Backup) -> None:
    synced.clear("calls")
    synced.ok("sync")
    assert not [c for c in synced.lines("calls") if c.startswith(("upload", "list"))]
    (synced.home / ".local/state/pdbackup/manifest-default.sqlite").unlink()
    synced.clear("journal")
    synced.ok("sync")
    assert _journal(synced, "upload") == []


def test_calls_are_batched(vault: Backup) -> None:
    vault.init()
    for number in range(5):
        _backup(vault, str(number))
    vault.ok("sync")
    # One per upload phase, however many folders are involved.
    assert len([c for c in vault.lines("calls") if c.startswith("upload")]) == 4


def test_truncated_upload_is_not_trusted(vault: Backup) -> None:
    vault.init()
    _backup(vault)
    vault.fault("upload", "truncate")
    vault.ok("sync")
    assert vault.remote_files() == vault.local_files()
    for name in vault.local_files():
        assert vault.remote_dir(name).stat().st_size == (vault.repository / name).stat().st_size


@pytest.mark.parametrize("kind", ["partial", "throttle"])
def test_transient_failures_are_retried(vault: Backup, kind: str) -> None:
    vault.init()
    _backup(vault)
    vault.fault("upload", kind)
    vault.ok("sync")
    assert vault.remote_files() == vault.local_files()


def test_the_reason_on_stdout_is_reported(vault: Backup) -> None:
    vault.init()
    _backup(vault)
    vault.configure(retries="0")
    vault.write(vault.user_config, vault.user_config.read_text().replace("'0'", "0"))
    vault.fault("upload", "partial", times=99)
    run = vault.run("sync")
    assert run.code == 6 and "connection reset" in run.err


def test_persistent_failure_keeps_snapshots_off_the_remote(vault: Backup) -> None:
    vault.init()
    _backup(vault)
    vault.fault("upload", "throttle", times=99, after=1)  # keys/config succeed, data fails
    for name in ("b", "c", "d"):
        _backup(vault, name)
    run = vault.run("sync")
    assert run.code == 6 and "Too many server requests" in run.err
    assert not [n for n in vault.remote_files() if n.startswith(("snapshots/", "index/"))]


@pytest.mark.parametrize("command", ["list", "info", "size"])
def test_a_failed_listing_is_never_empty(synced: Backup, command: str) -> None:
    _backup(synced, "b")
    before = synced.remote_files()
    synced.clear("journal")
    synced.fault(command, "bad_listing", times=99)
    run = synced.run("sync", "--reconcile")
    assert run.code == 6, run.err
    assert synced.remote_files() == before and synced.lines("journal") == []


def test_stalled_upload_is_killed_and_retried(vault: Backup) -> None:
    vault.init()
    _backup(vault)
    vault.configure(stall_timeout="2s", min_upload_rate="1GiB")
    vault.fault("upload", "hang")
    run = vault.ok("sync")
    assert "stalled" in run.err
    assert vault.remote_files() == vault.local_files()


def test_expired_login(synced: Backup) -> None:
    _backup(synced, "b")
    synced.fault("*", "expired", times=99)
    run = synced.run("sync")
    assert run.code == 5 and "auth login" in run.err


def _make_stale(vault: Backup) -> None:
    for name in ("b", "c"):
        _backup(vault, name)
    vault.ok("sync")
    vault.restic("forget", "--keep-last=1", "--group-by=", "--prune")
    vault.clear("journal")


def test_removal_happens_after_upload_and_in_reverse(synced: Backup) -> None:
    _make_stale(synced)
    _backup(synced, "d")
    run = synced.ok("sync", "--yes")
    actions = [line.split()[0] for line in synced.lines("journal")]
    assert actions == sorted(actions, key=lambda a: a != "upload")
    removed = [PHASE[p.split("/")[0]] for p in _journal(synced, "trash")]
    assert removed and removed == sorted(removed, reverse=True)
    assert synced.remote_files() == synced.local_files()
    assert "trash" in run.out


def test_large_removal_stops_and_asks(synced: Backup) -> None:
    _make_stale(synced)
    run = synced.run("sync")
    assert run.code == 6 and "--yes" in run.err
    assert _journal(synced, "trash") == []


def test_no_removal_without_a_clean_check(synced: Backup) -> None:
    _make_stale(synced)
    pack = next((synced.repository / "data").rglob("?" * 64))
    pack.unlink()
    run = synced.run("sync", "--yes")
    assert run.code != 0
    assert _journal(synced, "trash") == []


def test_quota_counts_trash(synced: Backup) -> None:
    _backup(synced, "b")
    synced.configure(max_size="1KB")
    synced.clear("journal")
    run = synced.run("sync")
    assert run.code == 6 and "trash" in run.err and "max_size" in run.err
    assert synced.lines("journal") == []


def test_one_instance(synced: Backup) -> None:
    lock = synced.home / ".local/state/pdbackup/lock"
    handle = os.open(lock, os.O_RDWR)
    try:
        fcntl.flock(handle, fcntl.LOCK_EX)
        for command in (["run"], ["backup"], ["sync"], ["prune"]):
            assert synced.run(*command).code == 7
    finally:
        os.close(handle)


def test_repository_is_excluded_from_its_own_backup(vault: Backup) -> None:
    vault.write(
        vault.user_config,
        vault.user_config.read_text().replace(f"['{vault.source}']", f"['{vault.home}']"),
    )
    link = vault.home / "alias[1]"
    (vault.home / "real").mkdir()
    link.symlink_to(vault.home / "real")
    vault.env["PDBACKUP_REPOSITORY_PATH"] = str(link / "repo")
    vault.repository = vault.home / "real" / "repo"
    vault.init()
    vault.ok("backup")
    listing = vault.restic("ls", "latest").splitlines()
    assert str(vault.password) in listing
    assert not [p for p in listing if p.startswith(str(vault.repository))]


def test_another_repository_never_replaces_the_backup(synced: Backup) -> None:
    before = synced.remote_files()
    synced.repository.rename(synced.repository.with_name("old"))
    synced.init()
    _backup(synced, "b")
    for command in (["sync", "--yes"], ["sync", "--yes", "--reconcile"]):
        run = synced.run(*command)
        assert run.code == 6 and "different repository" in run.err
    assert synced.remote_files() == before


def test_unknown_remote_files_are_left_alone(synced: Backup) -> None:
    note = synced.remote_dir("notes.txt")
    note.write_text("mine")
    meta_file = synced.fake / "meta.json"
    meta = json.loads(meta_file.read_text())
    meta[f"{ROOT}/notes.txt"] = {"size": 4, "sha1": "0" * 40}
    meta_file.write_text(json.dumps(meta))
    synced.ok("sync", "--reconcile", "--yes")
    assert note.exists()


def test_dry_run_writes_nothing(synced: Backup) -> None:
    _backup(synced, "b")
    synced.clear("journal")
    run = synced.ok("sync", "--dry-run")
    assert "would upload" in run.out and synced.lines("journal") == []


def test_removal_rechecks_the_remote_first(synced: Backup) -> None:
    for name in ("b", "c"):
        _backup(synced, name)
    synced.ok("sync")
    synced.restic("forget", "--keep-last=1", "--group-by=", "--prune")
    # A file that is still needed vanishes behind the manifest's back.
    victim = next(n for n in synced.local_files() if n in synced.remote_files() and "data/" in n)
    synced.remote_dir(victim).unlink()
    synced.clear("journal")
    synced.ok("sync", "--yes")
    assert victim in _journal(synced, "upload")
    assert synced.remote_files() == synced.local_files()


def test_verify_never_replaces_another_repository(synced: Backup) -> None:
    before = synced.remote_files()
    original = synced.remote_dir("config").read_bytes()
    synced.repository.rename(synced.repository.with_name("old"))
    shutil.rmtree(synced.home / ".local/state")
    synced.init()
    _backup(synced, "b")
    for command in (["verify"], ["verify", "--sample=5"], ["sync"]):
        run = synced.run(*command)
        assert run.code == 6 and "different repository" in run.err, run.err
    assert synced.remote_files() == before
    assert synced.remote_dir("config").read_bytes() == original


def test_backup_needs_free_space(vault: Backup) -> None:
    vault.init()
    vault.add_file("a")
    vault.env["PDBACKUP_REPOSITORY_MIN_FREE_SPACE"] = "100000TiB"
    run = vault.run("backup")
    assert run.code == 1 and "min_free_space" in run.err
