"""The only code that runs proton-drive on the user's files.

Every remote path comes from RemoteRoot, so callers pass segments below the
configured folder and cannot name anything outside it. See
docs/proton-cli-notes.md for the behaviour this works around.
"""

import json
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional, TypeVar

from . import proc
from .config import Config
from .constants import APP_NAME
from .doctor import proton_env
from .errors import AuthError, UploadIncomplete
from .remote_path import RemoteRoot
from .system import detect, proton_instructions, which
from .units import parse_duration, parse_size

T = TypeVar("T")

# Seconds before the first retry; doubles each time.
BACKOFF_BASE = 2.0
BACKOFF_LIMIT = 300.0


class ProtonError(UploadIncomplete):
    """A call failed. Never treat this as "the folder is empty"."""


class NotFound(ProtonError):
    pass


@dataclass(frozen=True)
class Entry:
    name: str
    folder: bool
    size: Optional[int] = None
    sha1: Optional[str] = None


def _first_line(text: str) -> str:
    for line in text.splitlines():
        if line.strip() and not line.startswith("="):
            return line.strip()[:300]
    return ""


def _failure_reason(result: proc.Result) -> str:
    # After a partial transfer stderr only has a count; the reasons are on stdout.
    for line in reversed(result.stdout.splitlines()):
        try:
            data = json.loads(line)
        except ValueError:
            continue
        if isinstance(data, dict) and data.get("failures"):
            first = data["failures"][0]
            return f"{_first_line(result.stderr)} ({first.get('name')}: {first.get('error')})"
    return _first_line(result.stderr) or f"exit code {result.returncode}"


def _parse_entry(node: Any) -> Entry:
    try:
        if not node["name"]["ok"]:
            raise ProtonError("a remote file name could not be decrypted")
        revision = node.get("activeRevision") or {}
        digests = revision.get("claimedDigests") or {}
        return Entry(
            node["name"]["value"],
            node["type"] == "folder",
            revision.get("claimedSize"),
            digests.get("sha1"),
        )
    except (KeyError, TypeError, AttributeError):
        raise ProtonError("proton-drive returned a listing in an unknown format") from None


class Proton:
    def __init__(
        self,
        config: Config,
        env: Mapping[str, str],
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        path = which("proton-drive", env)
        if path is None:
            raise ProtonError(f"proton-drive not found; {proton_instructions(detect(env))}")
        self.binary = path
        self.env = proton_env(env, config)
        self.root: RemoteRoot = config.remote_root()
        self.store = config["remote.credentials_store"]
        self.stall_timeout = parse_duration(config["remote.stall_timeout"])
        self.min_rate = parse_size(config["remote.min_upload_rate"])
        self.retries = config["remote.retries"]
        self.sleep = sleep

    def deadline(self, size: int) -> float:
        # The CLI reports no progress, so a stall is "slower than the minimum rate".
        return float(self.stall_timeout + size / self.min_rate)

    def _call(self, args: Sequence[str], size: int = 0, cwd: Optional[Path] = None) -> proc.Result:
        result = proc.run(
            [self.binary, "filesystem", *args], self.env, timeout=self.deadline(size), cwd=cwd
        )
        if result.timed_out:
            raise ProtonError(f"proton-drive {args[0]} stalled and was stopped")
        if result.returncode != 0:
            error = result.stderr
            if "You need to login first" in error:
                prefix = (
                    ""
                    if self.store == "keychain"
                    else (f"PROTON_DRIVE_CREDENTIALS_STORE={self.store} ")
                )
                raise AuthError(f"not logged in; run: {prefix}proton-drive auth login")
            if "Failed to load session from" in error:
                raise AuthError(
                    f"the credential store is locked or unavailable: {_first_line(error)}"
                )
            if "Node not found" in error:
                raise NotFound(_first_line(error))
            raise ProtonError(f"proton-drive {args[0]} failed: {_failure_reason(result)}")
        return result

    def retry(self, action: Callable[[], T]) -> T:
        attempt = 0
        while True:
            try:
                return action()
            except NotFound:
                raise
            except ProtonError:
                if attempt >= self.retries:
                    raise
                self.pause(attempt)
                attempt += 1

    def pause(self, attempt: int) -> None:
        self.sleep(min(BACKOFF_BASE * 2**attempt, BACKOFF_LIMIT))

    def _json(self, args: Sequence[str]) -> Any:
        result = self._call([*args[:1], "--json", *args[1:]])
        try:
            return json.loads(result.stdout)
        except ValueError:
            raise ProtonError(f"proton-drive {args[0]} returned incomplete output") from None

    def list(self, *segments: str) -> "dict[str, Entry]":
        path = self.root.path(*segments)

        def once() -> "dict[str, Entry]":
            data = self._json(["list", path])
            if not isinstance(data, list):
                raise ProtonError("proton-drive returned a listing in an unknown format")
            return {entry.name: entry for entry in map(_parse_entry, data)}

        return self.retry(once)

    def exists(self) -> bool:
        try:
            self.retry(lambda: self._json(["info", self.root.path()]))
        except NotFound:
            return False
        return True

    def ensure_root(self) -> None:
        if self.exists():
            return
        steps = self.root.ancestors()
        for index, (parent, name) in enumerate(steps):
            try:
                self._call(["create-folder", parent, name])
            except NotFound:
                raise
            except ProtonError as error:
                # A parent that already exists is expected; the root must not fail silently.
                if index == len(steps) - 1 and not self.exists():
                    raise error
        if not self.exists():
            raise ProtonError(f"could not create {self.root.path()}")

    def folder_size(self) -> int:
        """Bytes under the root, including trashed files."""
        try:
            data = self.retry(lambda: self._json(["size", self.root.path()]))
        except NotFound:
            return 0
        if not isinstance(data, dict) or not isinstance(data.get("size"), int):
            raise ProtonError("proton-drive returned a size in an unknown format")
        return int(data["size"])

    def upload(self, staging: Path, names: Sequence[str], size: int) -> None:
        """Upload top-level entries of staging into the root.

        Names are relative and plain, so the CLI never glob-expands them.
        """
        if any(c in name for name in names for c in "*?[{~\\/") or not names:
            raise ProtonError(f"{APP_NAME} refused to upload an unsafe file name")
        self._call(
            [
                "upload",
                "--file-conflict-strategy=create-new-revision",
                "--folder-conflict-strategy=merge",
                "--skip-thumbnails",
                "--json",
                *names,
                self.root.path(),
            ],
            size=size,
            cwd=staging,
        )

    def download(self, target: Path, paths: "Sequence[tuple[str, ...]]", size: int) -> None:
        """Download files or folders into target, keeping existing local files."""
        self._call(
            [
                "download",
                "--file-conflict-strategy=skip",
                "--folder-conflict-strategy=merge",
                "--json",
                *[self.root.path(*segments) for segments in paths],
                ".",
            ],
            size=size,
            cwd=target,
        )

    def trash(self, paths: "Sequence[tuple[str, ...]]") -> None:
        """Move files to the trash. Nothing is ever deleted permanently."""
        if any(not segments for segments in paths):
            raise ProtonError("refusing to trash the whole remote folder")
        data = self._json(["trash", *[self.root.path(*segments) for segments in paths]])
        # The CLI exits 0 even when items fail.
        if not isinstance(data, list) or len(data) != len(paths):
            raise ProtonError("proton-drive did not report every trashed file")
        failed = [item for item in data if not item.get("ok")]
        if failed:
            raise ProtonError(f"{len(failed)} remote files could not be moved to the trash")
