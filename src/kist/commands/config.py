import json
import os
import tempfile
from pathlib import Path
from typing import Any

from ..config import config_files, user_config_path
from ..config.schema import template
from ..context import Context
from ..errors import AppError, Exit


def write_private(target: Path, text: str) -> None:
    """Atomically write a file that only its owner can read."""
    # mkstemp creates the file with mode 0600.
    handle, temporary = tempfile.mkstemp(dir=target.parent, prefix=".config-")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            stream.write(text)
        Path(temporary).replace(target)
    finally:
        Path(temporary).unlink(missing_ok=True)


def config_target(context: Context) -> Path:
    if context.config_file:
        return Path(context.config_file)
    if context.system_scope:
        return context.system_dir / "config.toml"
    return user_config_path(context.env)


def init(context: Context) -> Exit:
    console = context.console
    target = config_target(context)
    dry_run = "dry-run" in context.options
    if target.exists() and "yes" not in context.options and not dry_run:
        if not console.interactive():
            raise AppError(f"{target} already exists; use --yes to overwrite it")
        console.err.write(f"{target} already exists. Overwrite it? [y/N] ")
        console.err.flush()
        if input().strip().lower() not in ("y", "yes"):
            raise AppError("not overwritten")
    if not dry_run:
        target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        write_private(target, template(context.system_scope))
    if console.json:
        console.data({"path": str(target), "written": not dry_run})
    else:
        console.result(f"{'would write' if dry_run else 'wrote'} {target}")
    return Exit.OK


def check(context: Context) -> Exit:
    config = context.load_config()  # raises ConfigError
    files = [str(f) for f in config.files]
    if context.console.json:
        context.console.data({"ok": True, "profile": config.profile, "files": files})
    elif not context.console.quiet:
        read = ", ".join(files) or "no files, built-in defaults"
        context.console.result(f"configuration is valid ({read})")
    return Exit.OK


def _toml(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


def show(context: Context) -> Exit:
    config = context.load_config()
    origin = "origin" in context.options
    if context.console.json:
        data: dict[str, Any] = {"profile": config.profile, "values": config.values}
        if origin:
            data["origins"] = config.origins
        context.console.data(data)
        return Exit.OK
    sections: dict[str, list[str]] = {}
    for key, value in config.values.items():
        section, _, name = key.rpartition(".")
        line = f"{name} = {_toml(value)}"
        if origin:
            line += f"  # {config.origins[key]}"
        sections.setdefault(section, []).append(line)
    profile = config.profile
    if not profile.replace("-", "").replace("_", "").isalnum():
        profile = _toml(profile)
    blocks = []
    for section, lines in sections.items():
        header = f"profile.{profile}" + (f".{section}" if section else "")
        blocks.append("\n".join([f"[{header}]", *lines]))
    context.console.result("\n\n".join(blocks))
    return Exit.OK


def path(context: Context) -> Exit:
    files = config_files(context.env, context.config_file, context.system_dir, context.system_scope)
    if context.console.json:
        context.console.data([{"path": str(f), "exists": f.exists()} for f in files])
    else:
        for file in files:
            context.console.result(f"{file}" + ("" if file.exists() else "  (missing)"))
    return Exit.OK
