"""Listing the files in a snapshot, with options modelled on ls."""

import json
import os
import re
from datetime import datetime
from pathlib import Path, PurePosixPath
from typing import Any

from .. import listcache
from ..config import Config
from ..constants import APP_NAME
from ..context import Context
from ..errors import AppError, Exit, UsageError
from ..restic import Restic
from ..units import format_size

SORT_WORDS = ("name", "size", "time", "extension", "none")
_SHORT_SORTS = (
    ("sort-size", "size"),
    ("sort-time", "time"),
    ("sort-extension", "extension"),
    ("unsorted", "none"),
)
_TYPES = {"f": "file", "d": "dir", "l": "symlink"}

Entry = dict[str, Any]

# Options that do not change what is listed.
_GLOBAL = {"config", "profile", "system", "quiet", "verbose", "dry-run", "yes"}


def list_files(context: Context) -> Exit:
    snapshot = context.operands[0]
    sort = _sort_order(context)
    depth = _max_depth(context)
    kind = context.options.get("type")
    if kind is not None and kind not in _TYPES:
        raise UsageError(f"invalid --type '{kind}' (use f, d or l)")
    config = context.load_config()
    plain = (
        len(context.operands) == 1 and not context.console.json and set(context.options) <= _GLOBAL
    )
    if plain:
        saved = listcache.load(context, config, snapshot)
        if saved is not None:
            if saved:
                context.console.result(saved)
            return Exit.OK
    # Read before listing, so a backup made meanwhile makes the saved list stale.
    names = listcache.snapshot_names(config)
    restic = Restic(config, context.env, context.console)
    ours = [f"--tag={APP_NAME}"] if snapshot == "latest" else []
    top = "/"
    if len(context.operands) > 1:
        # Like ls, a relative path is relative to the current directory.
        top = os.path.normpath(Path(config.expand(context.operands[1])).absolute())
    # Ask restic only for what will be shown: reading a whole snapshot is slow.
    # A directory's size needs everything below it.
    sizes = context.console.json or "long" in context.options or sort == "size"
    shallow = not sizes and (depth == 1 or "directory" in context.options)
    where = [top] if shallow or top != "/" else []
    recursive = ["--recursive"] if where and not shallow else []
    listing = restic.output("ls", "--json", "--no-lock", *recursive, *ours, "--", snapshot, *where)
    nodes = _nodes(listing)
    found = _select(nodes, top, "directory" in context.options, depth)
    if kind is not None:
        found = [e for e in found if e["type"] == _TYPES[kind]]
    _order(found, sort, context)
    if context.console.json:
        context.console.data(found)
    elif plain and snapshot == "latest" and not context.dry_run:
        text = _paths(found)
        listcache.save(context, config, _ident(listing), names, text)
        if text:
            context.console.result(text)
    else:
        _write(context, found)
    return Exit.OK


def save_latest(context: Context, config: Config) -> None:
    """Have `list latest` ready after a backup. Never fails the backup."""
    if context.dry_run:
        return
    try:
        names = listcache.snapshot_names(config)
        restic = Restic(config, context.env, context.console)
        tag = f"--tag={APP_NAME}"
        listing = restic.output("ls", "--json", "--no-lock", tag, "--", "latest")
        found = _nodes(listing)
        _order(found, "name", context)
        listcache.save(context, config, _ident(listing), names, _paths(found))
    except (AppError, OSError) as error:
        context.console.note(f"could not save the file list: {error}")


def _ident(listing: str) -> str:
    """The snapshot's full ID, from the first line of restic's listing."""
    return str(json.loads(listing.split("\n", 1)[0])["id"])


def _paths(found: list[Entry]) -> str:
    return "\n".join(_printable(e["path"]) for e in found)


