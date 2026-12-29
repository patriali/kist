"""Mirror the local repository to Proton Drive."""

import os
import shutil
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path

from .config import Config
from .console import Console
from .errors import AppError, UploadIncomplete
from .manifest import Manifest, Record
from .proton import Entry, NotFound, Proton, ProtonError
from .repo import PREFIX, RepoFile, digest, is_repo_path, scan
from .units import format_size, parse_size

BATCH_BYTES = 512 * 1024 * 1024
BATCH_FILES = 200
TRASH_BATCH = 50
MAX_DELETE_FRACTION = 0.2
STAGING = ".upload-stage"

# Uploads go in this order, so a remote snapshot never points at missing data.
UPLOAD_PHASES: "tuple[tuple[str, ...], ...]" = (
    ("config", "keys"),
    ("data",),
    ("index",),
    ("snapshots",),
)
DELETE_ORDER = ("snapshots", "index", "data", "keys")


@dataclass
class Report:
    uploaded: int = 0
    uploaded_bytes: int = 0
    trashed: int = 0
    pending: int = 0
    pending_bytes: int = 0
    to_trash: int = 0


def walk(proton: Proton) -> "dict[str, Entry]":
    """List every managed remote file. Any failed listing raises."""
    if not proton.exists():
        return {}
    found: dict[str, Entry] = {}

    def add(prefix: str, entries: "dict[str, Entry]") -> None:
        for name, entry in entries.items():
            if not entry.folder and is_repo_path(prefix + name):
                found[prefix + name] = entry

    top = proton.list()
    add("", top)
    for folder in ("keys", "index", "snapshots"):
        if folder in top and top[folder].folder:
            add(f"{folder}/", proton.list(folder))
    if "data" in top and top["data"].folder:
        for name, entry in sorted(proton.list("data").items()):
            if entry.folder and PREFIX.fullmatch(name):
                add(f"data/{name}/", proton.list("data", name))
    return found


def _matches(entry: Entry, size: int, sha1: str) -> bool:
    return entry.size == size and (entry.sha1 is None or entry.sha1 == sha1)


def reconcile(proton: Proton, repository: Path, manifest: Manifest) -> None:
    """Rebuild the manifest from what is really there."""
    local = {f.path: f for f in scan(repository)}
    remote = walk(proton)
    refuse_other_repository(repository, remote)
    known = manifest.all()
    records = []
    for path, entry in remote.items():
        confirmed = False
        if path in local and entry.size == local[path].size:
            before = known.get(path)
            # Content-named files never change, so a hash checked before still holds.
            if path != "config" and before and before.confirmed and before.sha1 == entry.sha1:
                confirmed = True
            else:
                confirmed = _matches(entry, local[path].size, digest(repository / path, "sha1"))
        records.append((path, Record(entry.size or 0, entry.sha1, confirmed)))
    manifest.replace(records)


_OTHER_REPOSITORY = (
    "the remote folder holds a different repository; choose another remote.path, "
    "or restore it with: restore --from-remote"
)


def refuse_other_repository(repository: Path, remote: "dict[str, Entry]") -> None:
    """Never let another repository overwrite, and then mirror away, a backup."""
    entry = remote.get("config")
    if entry and entry.sha1 and entry.sha1 != digest(repository / "config", "sha1"):
        raise UploadIncomplete(_OTHER_REPOSITORY)


def check_same_repository(repository: Path, manifest: Manifest) -> None:
    """The same check against what was recorded, without listing anything."""
    known = manifest.all().get("config")
    config = repository / "config"
    if not config.is_file():
        raise AppError(f"no repository at {repository}")
    if known and known.sha1 and known.sha1 != digest(config, "sha1"):
        raise UploadIncomplete(_OTHER_REPOSITORY)


def plan(repository: Path, manifest: Manifest) -> "tuple[list[RepoFile], list[str]]":
    """Return the files to upload, and remote paths that no longer exist locally."""
    local = scan(repository)
    records = manifest.all()
    pending = []
    for file in local:
        record = records.get(file.path)
        if record is None or not record.confirmed or record.size != file.size:
            pending.append(file)
    present = {f.path for f in local}
    removed = sorted(p for p in records if p not in present)
    return pending, removed


def batches(files: "Sequence[RepoFile]") -> "Iterator[list[RepoFile]]":
    batch: list[RepoFile] = []
    size = 0
    for file in sorted(files, key=lambda f: f.path):
        if batch and (len(batch) >= BATCH_FILES or size + file.size > BATCH_BYTES):
            yield batch
            batch, size = [], 0
        batch.append(file)
        size += file.size
    if batch:
        yield batch


def _stage(repository: Path, files: "Sequence[RepoFile]") -> Path:
    """A tree holding only this batch, so one call can cover many folders."""
    staging = repository / STAGING
    shutil.rmtree(staging, ignore_errors=True)
    for file in files:
        target = staging / file.path
        target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        try:
            os.link(repository / file.path, target)
        except OSError:
            shutil.copyfile(repository / file.path, target)
    return staging


