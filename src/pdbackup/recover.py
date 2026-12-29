"""Rebuild the local repository from Proton Drive, checking every file."""

import shutil
from pathlib import Path

from .console import Console
from .errors import AppError
from .proton import Entry, Proton, ProtonError
from .repo import HEX, digest
from .sync import walk
from .units import format_size

MARKER = ".fetching"


def is_good(file: Path, entry: Entry) -> bool:
    """Files other than config are named by the SHA-256 of their contents."""
    if not file.is_file() or file.stat().st_size != entry.size:
        return False
    if HEX.fullmatch(file.name):
        return digest(file, "sha256") == file.name
    return entry.sha1 is None or digest(file, "sha1") == entry.sha1


def fetch(proton: Proton, repository: Path, console: Console) -> None:
    remote = walk(proton)
    if "config" not in remote:
        raise AppError(f"there is no repository at {proton.root.path()}")
    marker = repository / MARKER
    if (repository / "config").exists() and not marker.exists():
        raise AppError(
            f"{repository} already holds a repository; restore from it without --from-remote, "
            "or choose an empty folder with --repository=DIR"
        )
    repository.mkdir(mode=0o700, parents=True, exist_ok=True)
    marker.touch()
    for name in ("data", "index", "keys", "snapshots", "locks"):
        (repository / name).mkdir(mode=0o700, exist_ok=True)

    total = sum(entry.size or 0 for entry in remote.values())
    console.note(f"downloading {len(remote)} files, {format_size(total)}")
    attempt = 0
    while True:
        missing = []
        for path, entry in remote.items():
            if not is_good(repository / path, entry):
                # A partial file would be skipped by the download, so remove it.
                (repository / path).unlink(missing_ok=True)
                missing.append(path)
        if not missing:
            break
        if attempt > proton.retries:
            raise AppError(
                f"{len(missing)} files could not be downloaded intact, for example {missing[0]}"
            )
        if attempt:
            console.note(f"retrying {len(missing)} files")
            proton.pause(attempt - 1)
        attempt += 1
        _download(proton, repository, remote, missing, console)
    for sub in range(256):
        (repository / "data" / f"{sub:02x}").mkdir(mode=0o700, exist_ok=True)
    shutil.rmtree(repository / "tmp", ignore_errors=True)
    marker.unlink()


def _download(
    proton: Proton,
    repository: Path,
    remote: "dict[str, Entry]",
    missing: "list[str]",
    console: Console,
) -> None:
    """One call per remote folder; a failure is retried by the caller's loop."""
    folders: dict[tuple[str, ...], int] = {}
    for path in missing:
        segments = tuple(path.split("/"))
        key = segments[:-1] or segments  # config is downloaded by itself
        folders[key] = folders.get(key, 0) + (remote[path].size or 0)
    for segments, size in sorted(folders.items()):
        target = repository.joinpath(*segments[:-1])
        target.mkdir(mode=0o700, parents=True, exist_ok=True)
        try:
            proton.download(target, [segments], size)
        except ProtonError as error:
            console.note(str(error))
