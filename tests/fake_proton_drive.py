"""A stand-in for proton-drive 0.9.0 that stores files under $FAKE_PD.

It copies the quirks in docs/proton-cli-notes.md: every failure exits 1, a
failed listing leaves unterminated JSON, trash exits 0 even when items fail,
identical files are skipped by claimed SHA-1, and local names holding *?[{ are
globbed. faults.json lists failures to inject.
"""

# ruff: noqa: S324, PTH207
import glob
import hashlib
import json
import os
import shutil
import signal
import sys
import time
from pathlib import Path

STATE = Path(os.environ["FAKE_PD"])
DRIVE = STATE / "drive"
TRASH = STATE / "trash"
META = STATE / "meta.json"


def fail(message: str) -> None:
    print(message, file=sys.stderr)
    sys.exit(1)


def log(name: str, line: str) -> None:
    with (STATE / name).open("a") as stream:
        stream.write(line + "\n")


def load(path: Path) -> dict:  # type: ignore[type-arg]
    return json.loads(path.read_text()) if path.exists() else {}


def take_fault(command: str) -> str:
    """Return the next fault for this command, using it up."""
    file = STATE / "faults.json"
    faults = json.loads(file.read_text()) if file.exists() else []
    for fault in faults:
        if fault["command"] in (command, "*") and fault["times"] > 0:
            if fault.get("after", 0) > 0:
                fault["after"] -= 1
                file.write_text(json.dumps(faults))
                return ""
            fault["times"] -= 1
            file.write_text(json.dumps(faults))
            return str(fault["kind"])
    return ""


def check_confined(remote: str, command: str) -> None:
    root = os.environ["FAKE_PD_ROOT"]
    inside = remote == root or remote.startswith(root + "/")
    ancestor = command == "create-folder" and root.startswith(remote + "/")
    if not (inside or ancestor) or ".." in remote.split("/"):
        log("violations", f"{command} {remote}")


def local(remote: str) -> Path:
    return DRIVE / remote.lstrip("/")


def need(remote: str) -> Path:
    path = local(remote)
    if not path.exists():
        fail(f"Node not found: {path.name}")
    return path


def node(remote: str, meta: dict) -> dict:  # type: ignore[type-arg]
    path = local(remote)
    entry = {
        "uid": hashlib.md5(remote.encode()).hexdigest(),
        "name": {"ok": True, "value": path.name},
    }
    if path.is_dir():
        return {**entry, "type": "folder"}
    claimed = meta[remote]
    revision = {"claimedSize": claimed["size"], "claimedDigests": {"sha1": claimed["sha1"]}}
    return {**entry, "type": "file", "activeRevision": revision}


