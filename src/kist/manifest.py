"""What is known to be on Proton Drive. Rebuildable from a remote listing."""

import sqlite3
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Optional


@dataclass(frozen=True)
class Record:
    size: int
    sha1: Optional[str]
    confirmed: bool  # remote size and SHA-1 were checked against the local file


class Manifest:
    def __init__(self, database: Path, remote_root: str) -> None:
        database.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.db = sqlite3.connect(database)
        with self.db:
            self.db.execute("CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT)")
            self.db.execute(
                "CREATE TABLE IF NOT EXISTS files "
                "(path TEXT PRIMARY KEY, size INTEGER, sha1 TEXT, confirmed INTEGER)"
            )
        row = self.db.execute("SELECT value FROM meta WHERE key = 'root'").fetchone()
        if row is None or row[0] != remote_root:
            # Records about another folder must never drive deletions here.
            with self.db:
                self.db.execute("DELETE FROM files")
                self.db.execute("INSERT OR REPLACE INTO meta VALUES ('root', ?)", (remote_root,))

    def close(self) -> None:
        self.db.close()

    def all(self) -> "dict[str, Record]":
        rows = self.db.execute("SELECT path, size, sha1, confirmed FROM files")
        return {path: Record(size, sha1, bool(ok)) for path, size, sha1, ok in rows}

    def put(self, records: "Iterable[tuple[str, Record]]") -> None:
        with self.db:
            self.db.executemany(
                "INSERT OR REPLACE INTO files VALUES (?, ?, ?, ?)",
                [(path, r.size, r.sha1, int(r.confirmed)) for path, r in records],
            )

    def remove(self, paths: "Iterable[str]") -> None:
        with self.db:
            self.db.executemany("DELETE FROM files WHERE path = ?", [(p,) for p in paths])

    def replace(self, records: "Iterable[tuple[str, Record]]") -> None:
        with self.db:
            self.db.execute("DELETE FROM files")
        self.put(records)
