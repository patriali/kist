"""Compare the remote copy with the repository, and optionally download a sample."""

import random
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from .console import Console
from .manifest import Manifest, Record
from .proton import Entry, Proton
from .repo import digest, scan
from .sync import refuse_other_repository, upload_batch, walk


@dataclass
class Findings:
    checked: int = 0
    sampled: int = 0
    missing: "list[str]" = field(default_factory=list)  # local files not on the remote
    damaged: "list[str]" = field(default_factory=list)
    repaired: "list[str]" = field(default_factory=list)
    extra: int = 0  # remote files that are no longer local; sync removes them

    @property
    def unrepaired(self) -> "list[str]":
        return [p for p in self.damaged if p not in self.repaired]


def _download(proton: Proton, target: Path, members: "list[str]", size: int) -> None:
    proton.retry(lambda: proton.download(target, [tuple(p.split("/")) for p in members], size))


def _sample(
    proton: Proton, remote: "dict[str, Entry]", count: int, workspace: Path
) -> "tuple[int, list[str]]":
    candidates = sorted(p for p in remote if p != "config")
    chosen = random.sample(candidates, min(count, len(candidates)))
    folders: dict[tuple[str, ...], list[str]] = {}
    for path in chosen:
        folders.setdefault(tuple(path.split("/")[:-1]), []).append(path)
    damaged = []
    for index, members in enumerate(folders.values()):
        target = workspace / str(index)
        target.mkdir()
        size = sum(remote[p].size or 0 for p in members)
        _download(proton, target, members, size)
        for path in members:
            name = path.rsplit("/", 1)[-1]
            if not (target / name).is_file() or digest(target / name, "sha256") != name:
                damaged.append(path)
            (target / name).unlink(missing_ok=True)
    return len(chosen), damaged


def verify_remote(
    proton: Proton,
    repository: Path,
    manifest: Manifest,
    console: Console,
    sample: int,
    repair: bool,
) -> Findings:
    remote = walk(proton)
    refuse_other_repository(repository, remote)
    local = {f.path: f for f in scan(repository)}
    found = Findings(checked=len(local), extra=len(set(remote) - set(local)))
    records = []
    for path, entry in remote.items():
        confirmed = False
        if path in local:
            sha1 = digest(repository / path, "sha1")
            confirmed = entry.size == local[path].size and entry.sha1 in (None, sha1)
            if not confirmed:
                found.damaged.append(path)
        records.append((path, Record(entry.size or 0, entry.sha1, confirmed)))
    found.missing = sorted(set(local) - set(remote))
    manifest.replace(records)

    if sample:
        # The repository folder is on a disk known to have room.
        with tempfile.TemporaryDirectory(dir=repository, prefix=".verify-") as workspace:
            found.sampled, bad = _sample(proton, remote, sample, Path(workspace))
        found.damaged = sorted(set(found.damaged) | set(bad))

    if repair:
        for path in found.damaged:
            file = local.get(path)
            # Only replace a remote file when the local one is provably good.
            if file is None or (
                path != "config" and digest(repository / path, "sha256") != path.rsplit("/", 1)[-1]
            ):
                continue
            # A new revision would be skipped if the claimed SHA-1 still matched.
            proton.trash([file.segments])
            manifest.remove([path])
            upload_batch(proton, repository, [file], manifest, console)
            found.repaired.append(path)
    return found
