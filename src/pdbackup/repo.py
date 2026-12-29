"""The files of a local restic repository, as sync sees them."""

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

HEX = re.compile(r"[0-9a-f]{64}")
PREFIX = re.compile(r"[0-9a-f]{2}")


@dataclass(frozen=True)
class RepoFile:
    path: str  # relative, with "/" separators
    size: int

    @property
    def segments(self) -> "tuple[str, ...]":
        return tuple(self.path.split("/"))

    @property
    def category(self) -> str:
        return self.segments[0]


def digest(file: Path, algorithm: str) -> str:
    hasher = hashlib.new(algorithm)
    with file.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            hasher.update(block)
    return hasher.hexdigest()


def is_repo_path(path: str) -> bool:
    """True for the files sync manages. Everything else is left alone."""
    parts = path.split("/")
    if parts == ["config"]:
        return True
    if len(parts) == 2 and parts[0] in ("keys", "index", "snapshots"):
        return bool(HEX.fullmatch(parts[1]))
    if len(parts) == 3 and parts[0] == "data" and PREFIX.fullmatch(parts[1]):
        return bool(HEX.fullmatch(parts[2])) and parts[2].startswith(parts[1])
    return False


def scan(repository: Path) -> "list[RepoFile]":
    """Capture the file list: snapshots first, then index, then data.

    In that order every captured snapshot's data is captured too. locks/ and
    tmp/ are never looked at.
    """
    found: list[RepoFile] = []

    def add(directory: Path, prefix: str) -> None:
        if not directory.is_dir():
            return
        for file in sorted(directory.iterdir()):
            path = prefix + file.name
            if is_repo_path(path) and file.is_file():
                found.append(RepoFile(path, file.stat().st_size))

    add(repository / "snapshots", "snapshots/")
    add(repository / "index", "index/")
    data = repository / "data"
    if data.is_dir():
        for sub in sorted(data.iterdir()):
            add(sub, f"data/{sub.name}/")
    add(repository / "keys", "keys/")
    config = repository / "config"
    if config.is_file():
        found.append(RepoFile("config", config.stat().st_size))
    return found
