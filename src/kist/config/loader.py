"""Merge the configuration layers and remember where each value came from."""

import difflib
import socket
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

from ..constants import APP_NAME, ENV_PREFIX, RESERVED_ENV
from ..errors import ConfigError
from ..remote_path import RemoteRoot
from .schema import DEFAULT_PROFILE, SCHEMA, SECTIONS, SYSTEM_DEFAULTS
from .toml import TOMLDecodeError, loads

BUILT_IN = "built-in default"
SYSTEM_DIR = Path("/etc") / APP_NAME
_TYPES: "dict[str, type]" = {"str": str, "int": int, "bool": bool, "list": list}
_TYPE_NAMES = {"str": "a string", "int": "an integer", "bool": "true or false", "list": "a list"}


@dataclass
class Config:
    profile: str
    values: "dict[str, Any]"
    origins: "dict[str, str]"
    files: "list[Path]"
    home: str

    def __getitem__(self, key: str) -> Any:
        return self.values[key]

    def expand(self, text: str) -> str:
        """Expand a leading ~ using the home directory of this run's environment."""
        if text == "~" or text.startswith("~/"):
            return self.home + text[1:]
        return str(Path(text).expanduser()) if text.startswith("~") else text

    def path(self, key: str) -> Path:
        return Path(self.expand(self.values[key]))

    def remote_root(self) -> RemoteRoot:
        host = socket.gethostname()
        return RemoteRoot.parse(self.values["remote.path"].replace("{hostname}", host))


def user_config_path(env: Mapping[str, str]) -> Path:
    base = env.get("XDG_CONFIG_HOME", "")
    # The XDG specification says to ignore relative values.
    if not Path(base).is_absolute():
        base = str(Path(env.get("HOME") or Path.home()) / ".config")
    return Path(base) / APP_NAME / "config.toml"


def config_files(
    env: Mapping[str, str],
    explicit: Optional[str] = None,
    system_dir: Path = SYSTEM_DIR,
    system_scope: bool = False,
) -> "list[Path]":
    """All files that are read, lowest precedence first. They need not exist.

    Order: the two config.toml files, then the conf.d fragments beside each.
    --config replaces the user file and its conf.d.
    """
    main = [system_dir / "config.toml"]
    if explicit:
        main.append(Path(explicit))
    elif not system_scope:
        main.append(user_config_path(env))
    fragments: list[Path] = []
    for file in main:
        fragments += sorted((file.parent / "conf.d").glob("*.toml"))
    return main + fragments


def _suggest(word: str, known: Iterable[str]) -> str:
    close = difflib.get_close_matches(word, list(known), n=1, cutoff=0.6)
    return f"; did you mean '{close[0]}'?" if close else ""


def _check(name: str, value: Any, where: str) -> None:
    key = SCHEMA[name]
    expected = _TYPES[key.kind]
    ok = type(value) is expected
    if ok and expected is list:
        ok = all(isinstance(item, str) for item in value)
    if not ok:
        suffix = " of strings" if key.kind == "list" else ""
        raise ConfigError(f"{where}: must be {_TYPE_NAMES[key.kind]}{suffix}")
    if key.check:
        try:
            key.check(value)
        except ValueError as error:
            raise ConfigError(f"{where}: {error}") from None


def _flatten(table: Mapping[str, Any], file: str, profile: str) -> "dict[str, Any]":
    flat: dict[str, Any] = {}
    prefix = f"profile.{profile}."
    top = {name.split(".")[0] for name in SCHEMA}
    for name, value in table.items():
        if name in SECTIONS:
            if not isinstance(value, dict):
                raise ConfigError(f"{file}: {prefix}{name}: must be a table")
            known = [k.split(".", 1)[1] for k in SCHEMA if k.startswith(name + ".")]
            for sub, item in value.items():
                if sub not in known:
                    raise ConfigError(
                        f"{file}: unknown key '{prefix}{name}.{sub}'{_suggest(sub, known)}"
                    )
                flat[f"{name}.{sub}"] = item
        elif name in SCHEMA:
            flat[name] = value
        else:
            raise ConfigError(f"{file}: unknown key '{prefix}{name}'{_suggest(name, top)}")
    for name, value in flat.items():
        _check(name, value, f"{file}: {prefix}{name}")
    return flat