def commit(source: Path, remote: str, meta: dict, fault: str) -> bool:  # type: ignore[type-arg]
    data = source.read_bytes()
    sha1 = hashlib.sha1(data).hexdigest()
    target = local(remote)
    if target.exists() and meta.get(remote, {}).get("sha1") == sha1:
        return False
    size = len(data)
    if fault == "truncate":
        data = data[: size // 2]
        size = len(data)
    die_file = STATE / "die_after"
    if die_file.exists():
        left = int(die_file.read_text())
        if left == 0:
            die_file.unlink()
            os.kill(os.getppid(), signal.SIGKILL)  # the sync is killed mid-upload
            sys.exit(1)
        die_file.write_text(str(left - 1))
    target.write_bytes(data)
    meta[remote] = {"size": size, "sha1": sha1}
    META.write_text(json.dumps(meta))
    log("journal", "upload " + remote)
    return True


def upload(sources: list, parent: str, fault: str) -> None:  # type: ignore[type-arg]
    need(parent)
    meta = load(META)
    counts = {"transferredItems": 0, "transferredBytes": 0, "skippedItems": 0, "failedItems": 0}
    failures: list = []  # type: ignore[type-arg]
    seen = 0

    def add(source: Path, into: str) -> None:
        nonlocal seen
        remote = f"{into}/{source.name}"
        if source.is_symlink() or not (source.is_file() or source.is_dir()):
            failures.append({"name": source.name, "error": "Not a regular file or directory"})
        elif source.is_dir():
            local(remote).mkdir(exist_ok=True)
            for child in sorted(source.iterdir()):
                add(child, remote)
        else:
            seen += 1
            if fault == "partial" and seen % 2 == 0:
                failures.append({"name": source.name, "error": "Error: connection reset"})
            elif commit(source, remote, meta, fault):
                counts["transferredItems"] += 1
            else:
                counts["skippedItems"] += 1

    for argument in sources:
        if any(c in argument for c in "*?[{"):
            matches = glob.glob(argument)
            log("violations", "glob " + argument)
        else:
            matches = [argument]
        for match in matches:
            add(Path(match).absolute(), parent)
    counts["failedItems"] = len(failures)
    print(json.dumps({**counts, "failures": failures}))
    if failures:
        fail(f"{len(failures)} item(s) failed to upload")


def download(remotes: list, folder: str, fault: str) -> None:  # type: ignore[type-arg]
    def copy(source: Path, target: Path) -> None:
        if source.is_dir():
            target.mkdir(exist_ok=True)
            for child in sorted(source.iterdir()):
                copy(child, target / child.name)
        elif not target.exists():
            data = source.read_bytes()
            target.write_bytes(data[: len(data) // 2] if fault == "truncate" else data)

    for remote in remotes:
        check_confined(remote, "download")
        source = need(remote)
        copy(source, Path(folder) / source.name)
    print(json.dumps({"failedItems": 0, "failures": []}))


def main() -> None:
    argv = sys.argv[1:]
    if argv == ["version"]:
        print("Proton Drive CLI cli-drive@0.9.0+fake")
        return
    if argv[0] != "filesystem":
        fail("Command not found")
    command = argv[1]
    args = [a for a in argv[2:] if not a.startswith("-")]
    log("calls", f"{command} {' '.join(args)}")
    fault = take_fault(command)
    if fault == "hang":
        time.sleep(60)
    if fault == "expired":
        fail("You need to login first")
    if fault == "throttle":
        fail("Too many server requests, please try again later")
    if fault == "bad_listing":
        print("[")
        fail("Error: request failed")
    DRIVE.joinpath("my-files").mkdir(parents=True, exist_ok=True)
    meta = load(META)

    if command in ("list", "info", "size", "trash", "create-folder"):
        for remote in args[:1] if command == "create-folder" else args:
            check_confined(remote, command)
    if command == "list":
        path = need(args[0])
        print(json.dumps([node(f"{args[0]}/{c.name}", meta) for c in sorted(path.iterdir())]))
    elif command == "info":
        need(args[0])
        print(json.dumps(node(args[0], meta)))
    elif command == "size":
        path = need(args[0])
        files = [p for p in path.rglob("*") if p.is_file()]
        trashed = [p for p in TRASH.rglob("*") if p.is_file()] if TRASH.exists() else []
        size = sum(p.stat().st_size for p in files + trashed)
        print(json.dumps({"size": size, "numberOfDescendants": len(files) + len(trashed)}))
    elif command == "create-folder":
        need(args[0])
        target = local(f"{args[0]}/{args[1]}")
        if target.exists():
            fail("A file or folder with that name already exists")
        target.mkdir()
        print("{}")
    elif command == "upload":
        check_confined(args[-1], command)
        upload(args[:-1], args[-1], fault)
    elif command == "download":
        download(args[:-1], args[-1], fault)
    elif command == "trash":
        paths = [need(remote) for remote in args]
        TRASH.mkdir(exist_ok=True)
        results = []
        for remote, path in zip(args, paths):
            shutil.move(str(path), TRASH / f"{len(list(TRASH.iterdir()))}-{path.name}")
            meta.pop(remote, None)
            log("journal", "trash " + remote)
            results.append({"uid": path.name, "ok": True})
        META.write_text(json.dumps(meta))
        print(json.dumps(results))
    else:
        log("violations", "forbidden command " + command)
        fail("forbidden")


main()