def _sort_order(context: Context) -> str:
    chosen = [word for option, word in _SHORT_SORTS if option in context.options]
    if "sort" in context.options:
        word = context.options["sort"]
        if word not in SORT_WORDS:
            raise UsageError(f"invalid --sort '{word}' (use {', '.join(SORT_WORDS)})")
        chosen.append(word)
    if len(set(chosen)) > 1:
        raise UsageError("choose only one sort order")
    return str(chosen[0]) if chosen else "name"


def _max_depth(context: Context) -> "int | None":
    text = context.options.get("max-depth")
    if text is None:
        return None
    if not re.fullmatch(r"[1-9][0-9]*", text):
        raise UsageError("--max-depth needs a number of at least 1")
    return int(text)


def _nodes(output: str) -> list[Entry]:
    """Parse restic's listing. A directory's size is that of the files below it."""
    nodes = []
    totals: dict[str, int] = {}
    for line in output.splitlines():
        item = json.loads(line)
        if "node" not in (item.get("struct_type"), item.get("message_type")):
            continue
        size = item.get("size", 0) if item["type"] == "file" else 0
        nodes.append(
            {
                "path": item["path"],
                "type": item["type"],
                "size": size,
                "permissions": item.get("permissions", ""),
                "uid": item.get("uid", 0),
                "gid": item.get("gid", 0),
                "mtime": item.get("mtime", ""),
            }
        )
        parent = item["path"]
        while size and parent != "/":
            parent = parent.rsplit("/", 1)[0] or "/"
            totals[parent] = totals.get(parent, 0) + size
    for node in nodes:
        if node["type"] == "dir":
            node["size"] = totals.get(node["path"], 0)
    return nodes


def _select(nodes: list[Entry], top: str, itself: bool, depth: "int | None") -> list[Entry]:
    named = next((n for n in nodes if n["path"] == top), None)
    if named is None and top != "/":
        raise AppError(f"'{top}' is not in the snapshot")
    if named is not None and (itself or named["type"] != "dir"):
        return [named]
    prefix = top.rstrip("/") + "/"
    return [
        n
        for n in nodes
        if n["path"].startswith(prefix)
        and (depth is None or n["path"][len(prefix) :].count("/") < depth)
    ]


def _order(found: list[Entry], sort: str, context: Context) -> None:
    def name(entry: Entry) -> "list[str]":
        return str(entry["path"]).split("/")

    if sort != "none":
        found.sort(key=name)
    # Like ls: largest and newest first.
    if sort == "size":
        found.sort(key=lambda e: int(e["size"]), reverse=True)
    elif sort == "time":
        found.sort(key=lambda e: _timestamp(e["mtime"]), reverse=True)
    elif sort == "extension":
        found.sort(key=lambda e: PurePosixPath(e["path"]).suffix)
    if "reverse" in context.options:
        found.reverse()
    if "group-directories-first" in context.options:
        found.sort(key=lambda e: e["type"] != "dir")


def _timestamp(text: str) -> float:
    # datetime before 3.11 cannot read restic's nanoseconds or "Z".
    match = re.fullmatch(r"(.{19})(?:\.\d+)?(Z|[+-]\d\d:\d\d)", text)
    if not match:
        return 0.0
    offset = "+00:00" if match[2] == "Z" else match[2]
    return datetime.fromisoformat(match[1] + offset).timestamp()


def _printable(path: str) -> str:
    """Keep file names from moving the cursor or forging lines."""
    return "".join(c if c.isprintable() else "?" for c in path)


def _write(context: Context, found: list[Entry]) -> None:
    human = "human-readable" in context.options

    def size(entry: Entry) -> str:
        return format_size(entry["size"]) if human else str(entry["size"])

    if "long" in context.options:
        width = max((len(size(e)) for e in found), default=0)
        lines = [
            f"{e['permissions']:<10} {e['uid']:>5} {e['gid']:>5} {size(e):>{width}} "
            f"{e['mtime'][:19].replace('T', ' ')}  {_printable(e['path'])}"
            for e in found
        ]
    else:
        lines = [_printable(e["path"]) for e in found]
    if lines:
        context.console.result("\n".join(lines))