def _read(file: Path) -> "dict[str, dict[str, Any]]":
    """Return the flattened profiles of one file, validating all of them."""
    try:
        data = loads(file.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError) as error:
        raise ConfigError(f"cannot read {file}: {error}") from None
    except TOMLDecodeError as error:
        raise ConfigError(f"{file}: {error}") from None
    for name in data:
        if name not in ("version", "profile"):
            raise ConfigError(
                f"{file}: unknown key '{name}'{_suggest(name, ['version', 'profile'])}"
            )
    version = data.get("version", 1)
    if type(version) is not int or version != 1:
        raise ConfigError(f"{file}: unsupported version {version!r}; this release reads version 1")
    profiles = data.get("profile", {})
    if not isinstance(profiles, dict) or not all(isinstance(v, dict) for v in profiles.values()):
        raise ConfigError(f"{file}: 'profile' must be a table of tables")
    return {name: _flatten(table, str(file), name) for name, table in profiles.items()}


def _env_name(key: str) -> str:
    return ENV_PREFIX + key.upper().replace(".", "_")


def _from_env(name: str, key: str, raw: str) -> Any:
    kind = SCHEMA[key].kind
    value: Any = raw
    if kind == "int" and raw.isdigit():
        value = int(raw)
    elif kind == "bool":
        value = {"true": True, "false": False, "1": True, "0": False}.get(raw.lower(), raw)
    elif kind == "list":
        if raw.startswith("["):
            try:
                value = loads(f"v = {raw}")["v"]
            except TOMLDecodeError as error:
                raise ConfigError(f"{name}: {error}") from None
        elif key.startswith("hooks."):
            # Commands may contain ':', so hooks are never split.
            raise ConfigError(f"{name}: must be a TOML array")
        else:
            value = raw.split(":") if raw else []
    _check(key, value, name)
    return value


def load(
    env: Mapping[str, str],
    explicit: Optional[str] = None,
    profile: Optional[str] = None,
    system_dir: Path = SYSTEM_DIR,
    system_scope: bool = False,
) -> Config:
    if explicit and not Path(explicit).is_file():
        raise ConfigError(f"configuration file not found: {explicit}")
    selected = profile or env.get(ENV_PREFIX + "PROFILE") or DEFAULT_PROFILE
    values = {name: key.default for name, key in SCHEMA.items()}
    if system_scope:
        values.update(SYSTEM_DEFAULTS)
    origins = {name: BUILT_IN for name in SCHEMA}
    profiles = {DEFAULT_PROFILE}
    files = []
    for file in config_files(env, explicit, system_dir, system_scope):
        try:
            exists = file.exists()
        except OSError as error:
            raise ConfigError(f"cannot read {file}: {error}") from None
        if not exists:
            continue
        files.append(file)
        for name, flat in _read(file).items():
            profiles.add(name)
            if name == selected:
                values.update(flat)
                origins.update({key: str(file) for key in flat})
    if selected not in profiles:
        raise ConfigError(f"no profile named '{selected}'{_suggest(selected, profiles)}")

    env_keys = {_env_name(key): key for key in SCHEMA}
    for name, raw in sorted(env.items()):
        if not name.startswith(ENV_PREFIX) or name in RESERVED_ENV:
            continue
        if name == ENV_PREFIX + "PROFILE":
            continue
        if name not in env_keys:
            raise ConfigError(f"unknown environment variable {name}{_suggest(name, env_keys)}")
        values[env_keys[name]] = _from_env(name, env_keys[name], raw)
        origins[env_keys[name]] = f"environment variable {name}"

    if values["repository.password_command"] and values["repository.password_file"]:
        raise ConfigError("set only one of repository.password_command and password_file")
    return Config(selected, values, origins, files, env.get("HOME") or str(Path.home()))