def _confirm(
    proton: Proton, repository: Path, files: "Sequence[RepoFile]", manifest: Manifest
) -> "tuple[list[RepoFile], list[RepoFile]]":
    """Record the files whose remote size and SHA-1 match.

    Return the rest, and which of those exist remotely but are wrong.
    """
    folders: dict[tuple[str, ...], list[RepoFile]] = {}
    for file in files:
        folders.setdefault(file.segments[:-1], []).append(file)
    unconfirmed: list[RepoFile] = []
    wrong: list[RepoFile] = []
    for folder, members in folders.items():
        try:
            listing = proton.list(*folder)
        except NotFound:
            unconfirmed += members
            continue
        confirmed = []
        for file in members:
            sha1 = digest(repository / file.path, "sha1")
            entry = listing.get(file.segments[-1])
            if entry and not entry.folder and _matches(entry, file.size, sha1):
                confirmed.append((file.path, Record(file.size, sha1, True)))
                continue
            unconfirmed.append(file)
            if entry and not entry.folder:
                wrong.append(file)
        manifest.put(confirmed)
    return unconfirmed, wrong


def upload_batch(
    proton: Proton,
    repository: Path,
    files: "list[RepoFile]",
    manifest: Manifest,
    console: Console,
) -> None:
    remaining = files
    attempt = 0
    while True:
        staging = _stage(repository, remaining)
        failure = None
        try:
            names = sorted(p.name for p in staging.iterdir())
            proton.upload(staging, names, sum(f.size for f in remaining))
        except ProtonError as error:
            failure = error
        finally:
            shutil.rmtree(staging, ignore_errors=True)
        # Part of a failed batch may have arrived, so always look.
        remaining, wrong = _confirm(proton, repository, remaining, manifest)
        if not remaining:
            return
        reason = str(failure) if failure else "the remote copy does not match"
        if attempt >= proton.retries:
            raise UploadIncomplete(f"{len(remaining)} files were not uploaded: {reason}")
        console.note(f"retrying {len(remaining)} files: {reason}")
        proton.pause(attempt)
        attempt += 1
        if wrong:
            # A wrong file whose claimed SHA-1 matches would be skipped forever.
            proton.trash([f.segments for f in wrong])


def upload(
    proton: Proton,
    repository: Path,
    pending: "Sequence[RepoFile]",
    manifest: Manifest,
    console: Console,
    report: Report,
) -> None:
    total = sum(f.size for f in pending)
    for categories in UPLOAD_PHASES:
        phase = [f for f in pending if f.category in categories]
        for batch in batches(phase):
            upload_batch(proton, repository, batch, manifest, console)
            report.uploaded += len(batch)
            report.uploaded_bytes += sum(f.size for f in batch)
            console.note(f"uploaded {format_size(report.uploaded_bytes)} of {format_size(total)}")


def trash(proton: Proton, paths: "Sequence[str]", manifest: Manifest, report: Report) -> None:
    for category in DELETE_ORDER:
        chosen = [p for p in paths if p.split("/")[0] == category]
        for start in range(0, len(chosen), TRASH_BATCH):
            batch = chosen[start : start + TRASH_BATCH]
            try:
                proton.trash([tuple(p.split("/")) for p in batch])
            except NotFound:
                batch = _still_there(proton, batch, manifest)
                if batch:
                    proton.trash([tuple(p.split("/")) for p in batch])
            manifest.remove(batch)
            report.trashed += len(batch)


def _still_there(proton: Proton, paths: "Sequence[str]", manifest: Manifest) -> "list[str]":
    present = []
    for path in paths:
        *folder, name = path.split("/")
        try:
            listing = proton.list(*folder)
        except NotFound:
            listing = {}
        if name in listing:
            present.append(path)
        else:
            manifest.remove([path])
    return present


def check_quota(proton: Proton, config: Config, manifest: Manifest, pending_bytes: int) -> None:
    limit = parse_size(config["remote.max_size"])
    used = proton.folder_size()
    if used + pending_bytes <= limit:
        return
    live = sum(r.size for r in manifest.all().values())
    raise UploadIncomplete(
        f"uploading {format_size(pending_bytes)} would exceed remote.max_size "
        f"({config['remote.max_size']}); the folder holds {format_size(used)}, of which about "
        f"{format_size(max(used - live, 0))} is trash or encryption overhead. "
        "Emptying the trash is up to you"
    )


def synchronize(
    config: Config,
    proton: Proton,
    manifest: Manifest,
    console: Console,
    *,
    check_repository: Callable[[], None],
    approve_deletion: Callable[[int, int], None],
    force_reconcile: bool = False,
    dry_run: bool = False,
) -> Report:
    repository = config.path("repository.path")
    if not (repository / "config").is_file():
        raise AppError(f"no repository at {repository}")
    reconciled = force_reconcile or not manifest.all()
    if reconciled:
        reconcile(proton, repository, manifest)
    check_same_repository(repository, manifest)
    pending, removed = plan(repository, manifest)
    if removed and not reconciled and not dry_run:
        # Before anything is removed, make sure the replacements are really there.
        reconcile(proton, repository, manifest)
        pending, removed = plan(repository, manifest)
    report = Report(
        pending=len(pending),
        pending_bytes=sum(f.size for f in pending),
        to_trash=len(removed),
    )
    if dry_run:
        return report

    if pending:
        check_quota(proton, config, manifest, report.pending_bytes)
        proton.ensure_root()
        upload(proton, repository, pending, manifest, console, report)
    if removed:
        # Only now, with every new file confirmed, may old ones go.
        check_repository()
        approve_deletion(len(removed), len(manifest.all()))
        trash(proton, removed, manifest, report)
    return report
